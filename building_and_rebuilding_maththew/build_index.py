"""Rebuild the cross-references and chapter guides from the cited CSV registers."""
import csv
import re
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent
OLD_SYRIAC_LABELS = {"syr-C":"C", "syr-S":"S", "syr-F":"F", "syr-Vat-iber4":"Vat."}


def read(name):
    with (BASE / (name + ".csv")).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def verse(ref):
    return tuple(map(int, ref.split(":")))


def span(ref):
    # Preserve the source's exact subverse extent in its register.
    ref = re.sub(r"[A-Za-z]+", "", ref.split(" (")[0])
    left, _, right = ref.partition("-")
    start = verse(left)
    return start, (verse(right) if ":" in right else (start[0], int(right))) if right else start


def key(row):
    return int(row["chapter"]), int(row["verse"])


def group(rows, addresses, spans):
    out = defaultdict(list)
    for r in rows:
        for start, end in spans(r):
            assert start in addresses and end in addresses and start <= end, (start, end)
            for k in addresses:
                if start <= k <= end:
                    out[k].append(r)
    return out


def join(values):
    return " | ".join(dict.fromkeys(filter(None, values)))


def link(title, url):
    return f"[{title}]({url})"


def synoptic_links(unit, *, link_whole_range=False):
    links = []
    for book in ("mark", "luke"):
        for passage in filter(None, unit[book + "_range"].split(";")):
            start, end = span(passage)
            url = f"https://www.greekbible.com/{book}/{start[0]}/{start[1]}"
            if link_whole_range and start != end and start[0] == end[0]:
                url = f"https://www.greekbible.com/{book}/{start[0]}"
            links.append(link(f"{book.title()} {passage}", url))
            if start[0] != end[0]:
                links.append(link(f"end at {end[0]}:{end[1]}", f"https://www.greekbible.com/{book}/{end[0]}/{end[1]}"))
    return links


def b_links(row):
    urls = row["vaticanus_page_urls"].split("|")
    cols = row["vaticanus_page_columns"].split("|")
    pages = list(dict.fromkeys(c.split(".")[0] for c in cols))
    assert len(pages) == len(urls)
    result = []
    for page, url in zip(pages, urls):
        col_numbers = ",".join(c.split(".")[1] for c in cols if c.split(".")[0] == page)
        result.append(link(f"B {page}.{col_numbers}", url))
    note = {"context_only_verse_absent":" (verse absent)", "partial_16_2a_present_weather_saying_absent":" (only 2a)"}
    return " / ".join(result) + note.get(row["vaticanus_status"], "")


def comparison_table(comparisons):
    lines = ["| Verse | Comparison in the Greek editions | Sources |", "|---|---|---|"]
    for item in comparisons:
        sources = synoptic_links(item, link_whole_range=True)
        if item["other_source_urls"]:
            titles = item["other_source_titles"].split("|")
            urls = item["other_source_urls"].split("|")
            assert len(titles) == len(urls)
            sources.extend(link(title, url) for title, url in zip(titles, urls))
        address = link(f"{item['chapter']}:{item['verse']}", item["matthew_url"])
        lines.append(f"| {address} | **{item['feature']}.** {item['comparison']} | {' · '.join(sources)} |")
    return lines + [""]


def bezae_links(witness, side, siglum):
    status = witness[f"{side}_status"]
    folios = witness[f"{side}_folios"].split("|")
    urls = witness[f"{side}_page_urls"].split("|")
    assert len(folios) == len(urls)
    if status == "physical lacuna":
        return f"{siglum} leaf lost"
    pages = " / ".join(link(f"{siglum} {folio}", url) for folio, url in zip(folios, urls))
    return pages if status == "verse indexed" else f"{pages} ({status})"


def main():
    greek = {key(r):r for r in read("greekbible_edition_status")}
    addresses = sorted(greek)
    assert len(addresses) == 1071 and all(v == 1 or (c,v-1) in greek for c,v in addresses)
    by_extent = lambda r: [span(r["matthew_range"])]
    units = group(read("synoptic_units"), addresses, by_extent)
    detail = {key(r): r for r in read("synoptic_verse_comparisons")}
    assert set(detail) <= set(addresses)
    q = group(read("q_comparanda"), addresses, by_extent)
    euseb = group(read("eusebian_sections"), addresses, by_extent)
    ps = group(read("peshitta_sections"), addresses, by_extent)
    sina = group(read("sinaiticus_folios"), addresses, lambda r: [(verse(r["start"]),verse(r["end"]))])
    lines_by_verse = {key(r): r for r in read("sinaiticus_verse_lines")}
    syr = group(read("syriac_material_ranges"), addresses, lambda r: [((int(r["start_ch"]),int(r["start_v"])),(int(r["end_ch"]),int(r["end_v"])))])
    sinaitic_leaves = group(read("old_syriac_sinaitic_folios"), addresses, by_extent)
    lang = group(read("language_and_scripture"), addresses, lambda r: [((int(r["chapter"]),int(r["verse_start"])),(int(r["chapter"]),int(r["verse_end"])))])
    objects = group(read("amulets_and_ostraca"), addresses, lambda r: [span(x) for x in r["matthew_ranges"].split(";")])
    vat = {key(r):r for r in read("vaticanus_verse_locators")}
    bezae = {key(r): r for r in read("bezae_verse_locators")}
    assert set(bezae) == set(lines_by_verse) == set(sinaitic_leaves) == set(addresses)
    variants = {key(r):r["apparatus_url"] for r in read("step_apparatus_loci")}
    pap = defaultdict(list)
    for r in read("papyrus_verse_index"):
        pap[key(r)].append(r)
    assert set(greek) == set(vat) and set(pap) <= set(greek) and set(variants) <= set(greek)
    rows = []
    for k in addresses:
        ch, v = k
        comparison = detail.get(k, {})
        assert len(units[k]) == 1 and sina[k]
        unit = units[k][0]
        b = vat[k]
        reading_url = f"https://www.greekbible.com/matthew/{ch}/{v}"
        sy_url = f"https://www.dukhrana.com/peshitta/analyze_verse.php?font=Estrangelo+Edessa&size=125%25&source=&verse=Matthew+{ch}%3A{v}"
        loc = lambda subset: join(f"{r['id']} ({r['status']})" for r in subset)
        rows.append(dict(
            chapter=ch, verse=v, greekbible_url=reading_url, greekbible_status=greek[k]["greekbible_status"],
            greekbible_normalized_sha256=greek[k]["sha256_normalized_greek"], unit_id=unit["unit_id"], matthew_unit=unit["matthew_range"],
            unit_title=unit["label"], mark_unit=unit["mark_range"], luke_unit=unit["luke_range"], comparison_type=unit["comparison_type"],
            comparison_note=unit["note"], unit_source_url=unit["source_url"], q_model_comparanda=join(r["q_locator"]+" ("+r["status"]+")" for r in q[k]),
            eusebian_sections=join(r["matthew_section"] for r in euseb[k]), peshitta_sections=join(r["peshitta_section"] for r in ps[k]),
            numbered_papyrus_entries=join(f"{r['historical_siglum']} ({r['status']}, {r['witness_context']})" for r in pap[k]),
            numbered_papyrus_urls=join(r["source_url"] for r in pap[k]), sinaiticus_folios=join(r["folio"] for r in sina[k]),
            sinaiticus_folio_urls=join(r["project_folio_url"] for r in sina[k]), vaticanus_page_columns=b["vaticanus_page_columns"],
            vaticanus_status=b["vaticanus_status"], vaticanus_page_urls=b["vaticanus_facsimile_url"], apparatus_url=variants.get(k,""),
            peshitta_edition_lookup=sy_url, old_syriac_locations=loc(r for r in syr[k] if r["tradition"]=="Old Syriac"),
            peshitta_manuscript_locations=loc(r for r in syr[k] if r["tradition"]=="Peshitta"),
            other_material_locations=loc(r for r in syr[k] if r["tradition"] not in ("Old Syriac","Peshitta")),
            amulet_ostracon_ids=join(r["id"] for r in objects[k]), language_scripture_ids=join(r["evidence_id"] for r in lang[k]),
            language_scripture_features=join(r["feature"] for r in lang[k]), language_scripture_comparanda=join(r["comparandum"] for r in lang[k]),
            mark_verse_comparison=comparison.get("mark_range", ""), luke_verse_comparison=comparison.get("luke_range", ""),
            synoptic_verse_note=comparison.get("comparison", ""), synoptic_verse_other_urls=comparison.get("other_source_urls", "")))
        rows[-1].update({f"bezae_{field}": value for field, value in bezae[k].items() if field not in ("chapter", "verse")})
        rows[-1].update({f"sinaiticus_{field}": value for field, value in lines_by_verse[k].items() if field not in ("chapter", "verse")})
        rows[-1].update(
            old_syriac_sinaitic_folios=join(leaf["present_folio"] for leaf in sinaitic_leaves[k] if leaf["status"] == "leaf"),
            old_syriac_sinaitic_leaf_ranges=join(leaf["matthew_range"] for leaf in sinaitic_leaves[k] if leaf["status"] == "leaf"),
            old_syriac_sinaitic_lacunae=join(leaf["matthew_range"] for leaf in sinaitic_leaves[k] if leaf["status"] == "lacuna"),
            old_syriac_sinaitic_table_urls=join(leaf["table_b_url"] for leaf in sinaitic_leaves[k]))
    with (BASE / "verse_provenance.csv").open("w", newline="", encoding="utf-8") as out:
        w = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    chap_dir = BASE / "chapters"
    chap_dir.mkdir(exist_ok=True)
    for ch in range(1,29):
        nav = [link("Source links for every verse", f"../source_chapters/matthew_{ch:02}.md"), link("Guide","../README.md")]
        if ch > 1:
            nav.append(link("Previous chapter", f"matthew_{ch-1:02}.md"))
        if ch < 28:
            nav.append(link("Next chapter", f"matthew_{ch+1:02}.md"))
        lines = [f"# Matthew {ch}", "", " · ".join(nav), "",
                 "Select a verse to open GreekBible. **ℵ** locates the main text of Greek Sinaiticus by folio, column and line. **B** gives the Vaticanus page and column. **D** and **d** give the Greek and Latin faces of Codex Bezae. A context link shows the writing around an omitted verse. A dash in the papyrus column means this inventory has no numbered papyrus at that address. [Sinaiticus line register](../SINAITICUS_LINES.md) · [Bezae register](../CODEX_BEZAE.md)", "",
                 "**Syr** opens the edited Peshitta. For the Old Syriac witnesses, **S f.** gives the rebound folio of the Sinaitic palimpsest, **C** the Curetonian, **F** the Sinai New Finds and **Vat.** the Vatican double palimpsest. A leaf can preserve only part of a boundary verse. **Var** opens the selected textual apparatus. [Old Syriac foliation](../OLD_SYRIAC_SINAITIC_FOLIOS.md) · [Syriac witnesses and materials](../SYRIAC_AND_MATERIALS.md) · [Full verse index](../verse_provenance.csv)", ""]
        if ch == 19:
            lines.extend(["The tables below compare all 30 verses with the Greek of Mark and Luke and identify the scriptural passages quoted. Follow the witness studies for readings that differ among copies.",
                          "", "[P71, surviving ink by line](../P71_MATTHEW_19.md) · [Greek readings in 19:15–26](../MATTHEW_19_GREEK_READINGS.md) · [Old Syriac and Peshitta in 19:15–26](../MATTHEW_19_SYRIAC.md) · [Clement and Origen on the wealthy questioner](../MATTHEW_19_EARLY_READERS.md)", ""])
        chapters = [r for r in rows if r["chapter"] == ch]
        for u in dict.fromkeys(r["unit_id"] for r in chapters):
            section = [r for r in chapters if r["unit_id"]==u]
            head = section[0]
            rec = units[ch,head["verse"]][0]
            refs = synoptic_links(rec)
            lines.extend([f"## {rec['matthew_range']} · {rec['label']}", "", " · ".join(refs) if refs else "No close Mark/Luke comparison is listed for this unit.", "",rec["note"], "",
                          "| Matthew | Sinaiticus and Vaticanus | Bezae, Greek and Latin | Numbered papyri | Syriac and variants |","|---|---|---|---|---|"])
            evidence = {}
            carriers = {}
            additional_material = {}
            hypotheses = {}
            for r in section:
                k = (ch,r["verse"])
                status = r["greekbible_status"]
                v_link = link(f"{ch}:{k[1]}", r["greekbible_url"]) + (f" ({status})" if status!="text present" else "")
                spans = lines_by_verse[k]["line_spans"]
                folio_urls = {f["folio"]: f["project_folio_url"] for f in sina[k]}
                if spans:
                    sin_links = " / ".join(link("ℵ " + extent, folio_urls[extent.split()[0]]) for extent in spans.split(" | "))
                else:
                    sin_links = " / ".join(link("ℵ " + folio, url) for folio, url in folio_urls.items()) + " (context only)"
                pap_links = []
                for p in pap[k]:
                    label = p["current_or_combined_label"]
                    details = [s for s in [p["status"],p["witness_context"]] if s not in ("catalogued passage","fragmentary Gospel text")]
                    pap_links.append(link(label + (" ("+", ".join(details)+")" if details else ""),p["source_url"]))
                s_links = [link("Syr",r["peshitta_edition_lookup"])]
                for leaf in sinaitic_leaves[k]:
                    if leaf["status"] == "leaf":
                        s_links.append(link("S f. " + leaf["present_folio"], leaf["table_b_url"]))
                    else:
                        s_links.append(link("S gap " + leaf["matthew_range"], leaf["table_b_url"]))
                for witness in syr[k]:
                    name = OLD_SYRIAC_LABELS.get(witness["id"])
                    if name:
                        status = witness["status"]
                        if name == "S" and status == "codicological span":
                            continue
                        if status != "codicological span":
                            name += " (" + status + ")"
                        s_links.append(link(name, witness["source_url"]))
                    if witness["tradition"] != "Old Syriac" and witness["status"] != "book-level locator":
                        material_key = tuple(witness[key] for key in ("id", "start_ch", "start_v", "end_ch", "end_v"))
                        additional_material[material_key] = witness
                if r["apparatus_url"]:
                    s_links.append(link("Var",r["apparatus_url"]))
                bilingual = bezae_links(bezae[k], "greek", "D") + " · " + bezae_links(bezae[k], "latin", "d")
                lines.append(f"| {v_link} | {sin_links} · {b_links(r)} | {bilingual} | {', '.join(pap_links) or '—'} | {' · '.join(s_links)} |")
                evidence.update((i["evidence_id"],i) for i in lang[k])
                carriers.update((i["id"],i) for i in objects[k])
                hypotheses.update(((i["matthew_range"],i["q_locator"]),i) for i in q[k])
            lines.append("")
            comparisons = [detail[(ch, r["verse"])] for r in section if (ch, r["verse"]) in detail]
            if comparisons:
                lines.extend(comparison_table(comparisons))
            for item in section:
                if item["sinaiticus_note"]:
                    label = "Sinaiticus " + str(ch) + ":" + str(item["verse"])
                    lines.extend([f"- **{label}.** {item['sinaiticus_note']} " + link("Transcription", item["sinaiticus_project_verse_url"]), ""])
            for ev in evidence.values():
                sources = " · ".join(link("Source "+str(i), url.strip()) for i,url in enumerate(ev["source_urls"].split("|"),1) if url.strip())
                extent = str(ch)+":"+ev["verse_start"]+("–"+ev["verse_end"] if ev["verse_start"]!=ev["verse_end"] else "")
                lines.extend([f"- **{extent} · {ev['feature']}.** {ev['evidence_and_limits']} {sources}", ""])
            if carriers:
                cs = [link(f"{i['id']} ({i['matthew_ranges']}, {i['support']})",i["additional_url"] or i["catalogue_url"]) for i in carriers.values()]
                lines.extend(["**Amulet and ostracon catalogue entries** "+ " · ".join(cs), ""])
            if additional_material:
                for (identifier, c1, v1, c2, v2), item in additional_material.items():
                    locator = f"{c1}:{v1}" if (c1, v1) == (c2, v2) else f"{c1}:{v1}–{c2}:{v2}"
                    label = f"{identifier}, {locator}"
                    lines.extend([f"- {item['tradition']}, {item['status']}. " + link(label, item["source_url"]), ""])
            if hypotheses:
                qs = [link(i["matthew_range"]+" → "+i["q_locator"],i["model_source_url"]) for i in hypotheses.values()]
                lines.extend(["**Hieke’s proposed Q comparisons** "+" · ".join(qs)+". [Scope and qualifications](../Q_COMPARANDA.md)", ""])
        (chap_dir / f"matthew_{ch:02}.md").write_text("\n".join(lines).strip()+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
