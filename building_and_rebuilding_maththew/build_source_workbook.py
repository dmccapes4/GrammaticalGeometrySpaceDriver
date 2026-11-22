"""Build Matthew_1-28_Sources.xlsx from matthew_source_links.csv (requires openpyxl)."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile
from textwrap import wrap
from urllib.parse import urlsplit

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, NamedStyle, PatternFill
from openpyxl.utils import get_column_letter, quote_sheetname
from openpyxl.worksheet.hyperlink import Hyperlink


BASE = Path(__file__).resolve().parent
VERSE_COUNTS = (25, 23, 17, 25, 48, 34, 29, 34, 38, 42, 30, 50, 58, 36,
                39, 28, 27, 35, 30, 34, 46, 46, 39, 51, 46, 75, 66, 20)
COLUMNS = (
    ("verse", "Verse", 9), ("label", "Source ↗", 39),
    ("locator", "Passage or location", 42), ("language", "Language", 20),
    ("material", "Writing material", 20), ("source_kind", "Source type", 29),
    ("status", "Evidence and limits", 62), ("source_id", "Source ID", 26),
    ("url", "Source URL", 55),
)
INK, TEAL, WHITE, PALE, GOLD = "193844", "00695F", "FFFFFF", "EDF5F4", "D59D4E"


def read_register(path):
    chapters = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"chapter", *(key for key, _, _ in COLUMNS)}
        missing = sorted(required.difference(reader.fieldnames or ()))
        if missing:
            raise ValueError(f"Missing CSV fields: {', '.join(missing)}")
        for row in reader:
            chapter, verse = int(row["chapter"]), int(row["verse"])
            address = f"Matthew {chapter}:{verse}"
            if not 1 <= chapter <= 28 or not 1 <= verse <= VERSE_COUNTS[chapter - 1]:
                raise ValueError(f"Outside the Matthew verse numbering at {address}")
            target = urlsplit(row["url"])
            if target.scheme not in ("http", "https") or not target.netloc or not row["label"].strip():
                raise ValueError(f"Missing source label or web URL at {address}, CSV line {reader.line_num}")
            row["verse"] = verse
            chapters[chapter].append(row)
    for chapter, count in enumerate(VERSE_COUNTS, start=1):
        if {row["verse"] for row in chapters[chapter]} != set(range(1, count + 1)):
            raise ValueError(f"Chapter {chapter} is missing verse entries")
        # The register's order within a verse retains related sources together.
        chapters[chapter].sort(key=lambda row: row["verse"])
    return chapters


def add_styles(workbook):
    def add(name, color, size, *, background=None, bold=False, link=False, wrapped=False):
        style = NamedStyle(name=name)
        style.font = Font(name="Calibri", size=size, color=color, bold=bold,
                          underline="single" if link else None)
        style.alignment = Alignment(vertical="top", wrap_text=wrapped, indent=0)
        if background:
            style.fill = PatternFill("solid", fgColor=background)
        workbook.add_named_style(style)

    add("RegisterTitle", WHITE, 17, background=INK, bold=True)
    add("RegisterHead", WHITE, 11, background=TEAL, bold=True)
    add("RegisterIntro", INK, 11)
    add("RegisterNavigation", TEAL, 11, link=True)
    for band, background in (("", None), ("Band", PALE)):
        add("Text" + band, INK, 11, background=background, wrapped=True)
        add("Source" + band, TEAL, 11, background=background, link=True, wrapped=True)
        add("Verse" + band, INK, 11, background=background, bold=True)
        add("URL" + band, INK, 10, background=background)


def banner(sheet, row, title, width, style, height):
    sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=width)
    cell = sheet.cell(row, 1, title)
    cell.style = style
    sheet.row_dimensions[row].height = height
    return cell


def internal_link(cell, sheetname, address="A1"):
    cell.hyperlink = Hyperlink(ref=cell.coordinate, location=f"{quote_sheetname(sheetname)}!{address}")
    cell.style = "RegisterNavigation"


def setup_table(sheet, labels, row):
    for number, (label, width) in enumerate(labels, start=1):
        sheet.column_dimensions[get_column_letter(number)].width = width
        sheet.cell(row, number, label).style = "RegisterHead"
    sheet.row_dimensions[row].height = 22
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = f"B{row + 1}"


def estimated_lines(value, width):
    return sum(max(1, len(wrap(line, max(8, int(width * 0.89)))))
               for line in str(value).splitlines())


def write_chapter(workbook, chapter, records):
    sheet = workbook.create_sheet(f"Matthew {chapter:02d}")
    sheet.sheet_properties.tabColor = TEAL
    banner(sheet, 1, f"Matthew {chapter}  ·  Sources", len(COLUMNS), "RegisterTitle", 34)
    internal_link(sheet.cell(2, 1, "Index"), "Index")
    sheet.cell(2, 2, f"{VERSE_COUNTS[chapter - 1]} verse positions  ·  {len(records):,} source links").style = "RegisterIntro"
    sheet.row_dimensions[2].height = 22
    setup_table(sheet, [(label, width) for _, label, width in COLUMNS], 3)
    for row_number, record in enumerate(records, start=4):
        band = "Band" if record["verse"] % 2 == 0 else ""
        longest = 1
        for col, (key, _, width) in enumerate(COLUMNS, start=1):
            value = record[key]
            cell = sheet.cell(row_number, col, value)
            if key == "label":
                cell.hyperlink = record["url"]
                cell.style = "Source" + band
            elif key == "verse":
                cell.style = "Verse" + band
            elif key == "url":
                cell.style = "URL" + band
            else:
                cell.style = "Text" + band
            if isinstance(value, str):
                cell.data_type = "s"
            if key not in ("verse", "url"):
                longest = max(longest, estimated_lines(value, width))
        sheet.row_dimensions[row_number].height = min(408, 8 + 15 * longest)
    sheet.auto_filter.ref = f"A3:I{sheet.max_row}"
    return sheet


def build(input_path, output_path):
    chapters = read_register(input_path)
    workbook = Workbook()
    workbook.properties.title = "Matthew 1:1–28:20 · Verse source register"
    workbook.properties.description = "Links to the manuscripts, editions, objects and scriptural sources indexed for each verse."
    add_styles(workbook)
    index = workbook.active
    index.title = "Index"
    index.sheet_properties.tabColor = GOLD
    total = sum(map(len, chapters.values()))
    banner(index, 1, "Matthew 1:1–28:20  ·  Source register", 7, "RegisterTitle", 34)
    banner(index, 2, f"28 chapters  ·  1,071 verse positions  ·  {total:,} source links", 7, "RegisterIntro", 23)
    banner(index, 3, "Open a chapter, or use its verse list to jump directly to a passage. Select a source name to follow its link.", 7, "RegisterIntro", 23)
    setup_table(index, [("Chapter", 19), ("Verses", 12), ("Source links", 17),
                        ("Verse list", 19), ("", 3), ("Jump to passage", 22),
                        ("Source links", 17)], 5)
    internal_link(index.cell(4, 6, "Return to chapter list"), "Index", "A6")
    directory_row = 6
    for chapter, count in enumerate(VERSE_COUNTS, start=1):
        sheet = write_chapter(workbook, chapter, chapters[chapter])
        row = 5 + chapter
        internal_link(index.cell(row, 1, f"Matthew {chapter}"), sheet.title)
        index.cell(row, 2, count).style = "Text"
        index.cell(row, 3, len(chapters[chapter])).style = "Text"
        index_range = f"{chapter}:1–{chapter}:{count}"
        internal_link(index.cell(row, 4, index_range), "Index", f"F{directory_row}")
        index.row_dimensions[row].height = 20
        counts = defaultdict(int)
        for record in chapters[chapter]:
            counts[record["verse"]] += 1
        first_source_row = 4
        for verse in range(1, count + 1):
            address = f"Matthew {chapter}:{verse}"
            internal_link(index.cell(directory_row, 6, address), sheet.title, f"A{first_source_row}")
            index.cell(directory_row, 7, counts[verse]).style = "Text"
            first_source_row += counts[verse]
            directory_row += 1
    with NamedTemporaryFile(dir=output_path.parent, suffix=".xlsx", delete=False) as temp:
        temp_path = Path(temp.name)
    try:
        workbook.save(temp_path)
        temp_path.replace(output_path)
    finally:
        temp_path.unlink(missing_ok=True)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=BASE / "matthew_source_links.csv")
    parser.add_argument("--output", type=Path, default=BASE / "Matthew_1-28_Sources.xlsx")
    args = parser.parse_args()
    print(f"Wrote {build(args.input, args.output):,} source links to {args.output}")
