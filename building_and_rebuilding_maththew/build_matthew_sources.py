"""Assemble the linked source register and chapter pages from the cited input tables."""
import csv
from collections import defaultdict
from urllib.parse import urlsplit

from build_index import BASE, key, read, span

FIELDS = ("chapter", "verse", "source_kind", "language", "material", "source_id", "label", "locator", "status", "url")
INTF = "https://ntvmr.uni-muenster.de/community/vmr/api/metadata/liste/search/"
# These records in the materials table provide a more precise object ID or carrier.
OBJECT_ALIASES = {
    "Megara-ICG4063": "T1", "Lefebvre-1": "Os1–20 (set)", "Thebes-Met14.1.202": "Os28",
    "P.Oxy.VIII.1077": "T2", "P.Oxy.LX.4010": "T34", "P.Koeln.IV.171": "T19",
    "P.Koeln.VIII.336": "T18",
}


class Register:
    def __init__(self, verses):
        self.rows = {key(row): {} for row in verses}

    def add(self, address, kind, language, material, identifier, label, locator, status, url):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc or any(c.isspace() for c in url):
            raise ValueError(f"Missing or malformed source URL at {address}: {url!r}")
        record = (*address, kind, language, material, identifier, label, locator, status, url)
        self.rows[address][record] = None

    def extent(self, start, end):
        if start not in self.rows or end not in self.rows or start > end:
            raise ValueError(f"Bad Matthew interval: {start} to {end}")
        return (address for address in self.rows if start <= address <= end)

    def range(self, ranges):
        addresses = {}
        for ref in ranges.split(";"):
            addresses.update(dict.fromkeys(self.extent(*span(ref.strip()))))
        return addresses


def parts(value):
    return [part.strip() for part in value.split("|") if part.strip()]


def unique_urls(*pairs):
    seen = set()
    for label, url in pairs:
        if url and url not in seen:
            yield label, url
            seen.add(url)


def greek_sources(out, verses):
    leaves = {r["folio"]: r["project_folio_url"] for r in read("sinaiticus_folios")}
    washington = {key(r): r for r in read("washingtonianus_verse_locators")}
    for r in verses:
        address = key(r)
        ch, v = address
        ref = f"Matthew {ch}:{v}"
        out.add(address, "Greek edition", "Greek", "Digital edition", "GreekBible", "GreekBible", ref,
                r["greekbible_status"], r["greekbible_url"])
        # A project page heading may include an adjoining verse. Link the pages carrying
        # the lines; for an absent base text retain the surrounding page references.
        sin_lines = defaultdict(list)
        for lines in parts(r["sinaiticus_line_spans"]):
            sin_lines[lines.split()[0]].append(lines)
        for folio in sin_lines or parts(r["sinaiticus_folios"]):
            out.add(address, "Greek manuscript", "Greek", "Parchment", "GA 01", "Codex Sinaiticus",
                    " / ".join(sin_lines[folio]) if sin_lines[folio] else f"f. {folio}, context",
                    r["sinaiticus_note"] or r["sinaiticus_status"], leaves[folio])
        by_page = defaultdict(list)
        for entry in parts(r["vaticanus_page_columns"]):
            page, col = entry.split(".")
            by_page[page].append(col)
        for (page, cols), url in zip(by_page.items(), parts(r["vaticanus_page_urls"]), strict=True):
            out.add(address, "Greek manuscript", "Greek", "Parchment", "GA 03", "Codex Vaticanus",
                    f"p. {page}, col. {', '.join(cols)}", r["vaticanus_status"].replace("_", " "), url)
        for side, lang, ident in (("greek", "Greek", "GA 05"), ("latin", "Old Latin", "VL 5")):
            prefix = f"bezae_{side}_"
            for folio, url in zip(parts(r[prefix+"folios"]), parts(r[prefix+"page_urls"]), strict=True):
                status = ". ".join(filter(None, (r[prefix+"status"], r[prefix+"notes"])))
                out.add(address, f"{lang} manuscript", lang, "Parchment", ident, "Codex Bezae",
                        f"f. {folio}", status, url)
        w = washington[address]
        for page, url in zip(parts(w["washingtonianus_pages"]), parts(w["washingtonianus_image_urls"]), strict=True):
            out.add(address, "Greek manuscript", "Greek", "Parchment", "GA 032", "Codex Washingtonianus",
                    f"Facsimile p. {page}", ". ".join(filter(None, (w["washingtonianus_status"], w["locator_note"]))), url)
        out.add(address, "Greek manuscript transcription", "Greek", "Parchment", "GA 032",
                "Washingtonianus • diplomatic transcription", ref, w["washingtonianus_status"], w["cntr_transcription_url"])
        if r["apparatus_url"]:
            out.add(address, "Greek textual apparatus", "Greek", "Digital edition", "STEP VarApp",
                    "STEP • variant readings", ref, "Selected apparatus entry", r["apparatus_url"])
        out.add(address, "Catalogue search", "Greek", "Catalogue", "INTF Liste", "Search the INTF manuscript list",
                ref, "Live catalogue query by indexed biblical content. A page range may include an omission.",
                f"{INTF}?indexContent=Matt.{ch}.{v}&detail=document&format=traditional&limit=0")

    for r in read("early_greek_transcription_links"):
        catalogue_only = r["url"] == r["authority_url"]
        kind = "Greek manuscript catalogue" if catalogue_only else "Greek manuscript transcription"
        out.add(key(r), kind, "Greek", r["material"], r["source_id"], r["label"],
                r["locator"], r["status"], r["url"])
        if not catalogue_only:
            out.add(key(r), "Greek manuscript catalogue", "Greek", r["material"], r["source_id"],
                    r["label"] + " • manuscript record", r["locator"],
                    "INTF record for the manuscript. See the transcription link for this verse.", r["authority_url"])


def material_sources(out):
    papyri = {r["historical_siglum"]: r for r in read("greek_papyri")}
    for item in read("papyrus_verse_index"):
        pap = papyri[item["historical_siglum"]]
        links = unique_urls(("Source", item["source_url"]), ("Images / catalogue", pap["image_catalogue_url"]),
                            ("Manuscript workspace", pap["ntvmr_workspace_url"]))
        for label, url in links:
            out.add(key(item), "Numbered papyrus", "Greek", pap["material"], pap["historical_siglum"],
                    f"{pap['current_or_combined_label']} • {label}", pap["publication_or_shelfmark"],
                    f"{item['status']}. {item['witness_context']}. {pap['estimated_copy_date_ce']}", url)

    objects = {r["id"]: r for r in read("amulets_and_ostraca")}
    for obj in objects.values():
        if obj["id"] == "Os27":  # Two separate pots; each receives its own range below.
            continue
        for address in out.range(obj["matthew_ranges"]):
            for label, url in unique_urls(("Object or edition", obj["additional_url"]), ("Inventory", obj["catalogue_url"])):
                out.add(address, "Inscribed object / excerpt", obj.get("language") or "See object edition",
                        obj["support"], obj["id"], f"{obj['id']} • {label}", obj["shelfmark"],
                        obj["note"], url)

    for obj in read("syriac_material_ranges"):
        ident = obj["id"]
        if ident.startswith("syr-"):
            continue
        if ident in OBJECT_ALIASES:
            entry = objects[OBJECT_ALIASES[ident]]
            if obj["source_url"] in (entry["catalogue_url"], entry["additional_url"]):
                continue
        notes = obj["notes"]
        material = obj["tradition"].split(" on ")[-1]
        lang = "Sahidic Coptic" if ident == "P.Duk.inv.811V" else "Greek"
        links = [("Object or edition", obj["source_url"])]
        if ident.startswith("Naqlun-"):
            links.append(("INTF inventory • Os27", objects["Os27"]["catalogue_url"]))
        kind = "Parallel text on papyrus" if ident == "P.Oxy.LXXXVII.5575" else "Inscribed object / excerpt"
        for address in out.extent((int(obj["start_ch"]), int(obj["start_v"])), (int(obj["end_ch"]), int(obj["end_v"]))):
            for label, url in links:
                out.add(address, kind, lang, material, ident, f"{ident} • {label}", obj["tradition"],
                        obj["status"] + ". " + notes, url)

    for obj in read("additional_material_sources"):
        for address in out.range(obj["matthew_ranges"]):
            for label, url in unique_urls(("Object record", obj["object_url"]), ("Edition or study", obj["edition_url"])):
                out.add(address, obj["relation"], obj["language"], obj["material"], obj["source_id"],
                        f"{obj['source_id']} • {label}", obj["shelfmark"], obj["description"], url)


def aramaic_sources(out):
    for r in read("aramaic_source_links"):
        start = int(r["chapter_start"]), int(r["verse_start"])
        end = int(r["chapter_end"]), int(r["verse_end"])
        locus = f"Matthew {start[0]}:{start[1]}" + (f"–{end[0]}:{end[1]}" if end != start else "")
        for addr in out.extent(start, end):
            out.add(addr, r["evidence_type"], r["language"], r["material"], r["witness_id"],
                    r["label"], locus, r["note"], r["url"])
    for r in read("old_syriac_sinaitic_folios"):
        if r["status"] == "leaf":
            for addr in out.range(r["matthew_range"]):
                out.add(addr, "Aramaic manuscript locator", "Old Syriac (Aramaic)", "Parchment palimpsest",
                        "syr-S", "Sinai Syriac 30 • folio table", f"f. {r['present_folio']}, Gospel quire {r['gospel_quire']}.{r['gospel_leaf']}",
                        f"Leaf span {r['matthew_range']}. See the edition for damaged words or omissions.", r["table_b_url"])


def hebrew_sources(out):
    for r in read("hebrew_matthew_witnesses"):
        a = key(r)
        out.add(a, "Hebrew Matthew edition", "Hebrew", "Edited text", "Shem Tov / Howard",
                "Howard • Hebrew Matthew", r["edition_locator"], r["edition_status"] + ". " + r["notes"], r["edition_url"])
        if r["base_witness_url"]:
            out.add(a, "Hebrew Matthew manuscript catalogue", "Hebrew", "Manuscript",
                    r["base_witness"], r["base_witness"], r["edition_locator"], r["edition_status"] + ". " + r["notes"], r["base_witness_url"])
        vt_status = ". ".join(filter(None, (r["vat100_status"], r["vat100_note"])))
        vt_loc = r["vat100_folios"] or "Consult the omission or gap in the folio guide."
        if r["vat100_url"]:
            out.add(a, "Hebrew Matthew manuscript", "Hebrew", "Paper", "Vat. ebr. 100",
                    "Vatican Hebrew Gospels", vt_loc, vt_status, r["vat100_url"])
        if r.get("vat100_locator_url"):
            out.add(a, "Hebrew Matthew locator", "Hebrew", "Edited text", "Vat. ebr. 100 • locator",
                    "Vatican Hebrew Gospels • locator", vt_loc, vt_status, r["vat100_locator_url"])
        if r.get("hebrew_translation_url"):
            out.add(a, "Later Hebrew translation", "Hebrew", "Digital edition", "Delitzsch",
                    "Franz Delitzsch • Hebrew translation", f"Matthew {a[0]}:{a[1]}", "Nineteenth-century translation. Find the verse in the linked chapter.", r["hebrew_translation_url"])

    for r in read("hebrew_matthew_additional_ranges"):
        for a in out.range(r["matthew_range"]):
            out.add(a, "Hebrew Matthew witness / edition", "Hebrew", r["material"], r["source_id"],
                    r["label"], r["locator"], r["status"], r["url"])

    for r in read("scripture_source_links"):
        for v in range(int(r["verse_start"]), int(r["verse_end"]) + 1):
            a = int(r["chapter"]), v
            out.add(a, "Scripture cited or compared", r["source_language"], "Edition", r["source_ref"],
                    r["source_ref"], r["source_ref"], r["relation"] + ". " + r["locator_note"], r["text_url"])
            if r.get("lxx_url"):
                out.add(a, "Scripture in Greek", "Greek (Septuagint)", "Edition", "LXX " + r["lxx_ref"],
                        "Septuagint • " + r["lxx_ref"], r["lxx_ref"], r["relation"], r["lxx_url"])
            if r["authority_url"] != r["text_url"]:
                out.add(a, "Scripture cross-reference", "Reference work", "Index / notes", r["source_ref"],
                        "Identification • " + r["source_ref"], r["source_ref"], r["relation"], r["authority_url"])

    for r in read("isaiah_scroll_links"):
        locus = f"Isaiah {r['isaiah_ref']}, Great Isaiah Scroll col. {r['column']}"
        for address in out.range(r["matthew_range"]):
            for label, url in (("Column photograph", r["photo_url"]), ("Hebrew transcription with image", r["reader_url"])):
                out.add(address, "Hebrew Scripture manuscript", "Hebrew", "Parchment", "1QIsaᵃ",
                        f"Great Isaiah Scroll • {label}", locus, r["relation"] + ". Hebrew copy of Isaiah.", url)


def parallel_sources(out):
    for r in read("ancient_testimony_ranges"):
        for address in out.range(r["matthew_range"]):
            out.add(address, "Quotation or report by an ancient writer", r["language"], r["material"],
                    r["source_id"], r["label"], r["locator"], r["status"], r["url"])

    for r in read("q_comparanda"):
        for address in out.range(r["matthew_range"]):
            out.add(address, "Proposed literary source", "Scholarly reconstruction", "Published study",
                    r["q_locator"], r["q_locator"] + " • Hieke’s reconstruction", "Matthew unit " + r["matthew_range"],
                    r["status"] + ". " + r["claim"], r["model_source_url"])

    for unit in read("synoptic_units"):
        for book in ("mark", "luke"):
            for passage in filter(None, unit[book + "_range"].split(";")):
                start, end = span(passage)
                url = f"https://www.greekbible.com/{book}/{start[0]}"
                if start == end or start[0] != end[0]:
                    url += f"/{start[1]}"
                for addr in out.range(unit["matthew_range"]):
                    out.add(addr, "Gospel parallel", "Greek", "Digital edition", book.title() + " " + passage,
                            f"{book.title()} {passage}", "Matthew unit " + unit["matthew_range"],
                            "Parallel to the literary unit; individual wording can differ.", url)

    for item in read("language_and_scripture"):
        evidence = item["evidence_type"]
        if not (evidence.startswith(("transliterated", "naturalized", "Semitic", "glossed")) or
                evidence in {"Syriac translation comparison", "scriptural quotation and transliterated speech",
                             "name interpretation", "proposed Semitic wordplay", "liturgical acclamation", "patronymic"}):
            continue
        for v in range(int(item["verse_start"]), int(item["verse_end"]) + 1):
            for url in parts(item["source_urls"]):
                out.add((int(item["chapter"]), v), "Language and transliteration reference", "Reference work",
                        "Edition or study", item["evidence_id"], item["feature"] + " • " + urlsplit(url).netloc,
                        item["comparandum"], evidence + ". " + item["confidence_scope"], url)


def table_cell(text):
    return str(text).replace("|", "&#124;").replace("\n", " ")


def write_files(out):
    folder = BASE / "source_chapters"
    folder.mkdir(exist_ok=True)
    with (BASE / "matthew_source_links.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(FIELDS)
        for records in out.rows.values():
            writer.writerows(records)
    for ch in range(1,29):
        lines = [f"# Matthew {ch} · linked sources", "", "[All chapters](../MATTHEW_SOURCES.md) · [Download the workbook](../Matthew_1-28_Sources.xlsx)", ""]
        addresses = [a for a in out.rows if a[0] == ch]
        lines += [" · ".join(f"[{v}](#verse-{v})" for _,v in addresses), ""]
        for a in addresses:
            lines.extend([f"## Verse {a[1]}", "", "| Source | Source type · language · material | Passage or physical location | Coverage |", "|---|---|---|---|"])
            for row in out.rows[a]:
                _, _, kind, language, material, _, label, locator, status, url = row
                lines.append(f"| [{table_cell(label)}](<{url}>) | {table_cell(kind)} · {table_cell(language)} · {table_cell(material)} | {table_cell(locator)} | {table_cell(status)} |")
            lines.append("")
        (folder / f"matthew_{ch:02}.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    verses = read("verse_provenance")
    out = Register(verses)
    greek_sources(out, verses)
    material_sources(out)
    aramaic_sources(out)
    hebrew_sources(out)
    parallel_sources(out)
    write_files(out)


if __name__ == "__main__":
    main()
