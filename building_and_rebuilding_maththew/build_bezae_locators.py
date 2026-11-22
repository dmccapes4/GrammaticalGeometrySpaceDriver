"""Extract Matthew verse-to-leaf locators from two local, pinned IGNTP TEI files."""
import argparse
import csv
import hashlib
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent
NS = "{http://www.tei-c.org/ns/1.0}"
BLOBS = {"greek": "fd64e6302e3ec9a567d8189011f429b1efae2f34",
         "latin": "75b9d64eb71c1555f390b18bcbc146b44e796f34"}
# These ranges have no body words in the TEI. Limits follow the extant text
# rather than treating whole catalogue endpoint verses as lost.
LOSSES = {
    "greek": [((1, 1), (1, 19)), ((6, 21), (9, 1)), ((27, 3), (27, 11))],
    "latin": [((1, 1), (1, 11)), ((6, 9), (8, 26)), ((26, 68), (27, 1))],
}
OMISSIONS = {
    "greek": {(5, 20), (5, 30), (9, 34), (21, 44), (23, 14)},
    "latin": {(5, 20), (9, 34), (21, 44), (23, 14)},
}
NOTES = {
    ("greek", 1, 20): "Opening of verse lost.",
    ("greek", 6, 20): "End of verse lost with quire 3.",
    ("greek", 9, 2): "Beginning of verse lost with quire 3.",
    ("greek", 27, 2): "Only traces at the top of f. 96v. Most of the transcription is supplied.",
    ("greek", 27, 12): "Only the closing words survive on f. 97v.",
    ("latin", 6, 8): "End of verse lost with quire 3.",
    ("latin", 8, 27): "Beginning of verse lost with quire 3.",
    ("latin", 26, 65): "F. 96r is fragmentary.",
    ("latin", 26, 66): "Only line beginnings survive.",
    ("latin", 26, 67): "Only the first two letters survive.",
    ("latin", 5, 30): "IGNTP assigns only the shared closing phrase to 5:30; the right-hand saying is absent.",
}
FIELDS = ["folios", "page_urls", "status", "xml_verses", "notes"]


def aligned_address(side, key, word, part):
    """Map known differences at word boundaries, keeping the source reference."""
    ch, v = key
    if key == (17, 13) and word >= (24 if side == "greek" else 20):
        return (17, 12)  # Bezae places 12b after 13.
    if side == "latin":
        if key == (3, 6) and part == "F":
            return (3, 7)  # Final phrase "a futura ira" is labelled 3:6 in XML.
        if key == (10, 3) and word <= 14:
            return (10, 2)
        if key == (16, 4) and word <= 20:
            return (16, 3)
        if key == (17, 14) and word >= 26:
            return (17, 15)
        if ch == 17 and 15 <= v <= 26:
            return (17, v + 1)
    return key


def extract(path, side):
    raw = path.read_bytes()
    digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if digest != BLOBS[side]:
        raise ValueError(f"Expected the pinned {side} XML blob {BLOBS[side]}, got {digest}")
    root = ET.fromstring(raw)
    body = root.find(".//" + NS + "body")
    pages = defaultdict(dict)
    refs = defaultdict(dict)
    flags = defaultdict(set)
    current_page = None

    def visit(elem, ref=None, part=None):
        nonlocal current_page
        tag = elem.tag.removeprefix(NS)
        if tag == "div" and elem.get("type") == "book" and elem.get("n") != "Matthew":
            return
        if tag in ("seg", "note", "fw", "num") or (tag == "rdg" and elem.get("type") != "orig"):
            return
        if tag == "pb":
            current_page = (elem.attrib["n"], elem.attrib["facs"].replace("http:", "https:").rstrip("/"))
            return
        if tag == "ab":
            match = re.fullmatch(r"B01K(\d+)V(\d+)", elem.get("n", ""))
            ref = tuple(map(int, match.groups())) if match else None
            part = elem.get("part")
        if ref and tag == "w":
            if elem.get("n") is None or "".join(elem.itertext()).strip() == "⸆":
                return
            word = int(elem.attrib["n"])
            dest = aligned_address(side, ref, word, part)
            folio, url = current_page
            pages[dest][folio] = url
            refs[dest][ref] = None
            for label in ("supplied", "unclear", "gap"):
                if elem.find(".//" + NS + label) is not None:
                    flags[dest].add(label)
            return
        if ref and tag == "gap":
            flags[ref].add("gap")
        for child in elem:
            visit(child, ref, part)

    visit(body)
    return pages, refs, flags


def for_verse(side, key, rows, index, pages, refs, flags):
    faces = pages.get(key, {})
    note = NOTES.get((side, *key), "")
    source_ids = list(refs.get(key, {}))
    if any(start <= key <= end for start, end in LOSSES[side]):
        assert not faces, (side, key)
        status = "physical lacuna"
    elif key in OMISSIONS[side]:
        assert not faces, (side, key)
        before = list(pages[rows[index - 1]].items())[-1]
        after = list(pages[rows[index + 1]].items())[0]
        faces = dict([before, after])
        status = "omitted; context only"
        note = "Passage on either side is continuous here."
    else:
        assert faces, (side, key)
        if set(faces) in ({"7v"}, {"7r"}):
            status = "replacement leaf"
        elif {"7v", "7r"}.intersection(faces):
            status = "original and replacement leaves"
        elif (side, *key) in NOTES:
            status = "partial text"
        else:
            status = "verse indexed"
        if "supplied" in flags[key]:
            note += " TEI marks supplied letters in the base text."
        if "unclear" in flags[key]:
            note += " TEI marks uncertain letters in the base text."
        if "gap" in flags[key]:
            note += " TEI marks a gap in the base text."
        if key == (17, 12) or key == (17, 13):
            note += " Bezae places the latter part of 17:12 after 17:13."
        if side == "latin" and key == (3, 7):
            note += " XML labels the last three words at the top of f. 8r as the end of 3:6."
    xml_refs = "|".join(f"{ch}:{v}" for ch, v in source_ids)
    return ["|".join(faces), "|".join(faces.values()), status, xml_refs, note.strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for side in BLOBS:
        parser.add_argument(side, type=Path)
    args = parser.parse_args()
    with (BASE / "greekbible_edition_status.csv").open(encoding="utf-8", newline="") as stream:
        rows = [(int(r["chapter"]), int(r["verse"])) for r in csv.DictReader(stream)]
    datasets = {side: extract(getattr(args, side), side) for side in BLOBS}
    output = []
    for i, key in enumerate(rows):
        record = list(key)
        for side, data in datasets.items():
            record.extend(for_verse(side, key, rows, i, *data))
        output.append(record)
    with (BASE / "bezae_verse_locators.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["chapter", "verse"] + [f"{s}_{f}" for s in BLOBS for f in FIELDS])
        writer.writerows(output)


if __name__ == "__main__":
    main()
