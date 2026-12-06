import csv
from datetime import date, datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from dispatch.models import CostType, OrderTripAllocation, Trip, TripCost
from fleet.models import Driver, Vehicle, VehicleType
from orders.models import Order, Route
from partners.models import Customer, Location


class RowImportError(ValueError):
    """A row-level data problem that can be reported without aborting the file."""


HEADERS = {
    "customers": [
        "id",
        "code",
        "name",
        "tax_code",
        "phone",
        "email",
        "address",
        "province",
        "payment_terms_days",
        "is_active",
    ],
    "locations": ["id", "code", "name", "address", "province", "lat", "lng", "location_type"],
    "vehicle_types": [
        "id",
        "name",
        "payload_kg",
        "fuel_l_per_100km_loaded",
        "fuel_l_per_100km_empty",
    ],
    "vehicles": ["id", "plate_number", "vehicle_type_id", "year", "status", "home_location_id"],
    "drivers": ["id", "code", "full_name", "phone", "license_class", "status", "hired_date"],
    "routes": [
        "id",
        "origin_location_id",
        "destination_location_id",
        "distance_km",
        "toll_cost_vnd",
        "base_rate_per_ton_vnd",
    ],
    "orders": [
        "id",
        "order_code",
        "customer_id",
        "pickup_location_id",
        "delivery_location_id",
        "cargo_description",
        "weight_kg",
        "volume_m3",
        "requested_pickup_at",
        "requested_delivery_at",
        "actual_delivery_at",
        "revenue_vnd",
        "status",
        "trip_id",
        "created_at",
    ],
    "trips": [
        "id",
        "trip_code",
        "vehicle_id",
        "driver_id",
        "route_id",
        "planned_start_at",
        "planned_end_at",
        "actual_start_at",
        "actual_end_at",
        "distance_km_actual",
        "is_empty_return",
        "status",
        "closed_at",
    ],
    "trip_costs": [
        "id",
        "trip_id",
        "cost_type",
        "amount_vnd",
        "incurred_at",
        "entered_at",
        "note",
    ],
    "cost_types": ["id", "code", "name_vi"],
    "order_trip_allocations": ["id", "order_id", "trip_id", "weight_kg", "revenue_vnd_allocated"],
}

FILE_ORDER = [
    "customers",
    "locations",
    "vehicle_types",
    "vehicles",
    "drivers",
    "routes",
    "orders",
    "cost_types",
    "trips",
    "trip_costs",
    "order_trip_allocations",
]


def _required(row, field):
    value = row.get(field)
    if value is None or value == "":
        raise RowImportError(f"{field} bị trống")
    return value


def _integer(row, field):
    try:
        return int(_required(row, field))
    except (TypeError, ValueError) as exc:
        raise RowImportError(f"{field} không phải số nguyên") from exc


def _floating(row, field):
    try:
        return float(_required(row, field))
    except (TypeError, ValueError) as exc:
        raise RowImportError(f"{field} không phải số thực") from exc


def _boolean(row, field):
    value = _required(row, field).lower()
    if value not in {"true", "false"}:
        raise RowImportError(f"{field} phải là true hoặc false")
    return value == "true"


def _date(row, field):
    try:
        return date.fromisoformat(_required(row, field))
    except (TypeError, ValueError) as exc:
        raise RowImportError(f"{field} không phải ngày ISO hợp lệ") from exc


def _datetime(row, field, optional=False):
    value = row.get(field)
    if value in (None, "") and optional:
        return None
    try:
        parsed = datetime.fromisoformat(_required(row, field).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise RowImportError(f"{field} không phải ngày giờ ISO hợp lệ") from exc
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def _text(row, field):
    return _required(row, field)


def _related(model, raw_id, field):
    try:
        return model.objects.get(pk=int(raw_id))
    except (model.DoesNotExist, TypeError, ValueError) as exc:
        raise RowImportError(f"{field}={raw_id!r} không tồn tại hoặc không hợp lệ") from exc


def _related_by_code(model, code, field):
    try:
        return model.objects.get(code=code)
    except model.DoesNotExist as exc:
        raise RowImportError(f"{field}={code!r} không tồn tại") from exc


def _choice(model, field, value):
    allowed = {choice[0] for choice in model._meta.get_field(field).choices}
    if value not in allowed:
        raise RowImportError(f"{field}={value!r} không hợp lệ")
    return value


class Command(BaseCommand):
    help = "Import các CSV demo TMS theo thứ tự khóa ngoại và cập nhật idempotent."

    def add_arguments(self, parser):
        parser.add_argument("--dir", default="data_small", help="Thư mục chứa 11 CSV TMS")

    def handle(self, *args, **options):
        output_stream = getattr(self.stdout, "_out", None)
        if hasattr(output_stream, "reconfigure"):
            output_stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        source_dir = Path(options["dir"])
        if not source_dir.is_absolute():
            source_dir = Path.cwd() / source_dir
        if not source_dir.is_dir():
            raise CommandError(f"Không tìm thấy thư mục CSV: {source_dir}")

        self.source_dir = source_dir
        self.stats = {
            name: {"read": 0, "created": 0, "updated": 0, "skipped": 0, "reasons": []}
            for name in FILE_ORDER
        }
        self.pending_order_trips = []
        self.imported_trip_ids = set()

        importers = {
            "customers": (Customer, self._customer, ("code",)),
            "locations": (Location, self._location, ("code",)),
            "vehicle_types": (VehicleType, self._vehicle_type, ("name",)),
            "vehicles": (Vehicle, self._vehicle, ("plate_number",)),
            "drivers": (Driver, self._driver, ("code",)),
            "routes": (Route, self._route, ("origin_location_id", "destination_location_id")),
            "orders": (Order, self._order, ("order_code",)),
            "cost_types": (CostType, self._cost_type, ("code",)),
            "trips": (Trip, self._trip, ("trip_code",)),
            "order_trip_allocations": (
                OrderTripAllocation,
                self._allocation,
                ("order_id", "trip_id"),
            ),
        }

        try:
            for name in FILE_ORDER:
                if name == "trip_costs":
                    self._import_trip_costs()
                    continue
                model, parser, _natural_key = importers[name]
                self._import_file(name, model, parser)
                if name == "trips":
                    self._resolve_order_trips()
        except IntegrityError as exc:
            self.stats[name]["created"] = 0
            self.stats[name]["updated"] = 0
            self._print_summary()
            raise CommandError(
                f"{name}.csv: đã rollback toàn bộ transaction của file do lỗi ràng buộc: {exc}"
            ) from exc

        self._print_summary()
        checks = self._verify()
        if not all(checks):
            raise CommandError("Có kiểm tra sau import thất bại; xem kết quả PASS/FAIL phía trên.")

    def _read_rows(self, name):
        path = self.source_dir / f"{name}.csv"
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
                reader = csv.DictReader(csv_file)
                if reader.fieldnames != HEADERS[name]:
                    raise CommandError(
                        f"{path.name}: header không khớp model/script. "
                        f"Mong đợi {HEADERS[name]!r}, nhận được {reader.fieldnames!r}."
                    )
                return list(reader)
        except OSError as exc:
            raise CommandError(f"Không đọc được {path}: {exc}") from exc

    def _record_row_error(self, name, line_number, reason):
        info = self.stats[name]
        info["skipped"] += 1
        if len(info["reasons"]) < 20:
            info["reasons"].append(f"dòng {line_number}: {reason}")

    def _import_file(self, name, model, parser):
        rows = self._read_rows(name)
        info = self.stats[name]
        try:
            with transaction.atomic():
                for line_number, row in enumerate(rows, start=2):
                    info["read"] += 1
                    try:
                        if None in row:
                            raise RowImportError("có thêm cột ngoài header")
                        natural, defaults, extra = parser(row)
                        existing = model.objects.filter(**natural).first()
                        previous = None
                        if existing:
                            if existing.pk != defaults["id"]:
                                raise RowImportError(
                                    f"id={defaults['id']} xung đột với khóa tự nhiên đã có"
                                )
                            if extra.get("pending_trip_id") is not None:
                                previous = {
                                    field.attname: getattr(existing, field.attname)
                                    for field in model._meta.concrete_fields
                                    if not field.primary_key
                                }
                        obj, created = model.objects.update_or_create(
                            **natural,
                            defaults=defaults,
                        )
                        if "created_at" in defaults:
                            model.objects.filter(pk=obj.pk).update(
                                created_at=defaults["created_at"]
                            )
                        info["created" if created else "updated"] += 1
                        if name == "trips":
                            self.imported_trip_ids.add(obj.pk)
                        if extra.get("pending_trip_id") is not None:
                            self.pending_order_trips.append(
                                {
                                    "pk": obj.pk,
                                    "trip_id": extra["pending_trip_id"],
                                    "line": line_number,
                                    "created": created,
                                    "previous": previous,
                                }
                            )
                    except RowImportError as exc:
                        self._record_row_error(name, line_number, str(exc))
        except IntegrityError as exc:
            raise IntegrityError(f"{name}.csv transaction rollback: {exc}") from exc

    def _resolve_order_trips(self):
        name = "orders"
        info = self.stats[name]
        with transaction.atomic():
            for pending in self.pending_order_trips:
                if pending["trip_id"] in self.imported_trip_ids:
                    Order.objects.filter(pk=pending["pk"]).update(trip_id=pending["trip_id"])
                    continue
                if pending["created"]:
                    Order.objects.filter(pk=pending["pk"]).delete()
                    info["created"] -= 1
                else:
                    Order.objects.filter(pk=pending["pk"]).update(**pending["previous"])
                    info["updated"] -= 1
                info["skipped"] += 1
                if len(info["reasons"]) < 20:
                    info["reasons"].append(
                        f"dòng {pending['line']}: trip_id={pending['trip_id']} không tồn tại"
                    )
        self.pending_order_trips.clear()

    def _import_trip_costs(self):
        name = "trip_costs"
        rows = self._read_rows(name)
        info = self.stats[name]
        info["read"] = len(rows)
        parsed_rows = []
        with transaction.atomic():
            for line_number, row in enumerate(rows, start=2):
                try:
                    if None in row:
                        raise RowImportError("có thêm cột ngoài header")
                    trip = _related(Trip, _required(row, "trip_id"), "trip_id")
                    cost_type = _related_by_code(CostType, _text(row, "cost_type"), "cost_type")
                    parsed_rows.append(
                        {
                            "id": _integer(row, "id"),
                            "trip": trip,
                            "cost_type": cost_type,
                            "amount_vnd": _integer(row, "amount_vnd"),
                            "incurred_at": _datetime(row, "incurred_at"),
                            "entered_at": _datetime(row, "entered_at"),
                            "note": _text(row, "note"),
                            "line": line_number,
                        }
                    )
                except RowImportError as exc:
                    self._record_row_error(name, line_number, str(exc))

            old_ids = set(
                TripCost.objects.filter(trip_id__in=self.imported_trip_ids).values_list(
                    "pk", flat=True
                )
            )
            TripCost.objects.filter(trip_id__in=self.imported_trip_ids).delete()
            try:
                for row in parsed_rows:
                    was_present = row["id"] in old_ids
                    TripCost.objects.create(
                        id=row["id"],
                        trip=row["trip"],
                        cost_type=row["cost_type"],
                        amount_vnd=row["amount_vnd"],
                        incurred_at=row["incurred_at"],
                        entered_at=row["entered_at"],
                        note=row["note"],
                    )
                    info["updated" if was_present else "created"] += 1
            except IntegrityError:
                raise

    def _customer(self, row):
        return (
            {"code": _text(row, "code")},
            {
                "id": _integer(row, "id"),
                "code": _text(row, "code"),
                "name": _text(row, "name"),
                "tax_code": _text(row, "tax_code"),
                "phone": _text(row, "phone"),
                "email": _text(row, "email"),
                "address": _text(row, "address"),
                "province": _text(row, "province"),
                "payment_terms_days": _integer(row, "payment_terms_days"),
                "is_active": _boolean(row, "is_active"),
            },
            {},
        )

    def _location(self, row):
        return (
            {"code": _text(row, "code")},
            {
                "id": _integer(row, "id"),
                "code": _text(row, "code"),
                "name": _text(row, "name"),
                "address": _text(row, "address"),
                "province": _text(row, "province"),
                "lat": _floating(row, "lat"),
                "lng": _floating(row, "lng"),
                "location_type": _choice(Location, "location_type", _text(row, "location_type")),
            },
            {},
        )

    def _vehicle_type(self, row):
        return (
            {"name": _text(row, "name")},
            {
                "id": _integer(row, "id"),
                "name": _text(row, "name"),
                "payload_kg": _integer(row, "payload_kg"),
                "fuel_l_per_100km_loaded": _floating(row, "fuel_l_per_100km_loaded"),
                "fuel_l_per_100km_empty": _floating(row, "fuel_l_per_100km_empty"),
            },
            {},
        )

    def _vehicle(self, row):
        status = _choice(Vehicle, "status", _text(row, "status"))
        return (
            {"plate_number": _text(row, "plate_number")},
            {
                "id": _integer(row, "id"),
                "plate_number": _text(row, "plate_number"),
                "vehicle_type": _related(
                    VehicleType, row.get("vehicle_type_id"), "vehicle_type_id"
                ),
                "year": _integer(row, "year"),
                "status": status,
                "home_location": _related(
                    Location, row.get("home_location_id"), "home_location_id"
                ),
            },
            {},
        )

    def _driver(self, row):
        return (
            {"code": _text(row, "code")},
            {
                "id": _integer(row, "id"),
                "code": _text(row, "code"),
                "full_name": _text(row, "full_name"),
                "phone": _text(row, "phone"),
                "license_class": _choice(Driver, "license_class", _text(row, "license_class")),
                "status": _choice(Driver, "status", _text(row, "status")),
                "hired_date": _date(row, "hired_date"),
            },
            {},
        )

    def _route(self, row):
        origin = _related(Location, row.get("origin_location_id"), "origin_location_id")
        destination = _related(
            Location, row.get("destination_location_id"), "destination_location_id"
        )
        return (
            {"origin_location_id": origin.pk, "destination_location_id": destination.pk},
            {
                "id": _integer(row, "id"),
                "origin_location": origin,
                "destination_location": destination,
                "distance_km": _integer(row, "distance_km"),
                "toll_cost_vnd": _integer(row, "toll_cost_vnd"),
                "base_rate_per_ton_vnd": _integer(row, "base_rate_per_ton_vnd"),
            },
            {},
        )

    def _order(self, row):
        trip_id = row.get("trip_id")
        parsed_trip_id = None if trip_id in (None, "") else _integer(row, "trip_id")
        defaults = {
            "id": _integer(row, "id"),
            "order_code": _text(row, "order_code"),
            "customer": _related(Customer, row.get("customer_id"), "customer_id"),
            "pickup_location": _related(
                Location, row.get("pickup_location_id"), "pickup_location_id"
            ),
            "delivery_location": _related(
                Location, row.get("delivery_location_id"), "delivery_location_id"
            ),
            "cargo_description": _text(row, "cargo_description"),
            "weight_kg": _integer(row, "weight_kg"),
            "volume_m3": _floating(row, "volume_m3"),
            "requested_pickup_at": _datetime(row, "requested_pickup_at"),
            "requested_delivery_at": _datetime(row, "requested_delivery_at"),
            "actual_delivery_at": _datetime(row, "actual_delivery_at", optional=True),
            "revenue_vnd": _integer(row, "revenue_vnd"),
            "status": _choice(Order, "status", _text(row, "status")),
            "trip": None,
            "created_at": _datetime(row, "created_at"),
        }
        if defaults["weight_kg"] <= 0:
            raise RowImportError("weight_kg phải lớn hơn 0")
        if defaults["revenue_vnd"] < 0:
            raise RowImportError("revenue_vnd không được âm")
        return (
            {"order_code": defaults["order_code"]},
            defaults,
            {
                "pending_trip_id": parsed_trip_id,
            },
        )

    def _cost_type(self, row):
        return (
            {"code": _text(row, "code")},
            {
                "id": _integer(row, "id"),
                "code": _text(row, "code"),
                "name_vi": _text(row, "name_vi"),
            },
            {},
        )

    def _trip(self, row):
        trip_code = _text(row, "trip_code")
        return (
            {"trip_code": trip_code},
            {
                "id": _integer(row, "id"),
                "trip_code": trip_code,
                "vehicle": _related(Vehicle, row.get("vehicle_id"), "vehicle_id"),
                "driver": _related(Driver, row.get("driver_id"), "driver_id"),
                "route": _related(Route, row.get("route_id"), "route_id"),
                "planned_start_at": _datetime(row, "planned_start_at"),
                "planned_end_at": _datetime(row, "planned_end_at"),
                "actual_start_at": _datetime(row, "actual_start_at", optional=True),
                "actual_end_at": _datetime(row, "actual_end_at", optional=True),
                "distance_km_actual": _integer(row, "distance_km_actual"),
                "is_empty_return": _boolean(row, "is_empty_return"),
                "status": _choice(Trip, "status", _text(row, "status")),
                "closed_at": _datetime(row, "closed_at", optional=True),
            },
            {},
        )

    def _allocation(self, row):
        order = _related(Order, row.get("order_id"), "order_id")
        trip = _related(Trip, row.get("trip_id"), "trip_id")
        return (
            {"order_id": order.pk, "trip_id": trip.pk},
            {
                "id": _integer(row, "id"),
                "order": order,
                "trip": trip,
                "weight_kg": _integer(row, "weight_kg"),
                "revenue_vnd_allocated": _integer(row, "revenue_vnd_allocated"),
            },
            {},
        )

    def _print_summary(self):
        self.stdout.write("Báo cáo import CSV:")
        for name in FILE_ORDER:
            info = self.stats[name]
            self.stdout.write(
                f"{name}.csv: đọc {info['read']}, tạo {info['created']}, "
                f"cập nhật {info['updated']}, bỏ qua {info['skipped']}"
            )
            for reason in info["reasons"]:
                self.stdout.write(f"  - {reason}")
            remaining = info["skipped"] - len(info["reasons"])
            if remaining > 0:
                self.stdout.write(f"  - còn {remaining} dòng lỗi khác")

    def _verify(self):
        checks = []
        models = {
            "customers": Customer,
            "locations": Location,
            "vehicle_types": VehicleType,
            "vehicles": Vehicle,
            "drivers": Driver,
            "routes": Route,
            "orders": Order,
            "trips": Trip,
            "trip_costs": TripCost,
            "cost_types": CostType,
            "order_trip_allocations": OrderTripAllocation,
        }
        self.stdout.write("Kiểm tra sau import:")
        count_mismatches = []
        for name in FILE_ORDER:
            expected = self.stats[name]["read"] - self.stats[name]["skipped"]
            actual = models[name].objects.count()
            if actual != expected:
                count_mismatches.append(f"{name}: DB={actual}, hợp lệ={expected}")
        passed = not count_mismatches
        checks.append(passed)
        detail = "" if passed else f" ({'; '.join(count_mismatches)})"
        self._write_check(passed, f"số bản ghi DB khớp số dòng hợp lệ của 11 CSV{detail}")

        orphaned_orders = (
            Order.objects.filter(trip_id__isnull=False)
            .exclude(trip_id__in=Trip.objects.values("pk"))
            .count()
        )
        passed = orphaned_orders == 0
        checks.append(passed)
        self._write_check(passed, f"orders.trip_id có chuyến tồn tại (mồ côi: {orphaned_orders})")

        invalid_allocations = 0
        split_order_ids = OrderTripAllocation.objects.values_list("order_id", flat=True).distinct()
        for order in Order.objects.filter(pk__in=split_order_ids):
            allocated = OrderTripAllocation.objects.filter(order=order).aggregate(
                total=Sum("revenue_vnd_allocated")
            )["total"]
            if allocated != order.revenue_vnd:
                invalid_allocations += 1
        passed = invalid_allocations == 0
        checks.append(passed)
        self._write_check(
            passed,
            f"doanh thu phân bổ khớp doanh thu đơn tách (lệch: {invalid_allocations})",
        )

        overlaps = self._count_schedule_overlaps()
        passed = overlaps == 0
        checks.append(passed)
        self._write_check(passed, f"không trùng lịch xe/tài xế (cặp trùng: {overlaps})")
        return checks

    def _write_check(self, passed, message):
        label = "PASS" if passed else "FAIL"
        self.stdout.write(f"[{label}] {message}")

    def _count_schedule_overlaps(self):
        trip_rows = Trip.objects.select_related("vehicle", "driver")
        groups = {"vehicle": {}, "driver": {}}
        for trip in trip_rows:
            start = min(trip.planned_start_at, trip.actual_start_at or trip.planned_start_at)
            end = max(trip.planned_end_at, trip.actual_end_at or trip.planned_end_at)
            for kind, key in (("vehicle", trip.vehicle_id), ("driver", trip.driver_id)):
                groups[kind].setdefault(key, []).append((start, end))
        overlaps = 0
        for grouped in groups.values():
            for intervals in grouped.values():
                intervals.sort()
                for index, (start, end) in enumerate(intervals):
                    for next_start, next_end in intervals[index + 1 :]:
                        if next_start >= end:
                            break
                        if max(start, next_start) < min(end, next_end):
                            overlaps += 1
        return overlaps
