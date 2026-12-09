from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

REQUIRED_COLUMNS = ("Truck", "Shipment", "Delivery", "Material", "PC.", "Name ship")
RECOMMENDED_COLUMNS = ("Order_no", "Ship_to", "District", "Description")
PREVIEW_COLUMNS = REQUIRED_COLUMNS + RECOMMENDED_COLUMNS
EXPECTED_MATERIALS = {"514", "1030HDC", "0720F"}
MAX_DATA_ROWS_PER_SHEET = 50_000
PREVIEW_ROW_LIMIT = 10


@dataclass(frozen=True)
class ShipmentImportMessage:
    row_number: int | None
    message: str


@dataclass(frozen=True)
class ShipmentPreviewRow:
    row_number: int
    values: tuple[str, ...]


@dataclass
class ShipmentSheetResult:
    sheet_name: str
    found_columns: tuple[str, ...]
    missing_required_columns: tuple[str, ...]
    missing_recommended_columns: tuple[str, ...]
    rows_read: int
    total_rows_removed: int
    valid_rows: int
    unique_shipments: int
    unique_deliveries: int
    errors: list[ShipmentImportMessage]
    warnings: list[ShipmentImportMessage]
    preview_columns: tuple[str, ...]
    preview_rows: list[ShipmentPreviewRow]

    @property
    def is_valid(self):
        return not self.errors


@dataclass
class ShipmentImportResult:
    sheets: list[ShipmentSheetResult]


class ShipmentWorkbookError(ValueError):
    """The uploaded file is not a readable XLSX workbook."""


def _header_key(value):
    return str(value).strip().casefold() if value is not None else ""


def _display_value(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _parse_integer(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite() or number != number.to_integral_value():
        return None
    return int(number)


def _is_number(value):
    if value is None or isinstance(value, bool):
        return False
    try:
        return Decimal(str(value).strip()).is_finite()
    except (InvalidOperation, ValueError):
        return False


def _is_blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _cell(row, column_index):
    if column_index is None or column_index >= len(row):
        return None
    return row[column_index]


def _is_total_row(shipment_value, delivery_value):
    if not _is_blank(delivery_value) or not isinstance(shipment_value, str):
        return False
    return shipment_value.strip().casefold().endswith(" total")


def _preview_row(row_number, row, column_indexes, preview_columns):
    return ShipmentPreviewRow(
        row_number=row_number,
        values=tuple(
            _display_value(_cell(row, column_indexes.get(column.casefold())))
            for column in preview_columns
        ),
    )


def _parse_sheet(worksheet):
    header_row = next(worksheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
    column_indexes = {}
    for index, value in enumerate(header_row):
        key = _header_key(value)
        if key and key not in column_indexes:
            column_indexes[key] = index

    missing_required = tuple(
        column for column in REQUIRED_COLUMNS if column.casefold() not in column_indexes
    )
    missing_recommended = tuple(
        column for column in RECOMMENDED_COLUMNS if column.casefold() not in column_indexes
    )
    found_columns = tuple(
        column for column in PREVIEW_COLUMNS if column.casefold() in column_indexes
    )
    preview_columns = found_columns

    errors = [
        ShipmentImportMessage(None, f"Missing required column: {column}.")
        for column in missing_required
    ]
    warnings = [
        ShipmentImportMessage(None, f"Recommended column is missing: {column}.")
        for column in missing_recommended
    ]
    preview_rows = []
    material_first_rows = {}
    shipment_trucks = {}
    shipment_values = set()
    delivery_values = set()
    rows_read = 0
    total_rows_removed = 0
    valid_rows = 0
    has_missing_required = bool(missing_required)

    for row_number, row in enumerate(worksheet.iter_rows(min_row=2, values_only=True), start=2):
        if row_number > MAX_DATA_ROWS_PER_SHEET + 1:
            errors.append(
                ShipmentImportMessage(
                    row_number,
                    f"Sheet exceeds the limit of {MAX_DATA_ROWS_PER_SHEET:,} data rows.",
                )
            )
            break
        if not any(not _is_blank(value) for value in row):
            continue

        rows_read += 1
        shipment_value = _cell(row, column_indexes.get("shipment"))
        delivery_value = _cell(row, column_indexes.get("delivery"))
        if _is_total_row(shipment_value, delivery_value):
            total_rows_removed += 1
            continue

        if len(preview_rows) < PREVIEW_ROW_LIMIT:
            preview_rows.append(_preview_row(row_number, row, column_indexes, preview_columns))

        if has_missing_required:
            continue

        row_errors = []
        shipment = _parse_integer(shipment_value)
        if shipment is None:
            row_errors.append("Shipment must be a whole number.")

        delivery = _parse_integer(delivery_value)
        if _is_blank(delivery_value):
            row_errors.append("Delivery is required.")
        elif delivery is None:
            row_errors.append("Delivery must be a whole number.")

        pc_value = _cell(row, column_indexes["pc."])
        if not _is_number(pc_value):
            row_errors.append("PC. must be a number.")

        material = _display_value(_cell(row, column_indexes["material"]))
        material_key = material.upper()
        if material and material_key not in EXPECTED_MATERIALS:
            material_first_rows.setdefault(material, row_number)

        truck = _display_value(_cell(row, column_indexes["truck"]))
        if shipment is not None and truck:
            shipment_trucks.setdefault(shipment, {}).setdefault(
                truck.casefold(), (truck, row_number)
            )

        if row_errors:
            errors.extend(ShipmentImportMessage(row_number, message) for message in row_errors)
            continue

        valid_rows += 1
        shipment_values.add(shipment)
        delivery_values.add(delivery)

    if not has_missing_required:
        for material, row_number in material_first_rows.items():
            warnings.append(
                ShipmentImportMessage(
                    row_number,
                    f"Material code '{material}' is outside the expected list.",
                )
            )
        for shipment, truck_rows in shipment_trucks.items():
            if len(truck_rows) > 1:
                trucks = ", ".join(truck_row[0] for truck_row in truck_rows.values())
                first_row = min(truck_row[1] for truck_row in truck_rows.values())
                warnings.append(
                    ShipmentImportMessage(
                        first_row,
                        f"Shipment {shipment} appears under multiple trucks: {trucks}.",
                    )
                )

    return ShipmentSheetResult(
        sheet_name=worksheet.title,
        found_columns=found_columns,
        missing_required_columns=missing_required,
        missing_recommended_columns=missing_recommended,
        rows_read=rows_read,
        total_rows_removed=total_rows_removed,
        valid_rows=valid_rows,
        unique_shipments=len(shipment_values),
        unique_deliveries=len(delivery_values),
        errors=errors,
        warnings=warnings,
        preview_columns=preview_columns,
        preview_rows=preview_rows,
    )


def parse_shipment_workbook(file_obj):
    """Read and validate shipment rows from an XLSX file object without saving it."""
    if hasattr(file_obj, "seek"):
        file_obj.seek(0)
    try:
        workbook = load_workbook(file_obj, read_only=True, data_only=True)
    except (BadZipFile, InvalidFileException, OSError, EOFError, ValueError) as error:
        raise ShipmentWorkbookError(
            "The workbook could not be opened. Make sure it is a valid, unencrypted .xlsx file."
        ) from error

    try:
        if not workbook.worksheets:
            raise ShipmentWorkbookError("The workbook does not contain any sheets.")
        try:
            sheets = [_parse_sheet(worksheet) for worksheet in workbook.worksheets]
        except (BadZipFile, InvalidFileException, OSError, EOFError, ValueError) as error:
            raise ShipmentWorkbookError(
                "The workbook could not be opened. Make sure it is a valid, unencrypted .xlsx file."
            ) from error
        return ShipmentImportResult(sheets=sheets)
    finally:
        workbook.close()
