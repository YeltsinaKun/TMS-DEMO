from dataclasses import dataclass

SNAPSHOT_VERSION = 1
DISPLAY_MESSAGE_LIMIT = 20
DISPLAY_MESSAGE_LENGTH = 200


@dataclass(frozen=True)
class SnapshotMessage:
    row_number: int | None
    message: str


@dataclass(frozen=True)
class SnapshotPreviewRow:
    row_number: int
    values: tuple[str, ...]


@dataclass(frozen=True)
class SnapshotSheet:
    sheet_name: str
    found_columns: tuple[str, ...]
    missing_recommended_columns: tuple[str, ...]
    rows_read: int
    total_rows_removed: int
    valid_rows: int
    unique_shipments: int
    unique_deliveries: int
    preview_columns: tuple[str, ...]
    preview_rows: tuple[SnapshotPreviewRow, ...]
    errors: tuple[SnapshotMessage, ...]
    warnings: tuple[SnapshotMessage, ...]
    error_total: int
    warning_total: int
    is_valid: bool


@dataclass(frozen=True)
class SnapshotResult:
    sheets: tuple[SnapshotSheet, ...]

    @property
    def is_valid(self):
        return all(sheet.is_valid for sheet in self.sheets)


def result_to_snapshot(result) -> dict:
    """Serialize only validation fields rendered by the Import result template."""
    sheets = []
    for sheet in result.sheets:
        sheets.append(
            {
                "sheet_name": sheet.sheet_name,
                "found_columns": list(sheet.found_columns),
                "missing_recommended_columns": list(sheet.missing_recommended_columns),
                "rows_read": sheet.rows_read,
                "total_rows_removed": sheet.total_rows_removed,
                "valid_rows": sheet.valid_rows,
                "unique_shipments": sheet.unique_shipments,
                "unique_deliveries": sheet.unique_deliveries,
                "preview_columns": list(sheet.preview_columns),
                "preview_rows": [
                    {"row_number": row.row_number, "values": list(row.values)}
                    for row in sheet.preview_rows
                ],
                "is_valid": sheet.is_valid,
                "errors": [_message_snapshot(message) for message in sheet.errors[:20]],
                "warnings": [_message_snapshot(message) for message in sheet.warnings[:20]],
                "error_total": len(sheet.errors),
                "warning_total": len(sheet.warnings),
            }
        )
    return {"sheets": sheets}


def snapshot_to_display_result(snapshot):
    """Create template-only display data; never pass this result to shipment storage."""
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("sheets"), list):
        raise ValueError("Invalid shipment import validation snapshot.")

    sheets = []
    for sheet in snapshot["sheets"]:
        sheets.append(
            SnapshotSheet(
                sheet_name=sheet["sheet_name"],
                found_columns=tuple(sheet["found_columns"]),
                missing_recommended_columns=tuple(sheet["missing_recommended_columns"]),
                rows_read=sheet["rows_read"],
                total_rows_removed=sheet["total_rows_removed"],
                valid_rows=sheet["valid_rows"],
                unique_shipments=sheet["unique_shipments"],
                unique_deliveries=sheet["unique_deliveries"],
                preview_columns=tuple(sheet["preview_columns"]),
                preview_rows=tuple(
                    SnapshotPreviewRow(
                        row_number=row["row_number"],
                        values=tuple(row["values"]),
                    )
                    for row in sheet["preview_rows"]
                ),
                errors=tuple(_display_message(message) for message in sheet["errors"]),
                warnings=tuple(_display_message(message) for message in sheet["warnings"]),
                error_total=sheet["error_total"],
                warning_total=sheet["warning_total"],
                is_valid=sheet["is_valid"],
            )
        )
    return SnapshotResult(sheets=tuple(sheets))


def _message_snapshot(message):
    return {
        "row_number": message.row_number,
        "message": str(message.message)[:DISPLAY_MESSAGE_LENGTH],
    }


def _display_message(message):
    return SnapshotMessage(
        row_number=message["row_number"],
        message=message["message"],
    )
