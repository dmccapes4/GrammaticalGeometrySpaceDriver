"""Rebuild physical line locators from the pinned CNTR Sinaiticus transcription."""
import argparse
import csv
import hashlib
import re
from itertools import groupby
from pathlib import Path

BASE = Path(__file__).resolve().parent
MATTHEW_DIGEST = "547ec664c025994f42b4268c940db68c4a015afa7f36b33503a9389a420f994d"
# The first reading is uncorrected in the two MES forms: x{...} {...} and {...} a{...}.
EDIT = re.compile(r"(?:x\{([^{}]*)\} )?\{([^{}]*)\}(?: [abc]\{[^{}]*\})*")
NOTES = {
    (12, 47): "Corrector supplies this verse. See the note at the foot of f. 206v.",
    (16, 2): "Only the opening response is present in the main text. The weather saying begins in the longer reading of this verse.",
    (16, 3): "The main text continues from the short form of 16:2 to 16:4.",
    (16, 12): "CNTR marks unreadable characters under a correction. The span includes these positions.",
    (17, 21): "A corrector supplies a form of the saying on f. 209v. The approach to the insertion is in column 2.",
    (18, 11): "Inspect the junction of 18:10 and 18:12.",
    (19, 16): "The question ends in κληρονομησω in this manuscript.",
    (19, 18): "The first hand has two prohibitions. A correction supplies the adultery and theft clauses.",
    (23, 14): "Inspect the junction of 23:13 and 23:15.",
    (24, 35): "Inspect the lower margin of f. 213v at column 4. The main column ends with 24:34. Folio 214r starts its main text with 24:36.",
    (26, 63): "A correction supplies the opening. The main-text wording starts at the head of column 4.",
}


def main_reading(match):
    original, first = match.groups()
    return first if original is None else original


def line_spans(positions, folios):
    spans = []
    for (page, column), group in groupby(positions, key=lambda p: p[:2]):
        lines = [line for _, _, line in group]
        assert lines == list(range(lines[0], lines[-1] + 1))
        extent = f"l. {lines[0]}" if len(lines) == 1 else f"ll. {lines[0]}–{lines[-1]}"
        spans.append(f"{folios[page]} col. {column} {extent}")
    return " | ".join(spans)


def build(source, output):
    records = [row for row in source.read_text(encoding="utf-8-sig").splitlines() if re.match(r"^40\d{6} ", row)]
    payload = ("\n".join(records) + "\n").encode()
    if hashlib.sha256(payload).hexdigest() != MATTHEW_DIGEST:
        raise ValueError("The Matthew records differ from the pinned transcription in SINAITICUS_LINES.md.")
    with (BASE / "sinaiticus_folios.csv").open(encoding="utf-8", newline="") as stream:
        folios = [row["folio"] for row in csv.DictReader(stream)]
    with (BASE / "greekbible_edition_status.csv").open(encoding="utf-8", newline="") as stream:
        expected = [(int(row["chapter"]), int(row["verse"])) for row in csv.DictReader(stream)]
    rows = []
    page, column, line = -1, 0, 0
    for record in records:
        ref, mes = record.split(" ", 1)
        chapter, verse = int(ref[2:5]), int(ref[5:])
        key = chapter, verse
        main, edits = EDIT.subn(main_reading, mes)
        assert not set("{}").intersection(main)
        # The project's image map puts 27:9 on a new line on f. 216r, col. 2.
        # CNTR lacks this one break. Resume normal counting at the next column.
        if key == (27, 9):
            assert (folios[page], column, line) == ("216r", 2, 18)
            line += 1
        positions = []
        for char in main:
            if char == "\\":
                page, column, line = page + 1, 1, 1
            elif char == "|":
                column, line = column + 1, 1
            elif char == "/":
                line += 1
            elif char.isalpha() or char == "\ufffd":
                pos = (page, column, line)
                assert 0 <= page < len(folios) and 1 <= column <= 4 and 1 <= line <= 48
                if not positions or positions[-1] != pos:
                    positions.append(pos)
        status = "main-text lines" if positions else "no main-text lines"
        rows.append(dict(chapter=chapter, verse=verse, status=status, line_spans=line_spans(positions, folios),
                         project_verse_url=f"https://www.codexsinaiticus.org/en/manuscript.aspx?book=33&chapter={chapter}&verse={verse}",
                         cntr_edit_groups=edits, note=NOTES.get(key, "")))
    assert [(row["chapter"], row["verse"]) for row in rows] == expected
    assert (folios[page], column, line) == ("217r", 4, 1)
    assert sum(bool(row["line_spans"]) for row in rows) == 1065
    with output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="local copy of the pinned CNTR class 1/01.txt")
    parser.add_argument("--output", type=Path, default=BASE / "sinaiticus_verse_lines.csv")
    args = parser.parse_args()
    build(args.source, args.output)
