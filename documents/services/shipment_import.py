import re
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

REQUIRED_COLUMNS = ("Truck", "Shipment", "Delivery", "Material", "PC", "Name ship")
RECOMMENDED_COLUMNS = ("Order_no", "Ship_to", "District", "Description")
PREVIEW_COLUMNS = REQUIRED_COLUMNS + RECOMMENDED_COLUMNS
MAX_DATA_ROWS_PER_SHEET = 50_000
PREVIEW_ROW_LIMIT = 10
COLUMN_ALIASES = {
    "truck": ("truck",),
    "shipment": ("shipment",),
    "delivery": ("delivery", "deliveryno"),
    "material": ("material",),
    "pc": ("pc", "qty"),
    "nameship": ("nameship", "customername"),
    "orderno": ("orderno",),
    "shipto": ("shipto",),
    "district": ("district",),
    "description": ("description", "materialdesc"),
}
ALIAS_TO_COLUMN = {
    alias: canonical for canonical, aliases in COLUMN_ALIASES.items() for alias in aliases
}
CANONICAL_COLUMN_KEYS = dict(
    zip(REQUIRED_COLUMNS + RECOMMENDED_COLUMNS, COLUMN_ALIASES, strict=True)
)


@dataclass(frozen=True)
class ShipmentImportMessage:
    row_number: int | None
    message: str


@dataclass(frozen=True)
class ShipmentPreviewRow:
    row_number: int
    values: tuple[str, ...]


@dataclass(frozen=True)
class ShipmentImportLine:
    source_sheet: str
    source_row: int
    shipment_no: int
    delivery_no: int
    truck_code: str
    order_no: str
    ship_to: str
    customer_name: str
    district: str
    material_code: str
    description: str
    pc: int


@dataclass
class ShipmentImportShipment:
    shipment_no: int
    lines: list[ShipmentImportLine] = field(default_factory=list)


@dataclass
class ShipmentSheetResult:
    sheet_name: str
    found_columns: tuple[str, ...]
    missing_required_columns: tuple[str, ...]
    missing_recommended_columns: tuple[str, ...]
    duplicate_required_columns: tuple[str, ...]
    rows_read: int
    total_rows_removed: int
    valid_rows: int
    unique_shipments: int
    unique_deliveries: int
    errors: list[ShipmentImportMessage]
    warnings: list[ShipmentImportMessage]
    preview_columns: tuple[str, ...]
    preview_rows: list[ShipmentPreviewRow]
    import_lines: list[ShipmentImportLine]

    @property
    def is_valid(self):
        return not self.errors


@dataclass
class ShipmentImportResult:
    sheets: list[ShipmentSheetResult]
    shipments: list[ShipmentImportShipment]
    warnings: list[ShipmentImportMessage]

    @property
    def is_valid(self):
        return all(sheet.is_valid for sheet in self.sheets)


class ShipmentWorkbookError(ValueError):
    """The uploaded file is not a readable XLSX workbook."""


def _header_key(value):
    if value is None:
        return ""
    return "".join(character for character in str(value).casefold() if character.isalnum())


def _column_key(value):
    header_key = _header_key(value)
    return ALIAS_TO_COLUMN.get(header_key, header_key)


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


def _is_blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _cell(row, column_index):
    if column_index is None or column_index >= len(row):
        return None
    return row[column_index]


def _truck_code(value):
    return _display_value(value).split("_", maxsplit=1)[0].strip()


def _is_total_row(shipment_value, delivery_value):
    if not isinstance(shipment_value, str):
        return False
    shipment_label = shipment_value.strip().casefold()
    if re.fullmatch(r"\d+\s+total", shipment_label):
        return True
    return _is_blank(delivery_value) and shipment_label.endswith(" total")


def _row_signature(row, header_row):
    occurrences = defaultdict(int)
    signature = []
    for index, value in enumerate(row):
        if _is_blank(value):
            continue
        key = _column_key(_cell(header_row, index))
        if key:
            occurrence = occurrences[key]
            occurrences[key] += 1
            signature.append((key, occurrence, value))
        else:
            signature.append(("", index, value))
    return tuple(sorted(signature, key=lambda item: (item[0], item[1])))


def _preview_row(row_number, row, column_indexes, preview_columns):
    values = []
    for column in preview_columns:
        column_key = CANONICAL_COLUMN_KEYS[column]
        value = _cell(row, column_indexes.get(column_key))
        if column_key == "truck":
            value = _truck_code(value)
        values.append(_display_value(value))
    return ShipmentPreviewRow(row_number=row_number, values=tuple(values))


def _parse_sheet(worksheet):
    header_row = next(worksheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
    normalized_headers = {_header_key(value) for value in header_row}
    is_new_order_export = {
        "deliveryno",
        "qty",
        "customername",
        "materialdesc",
    }.issubset(normalized_headers)
    column_indexes = {}
    header_counts = defaultdict(int)
    for index, value in enumerate(header_row):
        key = _column_key(value)
        if key:
            header_counts[key] += 1
            column_indexes.setdefault(key, index)

    missing_required = tuple(
        column for column in REQUIRED_COLUMNS if CANONICAL_COLUMN_KEYS[column] not in column_indexes
    )
    duplicate_required = tuple(
        column for column in REQUIRED_COLUMNS if header_counts[CANONICAL_COLUMN_KEYS[column]] > 1
    )
    duplicate_recommended = tuple(
        column for column in RECOMMENDED_COLUMNS if header_counts[CANONICAL_COLUMN_KEYS[column]] > 1
    )
    missing_recommended = tuple(
        column
        for column in RECOMMENDED_COLUMNS
        if CANONICAL_COLUMN_KEYS[column] not in column_indexes
        and not (is_new_order_export and column == "District")
    )
    found_columns = tuple(
        column for column in PREVIEW_COLUMNS if CANONICAL_COLUMN_KEYS[column] in column_indexes
    )

    errors = [
        ShipmentImportMessage(None, f"Missing required column: {column}.")
        for column in missing_required
    ]
    errors.extend(
        ShipmentImportMessage(None, f"Duplicate required column: {column}.")
        for column in duplicate_required
    )
    errors.extend(
        ShipmentImportMessage(None, f"Duplicate recommended column: {column}.")
        for column in duplicate_recommended
    )
    warnings = [
        ShipmentImportMessage(None, f"Recommended column is missing: {column}.")
        for column in missing_recommended
    ]
    preview_rows = []
    shipment_values = set()
    delivery_values = set()
    import_lines = []
    row_signatures = defaultdict(list)
    rows_read = 0
    total_rows_removed = 0
    valid_rows = 0
    has_invalid_headers = bool(missing_required or duplicate_required or duplicate_recommended)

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
            preview_rows.append(_preview_row(row_number, row, column_indexes, found_columns))

        if has_invalid_headers:
            continue

        row_errors = []
        shipment_no = _parse_integer(shipment_value)
        if shipment_no is None or shipment_no <= 0:
            row_errors.append("Shipment must be a positive whole number.")

        delivery_no = _parse_integer(delivery_value)
        if _is_blank(delivery_value):
            row_errors.append("Delivery is required.")
        elif delivery_no is None or delivery_no <= 0:
            row_errors.append("Delivery must be a positive whole number.")

        pc = _parse_integer(_cell(row, column_indexes["pc"]))
        if pc is None or pc < 0:
            row_errors.append("PC must be a non-negative whole number.")

        customer_name = _display_value(_cell(row, column_indexes["nameship"]))
        if not customer_name:
            row_errors.append("Name ship is required.")

        material_code = _display_value(_cell(row, column_indexes["material"]))

        if row_errors:
            errors.extend(ShipmentImportMessage(row_number, message) for message in row_errors)
            continue

        truck_code = _truck_code(_cell(row, column_indexes["truck"]))
        order_no = _display_value(_cell(row, column_indexes.get("orderno")))
        ship_to = _display_value(_cell(row, column_indexes.get("shipto")))
        district = _display_value(_cell(row, column_indexes.get("district")))
        description = _display_value(_cell(row, column_indexes.get("description")))
        import_line = ShipmentImportLine(
            source_sheet=worksheet.title,
            source_row=row_number,
            shipment_no=shipment_no,
            delivery_no=delivery_no,
            truck_code=truck_code,
            order_no=order_no,
            ship_to=ship_to,
            customer_name=customer_name,
            district=district,
            material_code=material_code,
            description=description,
            pc=pc,
        )
        import_lines.append(import_line)
        row_signatures[_row_signature(row, header_row)].append(import_line)
        valid_rows += 1
        shipment_values.add(shipment_no)
        delivery_values.add(delivery_no)

    return (
        ShipmentSheetResult(
            sheet_name=worksheet.title,
            found_columns=found_columns,
            missing_required_columns=missing_required,
            missing_recommended_columns=missing_recommended,
            duplicate_required_columns=duplicate_required,
            rows_read=rows_read,
            total_rows_removed=total_rows_removed,
            valid_rows=valid_rows,
            unique_shipments=len(shipment_values),
            unique_deliveries=len(delivery_values),
            errors=errors,
            warnings=warnings,
            preview_columns=found_columns,
            preview_rows=preview_rows,
            import_lines=import_lines,
        ),
        row_signatures,
    )


def _add_workbook_warnings(sheets, signatures):
    warnings = []
    sheets_by_name = {sheet.sheet_name: sheet for sheet in sheets}

    def add_warning(source_sheet, warning):
        warnings.append(warning)
        sheets_by_name[source_sheet].warnings.append(warning)

    for sheet in sheets:
        lines_by_shipment = defaultdict(list)
        for line in sheet.import_lines:
            lines_by_shipment[line.shipment_no].append(line)
        for shipment_no, lines in lines_by_shipment.items():
            truck_codes = list(dict.fromkeys(line.truck_code for line in lines if line.truck_code))
            if len(truck_codes) > 1:
                first_line = lines[0]
                add_warning(
                    sheet.sheet_name,
                    ShipmentImportMessage(
                        first_line.source_row,
                        f"Shipment {shipment_no} appears under multiple trucks: "
                        f"{', '.join(truck_codes)}.",
                    ),
                )

        for signature_lines in signatures.get(sheet.sheet_name, {}).values():
            if len(signature_lines) < 2:
                continue
            first_line = signature_lines[0]
            locations = ", ".join(
                f"{line.source_sheet} row {line.source_row}" for line in signature_lines
            )
            add_warning(
                sheet.sheet_name,
                ShipmentImportMessage(
                    first_line.source_row,
                    f"Identical row appears more than once: {locations}.",
                ),
            )
    return warnings


def _group_shipments(sheets):
    grouped = {}
    for sheet in sheets:
        for line in sheet.import_lines:
            shipment = grouped.setdefault(
                line.shipment_no, ShipmentImportShipment(shipment_no=line.shipment_no)
            )
            shipment.lines.append(line)
    return list(grouped.values())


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
        parsed_sheets = []
        row_signatures = {}
        for worksheet in workbook.worksheets:
            sheet, sheet_signatures = _parse_sheet(worksheet)
            parsed_sheets.append(sheet)
            row_signatures[worksheet.title] = sheet_signatures

        try:
            warnings = _add_workbook_warnings(parsed_sheets, row_signatures)
        except (BadZipFile, InvalidFileException, OSError, EOFError, ValueError) as error:
            raise ShipmentWorkbookError(
                "The workbook could not be opened. Make sure it is a valid, unencrypted .xlsx file."
            ) from error
        return ShipmentImportResult(
            sheets=parsed_sheets,
            shipments=_group_shipments(parsed_sheets),
            warnings=warnings,
        )
    finally:
        workbook.close()
