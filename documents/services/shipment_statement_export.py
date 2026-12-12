import re
from datetime import timedelta
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter

COLUMN_WIDTHS = {
    "A": 16.4,
    "B": 13.9,
    "C": 22.0,
    "D": 20.3,
    "E": 18.0,
    "F": 17.9,
    "G": 16.1,
    "H": 45.9,
    "I": 15.0,
}
THIN_BORDER = Border(
    left=Side(style="thin", color="000000"),
    right=Side(style="thin", color="000000"),
    top=Side(style="thin", color="000000"),
    bottom=Side(style="thin", color="000000"),
)


def export_date_for(statement_date):
    """Move Saturday statement exports to the following Monday."""
    if statement_date.weekday() == 5:
        return statement_date + timedelta(days=2)
    return statement_date


def build_statement_workbook(statement, statement_date) -> bytes:
    """Build an Excel workbook from already-aggregated statement data."""
    if not statement.rows:
        raise ValueError("Cannot export an empty shipment statement.")

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "BẢNG KÊ"
    _populate_statement_worksheet(worksheet, statement, statement_date)
    return _serialize_workbook(workbook)


def build_statement_workbook_for_sheets(sheet_statements, statement_date) -> bytes:
    """Build one workbook containing each named statement in source-sheet order."""
    sheet_statements = list(sheet_statements)
    if not sheet_statements:
        raise ValueError("Cannot export a workbook without sheets.")

    workbook = Workbook()
    workbook.remove(workbook.active)
    used_titles = set()
    for source_name, statement in sheet_statements:
        title = _unique_sheet_title(source_name, used_titles)
        worksheet = workbook.create_sheet(title=title)
        _populate_statement_worksheet(worksheet, statement, statement_date)
    return _serialize_workbook(workbook)


def _populate_statement_worksheet(worksheet, statement, statement_date):
    """Apply the existing BẢNG KÊ layout to one worksheet."""

    for column, width in COLUMN_WIDTHS.items():
        worksheet.column_dimensions[column].width = width

    worksheet.merge_cells("A1:A2")
    worksheet.merge_cells("B1:G2")
    worksheet.merge_cells("B3:D4")
    worksheet.merge_cells("E3:G3")

    _set_text(worksheet["B1"], "BẢNG KÊ NGÀY")
    _set_text(worksheet["B3"], "HCM")
    _set_text(worksheet["E3"], f"NGÀY: {statement_date:%d/%m/%Y}")
    for cell, value in (("E4", "1030HDC"), ("F4", "514"), ("G4", "0720F")):
        _set_text(worksheet[cell], value)

    for cell, value in (
        ("A5", "Truck"),
        ("C5", "SHIPMENT"),
        ("D5", "HOÁ ĐƠN"),
        ("E5", "KÉT NHỰA"),
        ("F5", "PALLET"),
        ("G5", "CO2"),
        ("H5", "KHÁCH HÀNG"),
    ):
        _set_text(worksheet[cell], value)

    for row_number, row in enumerate(statement.rows, start=6):
        for column, value in (
            ("A", row.truck_code),
            ("C", row.shipment_no),
            ("D", row.invoice_count),
            ("E", row.crate_count),
            ("F", row.pallet_count),
            ("G", row.co2_count),
            ("H", row.customer_names),
        ):
            cell = worksheet[f"{column}{row_number}"]
            if column in {"A", "H"}:
                _set_text(cell, value)
            elif value is not None:
                cell.value = int(value)

    last_data_row = 5 + len(statement.rows)
    total_row = last_data_row + 1
    worksheet.merge_cells(start_row=total_row, start_column=1, end_row=total_row, end_column=3)
    _set_text(worksheet.cell(total_row, 1), "TỔNG:")
    for column in range(4, 8):
        letter = get_column_letter(column)
        worksheet.cell(total_row, column, f"=SUM({letter}6:{letter}{last_data_row})")

    for row in worksheet.iter_rows(min_row=1, max_row=total_row, min_col=1, max_col=9):
        for cell in row:
            font_size = 10 if cell.column >= 8 else 15
            cell.font = Font(name="Times New Roman", size=font_size, bold=True)
            cell.alignment = Alignment(vertical="center")

    for cell_range in ("A1:G5", "H4:I5"):
        _apply_border(worksheet, cell_range)
    for row_number in range(6, last_data_row + 1):
        _apply_border(worksheet, f"A{row_number}:I{row_number}")
    _apply_border(worksheet, f"A{total_row}:I{total_row}")

    worksheet["B1"].alignment = Alignment(horizontal="center", vertical="center")
    worksheet["B3"].alignment = Alignment(horizontal="center", vertical="center")
    worksheet["E3"].alignment = Alignment(horizontal="center", vertical="center")
    for row_number in (4, 5):
        for column in range(3, 8):
            worksheet.cell(row_number, column).alignment = Alignment(
                horizontal="center", vertical="center"
            )
    worksheet["A5"].alignment = Alignment(horizontal="left", vertical="center")
    worksheet["H5"].alignment = Alignment(horizontal="center", vertical="center")
    for row_number in range(6, last_data_row + 1):
        worksheet[f"A{row_number}"].alignment = Alignment(horizontal="left", vertical="center")
        for column in range(3, 8):
            worksheet.cell(row_number, column).alignment = Alignment(
                horizontal="center", vertical="center"
            )
        worksheet[f"H{row_number}"].alignment = Alignment(
            horizontal="left", vertical="center", wrap_text=True
        )
    worksheet.cell(total_row, 1).alignment = Alignment(horizontal="center", vertical="center")
    for column in range(4, 8):
        worksheet.cell(total_row, column).alignment = Alignment(
            horizontal="center", vertical="center"
        )

    worksheet.page_setup.orientation = "landscape"
    worksheet.page_setup.fitToWidth = 1
    worksheet.page_setup.fitToHeight = 0
    worksheet.sheet_properties.pageSetUpPr.fitToPage = True


def _serialize_workbook(workbook):
    workbook.properties.creator = ""
    workbook.properties.lastModifiedBy = ""
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def _unique_sheet_title(source_name, used_titles):
    title = re.sub(r"[\\/*?:\[\]\x00-\x1f]", "_", str(source_name))
    title = title.strip("'")[:31].strip("'") or "Sheet"
    candidate = title
    suffix_number = 2
    while candidate.casefold() in used_titles:
        suffix = f" ({suffix_number})"
        candidate = f"{title[: 31 - len(suffix)].rstrip(chr(39))}{suffix}"
        suffix_number += 1
    used_titles.add(candidate.casefold())
    return candidate


def _set_text(cell, value):
    """Write untrusted workbook text as a literal string, never as a formula."""
    cell.value = "" if value is None else str(value)
    cell.data_type = "s"


def _apply_border(worksheet, cell_range):
    for row in worksheet[cell_range]:
        for cell in row:
            cell.border = THIN_BORDER
