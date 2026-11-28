#!/usr/bin/env python3
"""
ggsd_web.py — GGSD viewer for ggsd.fullmetalpacket.app (hilarious_marcupial).

Stdlib only. No sudo, no pip. Serves:
  /                harness view — progress, GPU health, recent runs
  /runs            all verse runs sorted by chapter:verse
  /runs/<slug>     structured run detail — words, rules, Q&A, moral authority
  /runs/<slug>/decoding.json   raw decoding JSON
  /health          hardware health (HTML; ?format=json for JSON)
  /api/snapshot    harness_view/v0.1 snapshot (LineGuard protocol, ACA)
  /api/health      hardware health JSON
  /api/progress    runs/matthew_full/progress.json passthrough

Reads ~/ggsd/runs (GGSD_RUNS override). Binds 127.0.0.1 by default;
deploy on 245 uses --host 0.0.0.0 --port 8080 behind the reverse proxy.
Optional basic auth: GGSD_WEB_USER / GGSD_WEB_PASS env vars.
"""
from __future__ import annotations

import base64
import glob
import html
import json
import os
import re
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

GGSD_DIR = Path(os.environ.get("GGSD_DIR", Path(__file__).resolve().parent.parent))
RUNS = Path(os.environ.get("GGSD_RUNS", GGSD_DIR / "runs"))
FULL = RUNS / "matthew_full_v004" if (RUNS / "matthew_full_v004").exists() else RUNS / "matthew_full"
CACHE: dict = {"ts": 0.0, "health": None}
SLUG_RE = re.compile(r"^Matthew_\d+_\d+_\d{8}T\d{6}Z$")

# ── CSS ────────────────────────────────────────────────────────────────────────
CSS = """
:root{
  --bg:#0a0a0a;--bg1:#111;--bg2:#171717;--bg3:#1e1e1e;
  --border:#252525;--border2:#2e2e2e;
  --text:#d4cfca;--text2:#888;--text3:#4a4a4a;
  --accent:#c8a96e;--accent2:#7ba8c0;--green:#5a9e5a;--red:#9e5a5a;--yellow:#9e8a4a;
  --mono:'JetBrains Mono',Menlo,monospace;
  --serif:Georgia,'Times New Roman',serif;
  --sans:system-ui,-apple-system,sans-serif;
}
*{box-sizing:border-box;margin:0;padding:0}
html{background:var(--bg);color:var(--text);font-family:var(--sans);font-size:14px;line-height:1.6}
body{min-height:100vh}
a{color:var(--accent2);text-decoration:none}
a:hover{text-decoration:underline}

/* ── layout shells ── */
.shell{max-width:1100px;margin:0 auto;padding:0 24px 48px}
.shell-wide{max-width:1300px;margin:0 auto;padding:0 24px 48px}

/* ── topbar ── */
.topbar{
  display:flex;align-items:center;gap:16px;
  padding:12px 24px;border-bottom:1px solid var(--border);
  background:var(--bg1);position:sticky;top:0;z-index:10;
}
.topbar-logo{font-family:var(--mono);font-size:12px;color:var(--accent);letter-spacing:.08em}
.topbar-greek{font-family:var(--serif);font-size:14px;color:var(--text2);margin-left:4px}
.topbar-nav{display:flex;gap:1px;margin-left:auto}
.topbar-nav a{
  font-family:var(--mono);font-size:10px;text-transform:uppercase;letter-spacing:.06em;
  color:var(--text3);padding:5px 10px;border-radius:3px;
}
.topbar-nav a:hover{background:var(--bg2);color:var(--text2);text-decoration:none}
.topbar-nav a.active{color:var(--accent);background:var(--bg2)}

/* ── progress strip ── */
.progress-strip{
  padding:8px 24px;background:var(--bg1);border-bottom:1px solid var(--border);
  display:flex;align-items:center;gap:12px;
}
.pbar{flex:1;height:2px;background:var(--border2);border-radius:1px;overflow:hidden}
.pbar-fill{height:100%;background:var(--accent);transition:width .5s}
.pbar-label{font-family:var(--mono);font-size:11px;color:var(--text3);white-space:nowrap}
.dot{width:6px;height:6px;border-radius:50%;background:var(--text3);flex-shrink:0}
.dot.ok{background:var(--green);animation:pulse 2s infinite}
.dot.warn{background:var(--yellow)}
.dot.bad{background:var(--red)}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.35}}

/* ── cards ── */
.card{border:1px solid var(--border);border-radius:4px;padding:16px 20px;background:var(--bg1);margin-bottom:12px}
.card-head{font-family:var(--mono);font-size:10px;text-transform:uppercase;letter-spacing:.1em;color:var(--text3);margin-bottom:10px}

/* ── metric grid ── */
.metric-row{display:flex;flex-wrap:wrap;gap:12px;margin-bottom:16px}
.metric{background:var(--bg2);border-radius:4px;padding:12px 16px;min-width:120px}
.metric-val{font-family:var(--mono);font-size:22px;font-weight:600;color:var(--text)}
.metric-val.ok{color:var(--green)}
.metric-val.warn{color:var(--yellow)}
.metric-val.bad{color:var(--red)}
.metric-label{font-family:var(--mono);font-size:10px;color:var(--text3);margin-top:3px;text-transform:uppercase;letter-spacing:.06em}

/* ── run list ── */
.run-table{width:100%;border-collapse:collapse}
.run-table th{font-family:var(--mono);font-size:10px;text-transform:uppercase;letter-spacing:.08em;color:var(--text3);padding:8px 10px;text-align:left;border-bottom:1px solid var(--border)}
.run-table td{padding:8px 10px;border-bottom:1px solid var(--border);font-size:13px;vertical-align:middle}
.run-table tr:last-child td{border-bottom:none}
.run-table tr:hover td{background:var(--bg2)}
.verse-link{font-family:var(--serif);font-size:14px;color:var(--accent2)}
.badge{display:inline-block;font-family:var(--mono);font-size:9px;padding:1px 5px;border-radius:2px;background:var(--bg3);color:var(--accent);border:1px solid var(--border2);margin-left:4px}
.badge.assessed{color:var(--green);border-color:var(--green)}
.muted{color:var(--text3);font-family:var(--mono);font-size:11px}

/* ── run detail ── */
.verse-header{padding:28px 0 20px;border-bottom:1px solid var(--border);margin-bottom:24px}
.verse-ref{font-family:var(--serif);font-size:28px;color:var(--accent);font-style:italic}
.verse-meta{font-family:var(--mono);font-size:11px;color:var(--text3);margin-top:6px}

.section-label{font-family:var(--mono);font-size:10px;text-transform:uppercase;letter-spacing:.1em;color:var(--text3);margin:24px 0 10px}

/* ── word chips ── */
.word-chips{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:20px}
.word-chip{
  font-family:var(--serif);font-size:16px;padding:5px 11px;
  border:1px solid var(--border2);border-radius:3px;cursor:pointer;
  color:var(--text2);background:var(--bg1);transition:all .1s;
}
.word-chip:hover{border-color:var(--accent2);color:var(--text)}
.word-chip.sel{background:var(--bg2);border-color:var(--accent);color:var(--accent)}

/* ── word detail ── */
.word-surface{font-family:var(--serif);font-size:30px;color:var(--accent);margin-bottom:6px}
.word-desc{color:var(--text2);font-size:13px;margin-bottom:20px;max-width:680px;line-height:1.7}

.rule{border-left:2px solid var(--border2);padding:8px 12px;margin-bottom:6px;background:var(--bg1)}
.rule.gram{border-left-color:#3d6e3d}
.rule.lex{border-left-color:#3d5c6e}
.rule.sem{border-left-color:#6e5c3d}
.rule-val{font-size:13px;color:var(--text);margin-bottom:3px}
.rule-quote{font-family:var(--serif);font-size:12px;color:var(--text2);font-style:italic;margin-bottom:3px}
.rule-src{font-family:var(--mono);font-size:10px;color:var(--text3)}

.trans-row{display:flex;gap:12px;padding:6px 0;border-bottom:1px solid var(--border);align-items:baseline}
.trans-row:last-child{border-bottom:none}
.trans-src{font-family:var(--mono);font-size:10px;color:var(--text3);min-width:140px;flex-shrink:0}
.trans-val{font-size:13px}

.interp{padding:6px 0;font-size:13px;color:var(--text2);border-bottom:1px solid var(--border);line-height:1.65}
.interp:last-child{border-bottom:none}
.interp.inf{color:var(--text3);font-style:italic}

/* ── Q&A ── */
.qa-block{max-width:680px;margin-bottom:24px}
.qa-q{font-family:var(--mono);font-size:10px;text-transform:uppercase;letter-spacing:.08em;color:var(--accent2);margin-bottom:8px}
.qa-a{font-size:13px;color:var(--text);line-height:1.75;white-space:pre-wrap}

/* ── moral authority ── */
.ma-block{max-width:680px}
.ma-label{font-family:var(--mono);font-size:10px;text-transform:uppercase;letter-spacing:.1em;color:var(--accent);margin-bottom:14px;padding-bottom:10px;border-bottom:1px solid var(--border)}
.ma-text{font-family:var(--serif);font-size:16px;color:var(--text);line-height:1.85;white-space:pre-wrap}

/* ── log ── */
pre.log{background:var(--bg1);border:1px solid var(--border);padding:14px;border-radius:4px;font-family:var(--mono);font-size:11px;color:var(--text2);overflow-x:auto;white-space:pre-wrap;word-break:break-all;line-height:1.6}

/* ── health ── */
.health-table{width:100%;border-collapse:collapse}
.health-table td{padding:6px 10px;border-bottom:1px solid var(--border);font-family:var(--mono);font-size:12px}
.health-table td:first-child{color:var(--text3);width:200px}

/* ── scrollbar ── */
::-webkit-scrollbar{width:5px;height:5px}
::-webkit-scrollbar-track{background:transparent}
::-webkit-scrollbar-thumb{background:var(--border2);border-radius:2px}
"""

WORD_JS = r"""
var words=[];var idx=0;
function sel(i){
  idx=i;
  document.querySelectorAll('.word-chip').forEach(function(c,j){c.classList.toggle('sel',j===i)});
  render();
}
function esc(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;')}
function rules(arr,cls){
  if(!arr||!arr.length)return '';
  return arr.map(function(r){
    return '<div class="rule '+cls+'"><div class="rule-val">'+esc(r.value||'')+'</div>'
      +(r.quotation?'<div class="rule-quote">"'+esc(r.quotation)+'"</div>':'')
      +'<div class="rule-src">'+esc(r.source_id||'')+(r.notes?' · '+esc(r.notes):'')+'</div></div>';
  }).join('');
}
function render(){
  var w=words[idx];if(!w)return;
  var el=document.getElementById('wd');if(!el)return;
  var gram=w.grammatical_rules||[];var lex=w.lexical_rules||[];var sem=w.semantic_rules||[];
  var tr=w.translations||[];var ip=w.possible_interpretations||[];var ed=w.edges||[];
  el.innerHTML='<div class="word-surface">'+esc(w.surface)+'</div>'
    +'<div class="word-desc">'+esc(w.description||'')+'</div>'
    +(gram.length?'<div class="section-label">Grammatical ('+gram.length+')</div>'+rules(gram,'gram'):'')
    +(lex.length?'<div class="section-label">Lexical ('+lex.length+')</div>'+rules(lex,'lex'):'')
    +(sem.length?'<div class="section-label">Semantic ('+sem.length+')</div>'+rules(sem,'sem'):'')
    +(tr.length?'<div class="section-label">Translations</div>'
      +tr.map(function(t){return '<div class="trans-row"><span class="trans-src">'+esc(t.source_id||'')+'</span><span class="trans-val">'+esc(t.value||'')+'</span></div>'}).join(''):'')
    +(ip.length?'<div class="section-label">Interpretations ('+ip.length+')</div>'
      +ip.map(function(p){var s=typeof p==='string'?p:JSON.stringify(p);var inf=s.indexOf('[inferred')>=0;
        return '<div class="interp'+(inf?' inf':'')+' ">'+esc(s)+'</div>';}).join(''):'')
    +(ed.length?'<div class="section-label">Edges</div>'
      +ed.map(function(e){return '<div class="interp">'+esc(typeof e==='string'?e:JSON.stringify(e))+'</div>'}).join(''):'');
}
"""

# ── utilities ──────────────────────────────────────────────────────────────────

def _read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _e(s) -> str:
    return html.escape(str(s))


def _fmt_date(iso: str) -> str:
    if not iso:
        return ""
    # e.g. 2026-11-28T07:57:27.441200+00:00Z → Nov 28 07:57
    m = re.match(r"\d{4}-(\d{2})-(\d{2})T(\d{2}):(\d{2})", str(iso))
    if not m:
        return str(iso)[:16]
    months = ["","Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
    return f"{months[int(m.group(1))]} {int(m.group(2))} {m.group(3)}:{m.group(4)}"


def page(title: str, body: str, active_nav: str = "", refresh: bool = False) -> bytes:
    meta = '<meta http-equiv="refresh" content="30">' if refresh else ""
    nav_links = [
        ("harness", "/", "harness"),
        ("runs", "/runs", "runs"),
        ("health", "/health", "health"),
    ]
    nav_html = "".join(
        f'<a href="{u}" class="{"active" if active_nav == k else ""}">{_e(label)}</a>'
        for label, u, k in nav_links
    )
    progress_html = ""
    p = progress()
    if p.get("status") in ("running", "complete"):
        done, total = p.get("n_done", 0), p.get("n_total", 1071)
        pct = round(100 * done / total, 1) if total else 0
        status = p.get("status", "")
        dot_cls = "ok" if status == "running" else ""
        progress_html = f"""
<div class="progress-strip">
  <div class="dot {dot_cls}"></div>
  <div class="pbar"><div class="pbar-fill" style="width:{pct}%"></div></div>
  <div class="pbar-label">{done}/{total} · {p.get('rate_verses_per_hour','–')} v/h · ETA {p.get('eta_hours','–')}h · {_e(status)}</div>
</div>"""

    return (f"<!doctype html><html lang=en><head><meta charset=utf-8>{meta}"
            f"<meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{_e(title)} — GGSD</title><style>{CSS}</style></head><body>"
            f"<div class=topbar>"
            f"<div class=topbar-logo>GGSD<span class=topbar-greek>· κατὰ Μαθθαῖον</span></div>"
            f"<div class=topbar-nav>{nav_html}</div></div>"
            f"{progress_html}"
            f"{body}</body></html>").encode("utf-8")


# ── data ───────────────────────────────────────────────────────────────────────

def health() -> dict:
    if time.time() - CACHE["ts"] < 5 and CACHE["health"]:
        return CACHE["health"]
    h: dict = {"host": "hilarious_marcupial (245)", "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw",
             "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=8).stdout.strip()
        n, t, u, mu, mt, pw = [x.strip() for x in out.split(",")]
        h["gpu"] = {"name": n, "temp_c": float(t), "util_pct": float(u),
                    "mem_used_mib": float(mu), "mem_total_mib": float(mt), "power_w": float(pw)}
    except Exception as e:
        h["gpu"] = {"error": str(e)}
    try:
        with open("/proc/meminfo") as f:
            mem = dict((k, int(v.split()[0])) for k, v in
                       (line.split(":", 1) for line in f if ":" in line))
        h["ram"] = {"used_pct": round(100 * (1 - mem["MemAvailable"] / mem["MemTotal"]), 1),
                    "total_gib": round(mem["MemTotal"] / 1048576, 1)}
        h["load1"] = round(os.getloadavg()[0], 2)
        h["cpus"]  = os.cpu_count()
    except Exception as e:
        h["ram"] = {"error": str(e)}
    try:
        st = os.statvfs(RUNS)
        h["disk_runs"] = {"free_gib":  round(st.f_bavail * st.f_frsize / 2**30, 1),
                          "total_gib": round(st.f_blocks * st.f_frsize / 2**30, 1)}
    except Exception:
        pass
    try:
        r = subprocess.run(["curl", "-s", "-m", "3", "http://127.0.0.1:11434/api/tags"],
                           capture_output=True, text=True, timeout=5)
        h["ollama"] = "up" if r.returncode == 0 and r.stdout else "down"
    except Exception:
        h["ollama"] = "down"
    try:
        r = subprocess.run(["pgrep", "-af", "run_matthew.py"], capture_output=True, text=True, timeout=5)
        h["ggsd_run"] = {"alive": bool(r.stdout.strip()),
                         "cmd":   r.stdout.strip().splitlines()[0] if r.stdout.strip() else None}
    except Exception:
        h["ggsd_run"] = {"alive": None}
    temps = []
    for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*/temp")):
        try:
            temps.append(int(Path(z).read_text().strip()) / 1000.0)
        except Exception:
            pass
    h["cpu_temp_c"] = max(temps) if temps else None
    h["cpu_temp_note"] = None if temps else "not exposed by kernel on this host"
    CACHE.update(ts=time.time(), health=h)
    return h


def progress() -> dict:
    return _read_json(FULL / "progress.json") or {"n_done": 0, "n_total": 1071, "status": "unknown"}


def completed_refs() -> list[str]:
    c = _read_json(FULL / "completed.json")
    return c if isinstance(c, list) else []


def error_count() -> int:
    p = FULL / "errors.jsonl"
    try:
        return sum(1 for _ in p.open(encoding="utf-8"))
    except Exception:
        return 0


def log_tail(n: int = 25) -> list[str]:
    logs = sorted(GGSD_DIR.glob("ggsd_matthew*.log"), key=lambda p: p.stat().st_mtime)
    if not logs:
        return []
    try:
        return logs[-1].read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
    except Exception:
        return []


def snapshot() -> dict:
    p, h = progress(), health()
    done, total = p.get("n_done", 0), p.get("n_total", 1071)
    rate = p.get("rate_verses_per_hour")
    eta_s = None
    if rate:
        eta_s = int((total - done) / rate * 3600)
    gpu = h.get("gpu", {})
    return {
        "protocol": "harness_view/v0.1", "host": "245", "arm": "ggsd_matthew",
        "stage": "decode", "label": "245 · GGSD Matthew (Qwen3-30B)",
        "alive": bool(h.get("ggsd_run", {}).get("alive")),
        "started_ts": p.get("started_utc"), "now_ts": h["ts"],
        "target": total, "done": done, "unit": "verses",
        "rate_per_h": rate, "eta_s": eta_s,
        "artifact": str(FULL / "completed.json"),
        "log": str(GGSD_DIR / "ggsd_matthew_v004.log"),
        "metrics": {"errors": error_count(),
                    "gpu_temp_c": gpu.get("temp_c"), "gpu_util_pct": gpu.get("util_pct"),
                    "current_verse": p.get("current_verse"), "status": p.get("status")},
        "last": {"id": p.get("current_verse"), "preview": log_tail(3)},
        "log_tail": log_tail(10), "notes": [],
    }


STATS_CACHE: dict = {"ts": 0.0, "stats": None}


def list_runs() -> list[dict]:
    out = []
    for d in RUNS.glob("Matthew_*_*"):
        if not d.is_dir():
            continue
        meta = _read_json(d / "run_meta.json") or {}
        dec  = d / "verse_grammatical_decoding.json"
        gates = None
        if dec.exists():
            dj = _read_json(dec)
            if dj and "gates" in dj:
                gates = len(dj["gates"])
        out.append({
            "slug":       d.name,
            "verse_ref":  meta.get("verse_ref", d.name),
            "model":      (meta.get("model_id") or "").replace("ollama/", ""),
            "driver":     meta.get("driver_version"),
            "words":      meta.get("word_count"),
            "finished":   meta.get("finished_at"),
            "gates":      gates,
            "has_report": (d / "report.md").exists(),
            "has_ma":     (d / "moral_authority.md").exists(),
        })

    def key(r):
        m = re.match(r"Matthew_(\d+)_(\d+)_", r["slug"])
        return (int(m.group(1)), int(m.group(2))) if m else (99, 99)
    return sorted(out, key=key)


def run_stats() -> dict:
    if time.time() - STATS_CACHE["ts"] < 30 and STATS_CACHE["stats"]:
        return STATS_CACHE["stats"]
    runs = list_runs()
    by_slug: dict[str, dict] = {}
    for r in runs:
        by_slug[r["verse_ref"]] = r
    latest = sorted(by_slug.values(), key=lambda r: str(r.get("finished") or ""), reverse=True)
    chapters: dict[int, int] = {}
    for ref in completed_refs():
        m = re.match(r"Matthew (\d+):", ref)
        if m:
            chapters[int(m.group(1))] = chapters.get(int(m.group(1)), 0) + 1
    stats = {
        "last20":           latest[:20],
        "run_dirs":         len(runs),
        "verses_with_runs": len(by_slug),
        "words":            sum(r.get("words") or 0 for r in by_slug.values()),
        "assessed":         sum(1 for r in by_slug.values() if r.get("has_ma")),
        "chapters":         chapters,
        "current_chapter":  max(chapters) if chapters else None,
    }
    STATS_CACHE.update(ts=time.time(), stats=stats)
    return stats


# ── pages ──────────────────────────────────────────────────────────────────────

def home() -> bytes:
    p, h, s, st = progress(), health(), snapshot(), run_stats()
    gpu  = h.get("gpu", {})
    t    = gpu.get("temp_c")
    tcls = "ok" if t is not None and t < 75 else ("warn" if t is not None and t < 85 else "bad")
    done, total = p.get("n_done", 0), p.get("n_total", 1071)
    pct  = round(100 * done / total, 1) if total else 0
    alive = s.get("alive", False)

    # GPU metrics row
    metrics = f"""
<div class="metric-row">
  <div class="metric">
    <div class="metric-val {tcls}">{t if t is not None else '?'}°C</div>
    <div class="metric-label">GPU temp</div>
  </div>
  <div class="metric">
    <div class="metric-val">{gpu.get('util_pct','?')}%</div>
    <div class="metric-label">GPU util</div>
  </div>
  <div class="metric">
    <div class="metric-val">{round(gpu.get('mem_used_mib',0)/1024,1) if gpu.get('mem_used_mib') else '?'} GB</div>
    <div class="metric-label">VRAM used</div>
  </div>
  <div class="metric">
    <div class="metric-val">{gpu.get('power_w','?')} W</div>
    <div class="metric-label">power draw</div>
  </div>
  <div class="metric">
    <div class="metric-val">{h.get('ram',{}).get('used_pct','?')}%</div>
    <div class="metric-label">RAM used</div>
  </div>
  <div class="metric">
    <div class="metric-val">{h.get('disk_runs',{}).get('free_gib','?')} GB</div>
    <div class="metric-label">disk free</div>
  </div>
</div>
<p class="muted" style="margin-bottom:16px">{_e(gpu.get('name',''))} ·
load {h.get('load1','?')} · {h.get('cpus','?')} CPUs ·
ollama <b>{h.get('ollama','?')}</b> ·
ggsd process <b>{'running' if alive else 'stopped'}</b> ·
errors {error_count()}</p>
"""

    # Decode progress card
    pbar = f"""
<div class="card">
  <div class="card-head">Matthew decode</div>
  <div style="display:flex;align-items:center;gap:12px;margin-bottom:10px">
    <div style="font-size:22px;font-family:var(--mono);color:var(--accent)">{done}/{total}</div>
    <div style="color:var(--text3);font-size:13px">{pct}% · {_e(str(p.get('status','')))} ·
    {p.get('rate_verses_per_hour','–')} v/h · ETA {p.get('eta_hours','–')} h</div>
  </div>
  <div class="pbar" style="height:4px"><div class="pbar-fill" style="width:{pct}%"></div></div>
  <p class="muted" style="margin-top:10px">current: <b>{_e(str(p.get('current_verse','')))}</b> ·
  model {_e(str(p.get('model','')).replace('ollama/',''))} ·
  started {_e(_fmt_date(str(p.get('started_utc',''))))} ·
  updated {_e(_fmt_date(str(p.get('updated_utc',''))))}</p>
  <p class="muted" style="margin-top:4px">words decoded: <b>{st['words']:,}</b> ·
  assessed: <b>{st['assessed']}</b> verses</p>
</div>
"""

    # Last 20 runs
    rows = "".join(
        f"""<tr>
          <td><a class="verse-link" href="/runs/{_e(r['slug'])}">{_e(str(r['verse_ref']))}</a>
            {'<span class="badge assessed">assessed</span>' if r.get('has_ma') else ''}
          </td>
          <td class="muted">{r['words'] or '–'}</td>
          <td class="muted">{'–' if r['gates'] is None else r['gates']}</td>
          <td class="muted">{_e(str(r.get('driver') or ''))}</td>
          <td class="muted">{_e(_fmt_date(str(r.get('finished') or '')))}</td>
        </tr>"""
        for r in st["last20"]
    )
    chap = " · ".join(f"{c}:{n}" for c, n in sorted(st["chapters"].items()))
    table = f"""
<div class="card">
  <div class="card-head">Recent runs</div>
  <table class="run-table">
    <tr><th>verse</th><th>words</th><th>gates</th><th>driver</th><th>finished</th></tr>
    {rows}
  </table>
  <p class="muted" style="margin-top:12px">chapters (chapter:verses) — {_e(chap)}</p>
  <p class="muted" style="margin-top:4px"><a href="/runs">all {st['run_dirs']} runs →</a></p>
</div>
"""

    # Log tail
    tail = "\n".join(_e(x) for x in log_tail(20))
    log  = f'<div class="card"><div class="card-head">Log tail</div><pre class="log">{tail or "(no log)"}</pre></div>'

    body = f'<div class="shell" style="padding-top:28px">{metrics}{pbar}{table}{log}</div>'
    return page("harness", body, active_nav="harness", refresh=True)


def runs_page() -> bytes:
    rows_data = list_runs()
    done = set(completed_refs())
    rows = "".join(
        f"""<tr>
          <td><a class="verse-link" href="/runs/{_e(r['slug'])}">{_e(str(r['verse_ref']))}</a>
            {'<span class="badge">✓</span>' if r['verse_ref'] in done else ''}
            {'<span class="badge assessed">assessed</span>' if r.get('has_ma') else ''}
          </td>
          <td class="muted">{r['words'] or '–'}</td>
          <td class="muted">{'–' if r['gates'] is None else r['gates']}</td>
          <td class="muted">{_e(str(r.get('driver') or ''))}</td>
          <td class="muted">{_e(_fmt_date(str(r.get('finished') or '')))}</td>
        </tr>"""
        for r in rows_data
    )
    body = f"""<div class="shell" style="padding-top:28px">
  <div class="card-head" style="margin-bottom:16px">{len(rows_data)} verse runs on disk</div>
  <table class="run-table">
    <tr><th>verse</th><th>words</th><th>gates</th><th>driver</th><th>finished</th></tr>
    {rows}
  </table>
</div>"""
    return page("runs", body, active_nav="runs")


def run_page(slug: str):
    if not SLUG_RE.match(slug):
        return None
    d = RUNS / slug
    if not d.is_dir():
        return None

    meta      = _read_json(d / "run_meta.json") or {}
    decoding  = _read_json(d / "verse_grammatical_decoding.json") or {}
    words     = decoding.get("words") or []
    verse_ref = meta.get("verse_ref", slug)

    # Questions
    qa_html = ""
    qf = d / "questions.jsonl"
    if qf.exists():
        qa_items = []
        for line in qf.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    qa_items.append(json.loads(line))
                except Exception:
                    pass
        if qa_items:
            blocks = "".join(
                f'<div class="qa-block"><div class="qa-q">{_e(q["question"])}</div>'
                f'<div class="qa-a">{_e(q.get("answer",""))}</div></div>'
                for q in qa_items
            )
            qa_html = f'<div class="section-label">Questions</div>{blocks}'

    # Moral authority
    ma_html = ""
    mf = d / "moral_authority.md"
    if mf.exists():
        raw = mf.read_text(encoding="utf-8")
        # Strip markdown header lines, show prose only
        prose = re.sub(r"^#.*\n", "", raw, flags=re.MULTILINE)
        prose = re.sub(r"^\*.*\*\n", "", prose, flags=re.MULTILINE)
        prose = re.sub(r"^---\n", "", prose, flags=re.MULTILINE)
        prose = prose.strip()
        ma_html = f"""
<div class="section-label" style="margin-top:32px">Moral Authority</div>
<div class="ma-block">
  <div class="ma-label">Qwen's assessment — {_e(meta.get('model_id','').replace('ollama/',''))}</div>
  <div class="ma-text">{_e(prose)}</div>
</div>"""

    # Word chips (rendered server-side; JS handles detail)
    if words:
        chips = "".join(
            f'<div class="word-chip{" sel" if i==0 else ""}" onclick="sel({i})">'
            f'{_e(w.get("surface","?"))}</div>'
            for i, w in enumerate(words)
        )
        words_json = json.dumps(words, ensure_ascii=False)
        word_section = f"""
<div class="section-label">Words ({len(words)})</div>
<div class="word-chips">{chips}</div>
<div id="wd"></div>
<script>
var words={words_json};
{WORD_JS}
sel(0);
</script>"""
    else:
        word_section = '<p class="muted">No decoded words found.</p>'

    body = f"""<div class="shell" style="padding-top:4px">
  <div class="verse-header">
    <div class="verse-ref">{_e(verse_ref)}</div>
    <div class="verse-meta">{_e(meta.get('model_id',''))} · {meta.get('word_count',0)} words ·
    driver {_e(str(meta.get('driver_version','')))} ·
    <a href="/runs/{_e(slug)}/decoding.json">decoding.json</a></div>
  </div>
  {word_section}
  {qa_html}
  {ma_html}
</div>"""

    return page(verse_ref, body, active_nav="runs")


def health_page() -> bytes:
    h   = health()
    gpu = h.get("gpu", {})
    t   = gpu.get("temp_c")
    tcls = "ok" if t is not None and t < 75 else ("warn" if t is not None and t < 85 else "bad")
    rows = "".join(
        f'<tr><td>{_e(k)}</td><td>{_e(json.dumps(v, ensure_ascii=False))}</td></tr>'
        for k, v in h.items()
    )
    body = f"""<div class="shell" style="padding-top:28px">
  <div class="metric-row">
    <div class="metric">
      <div class="metric-val {tcls}">{t if t is not None else '?'}°C</div>
      <div class="metric-label">GPU temp</div>
    </div>
  </div>
  <p class="muted" style="margin-bottom:16px">
    CPU temp: {h.get('cpu_temp_c') if h.get('cpu_temp_c') is not None else _e(str(h.get('cpu_temp_note','')))}
  </p>
  <table class="health-table">{rows}</table>
  <p class="muted" style="margin-top:16px"><a href="/api/health">JSON →</a></p>
</div>"""
    return page("health", body, active_nav="health", refresh=True)


# ── server ─────────────────────────────────────────────────────────────────────

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _auth_ok(self) -> bool:
        u, pw = os.environ.get("GGSD_WEB_USER"), os.environ.get("GGSD_WEB_PASS")
        if not u:
            return True
        got = self.headers.get("Authorization", "")
        try:
            dec = base64.b64decode(got.split(" ", 1)[1]).decode()
        except Exception:
            return False
        return dec == f"{u}:{pw}"

    def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj):
        self._send(200, json.dumps(obj, ensure_ascii=False, indent=2).encode(),
                   "application/json; charset=utf-8")

    def do_GET(self):
        if not self._auth_ok():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="ggsd"')
            self.end_headers()
            return
        path = urlparse(self.path).path.rstrip("/") or "/"
        qs   = parse_qs(urlparse(self.path).query)
        try:
            if path == "/":
                self._send(200, home())
            elif path == "/runs":
                self._send(200, runs_page())
            elif path.startswith("/runs/") and path.endswith("/decoding.json"):
                slug = path.split("/")[2]
                if SLUG_RE.match(slug) and (RUNS / slug / "verse_grammatical_decoding.json").exists():
                    self._send(200, (RUNS / slug / "verse_grammatical_decoding.json").read_bytes(),
                               "application/json; charset=utf-8")
                else:
                    self._send(404, b"not found")
            elif path.startswith("/runs/"):
                b = run_page(path.split("/")[2])
                self._send(200, b) if b else self._send(404, b"not found")
            elif path == "/health":
                self._json(health()) if qs.get("format") == ["json"] else self._send(200, health_page())
            elif path == "/api/health":
                self._json(health())
            elif path == "/api/snapshot":
                self._json(snapshot())
            elif path == "/api/progress":
                self._json(progress())
            else:
                self._send(404, b"not found")
        except Exception as e:
            self._send(500, f"<pre>error: {_e(str(e))}</pre>".encode())


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    print(f"ggsd_web on http://{args.host}:{args.port}/  runs={RUNS}", flush=True)
    ThreadingHTTPServer((args.host, args.port), H).serve_forever()
