"""Turns a list of rows into an Excel file."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter


def to_excel(rows, sheet_name):
    """'rows' is a list of dictionaries that all have the same headings."""
    book = Workbook()
    sheet = book.active
    sheet.title = sheet_name
    headings = list(rows[0])
    sheet.append(headings)
    for row in rows:
        sheet.append([_safe(row[h]) for h in headings])
    # Typed text must stay text: "=1+1" must not become an Excel formula
    for line in sheet.iter_rows():
        for cell in line:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    for number, heading in enumerate(headings, start=1):
        sheet.cell(1, number).font = Font(bold=True)
        longest = max(len(str(c.value or "")) for c in sheet[get_column_letter(number)])
        sheet.column_dimensions[get_column_letter(number)].width = min(longest + 2, 50)
    sheet.freeze_panes = "A2"
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def _safe(value):
    """Remove invisible characters that Excel files cannot hold."""
    return ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value
