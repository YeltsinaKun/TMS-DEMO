import csv
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase

from dispatch.models import CostType, OrderTripAllocation, Trip, TripCost
from fleet.models import Driver, Vehicle, VehicleType
from orders.models import Order, Route
from partners.models import Customer, Location

HEADERS = {
    "customers": "id,code,name,tax_code,phone,email,address,province,payment_terms_days,is_active",
    "locations": "id,code,name,address,province,lat,lng,location_type",
    "vehicle_types": "id,name,payload_kg,fuel_l_per_100km_loaded,fuel_l_per_100km_empty",
    "vehicles": "id,plate_number,vehicle_type_id,year,status,home_location_id",
    "drivers": "id,code,full_name,phone,license_class,status,hired_date",
    "routes": (
        "id,origin_location_id,destination_location_id,distance_km,toll_cost_vnd,"
        "base_rate_per_ton_vnd"
    ),
    "orders": (
        "id,order_code,customer_id,pickup_location_id,delivery_location_id,cargo_description,"
        "weight_kg,volume_m3,requested_pickup_at,requested_delivery_at,actual_delivery_at,"
        "revenue_vnd,status,trip_id,created_at"
    ),
    "trips": (
        "id,trip_code,vehicle_id,driver_id,route_id,planned_start_at,planned_end_at,"
        "actual_start_at,actual_end_at,distance_km_actual,is_empty_return,status,closed_at"
    ),
    "trip_costs": "id,trip_id,cost_type,amount_vnd,incurred_at,entered_at,note",
    "cost_types": "id,code,name_vi",
    "order_trip_allocations": "id,order_id,trip_id,weight_kg,revenue_vnd_allocated",
}

SAMPLE_ROWS = {
    "customers": [
        {
            "id": 1,
            "code": "KH-TEST-1",
            "name": "Khách kiểm thử",
            "tax_code": "1234567890",
            "phone": "0900000001",
            "email": "test@example.vn",
            "address": "Quận 1",
            "province": "TP. Hồ Chí Minh",
            "payment_terms_days": 30,
            "is_active": "true",
        }
    ],
    "locations": [
        {
            "id": 1,
            "code": "LOC-TEST-1",
            "name": "Kho kiểm thử",
            "address": "Quận 1",
            "province": "TP. Hồ Chí Minh",
            "lat": 10.8,
            "lng": 106.6,
            "location_type": "warehouse",
        }
    ],
    "vehicle_types": [
        {
            "id": 1,
            "name": "Xe thử nghiệm",
            "payload_kg": 1000,
            "fuel_l_per_100km_loaded": 10.5,
            "fuel_l_per_100km_empty": 8.0,
        }
    ],
    "vehicles": [
        {
            "id": 1,
            "plate_number": "51C-123.45",
            "vehicle_type_id": 1,
            "year": 2024,
            "status": "active",
            "home_location_id": 1,
        }
    ],
    "drivers": [
        {
            "id": 1,
            "code": "TX-TEST-1",
            "full_name": "Tài xế kiểm thử",
            "phone": "0900000002",
            "license_class": "C",
            "status": "active",
            "hired_date": "2020-01-01",
        }
    ],
    "routes": [
        {
            "id": 1,
            "origin_location_id": 1,
            "destination_location_id": 1,
            "distance_km": 25,
            "toll_cost_vnd": 10000,
            "base_rate_per_ton_vnd": 200000,
        }
    ],
    "orders": [
        {
            "id": 1,
            "order_code": "DH-TEST-1",
            "customer_id": 1,
            "pickup_location_id": 1,
            "delivery_location_id": 1,
            "cargo_description": "Hàng kiểm thử",
            "weight_kg": 10,
            "volume_m3": 0.5,
            "requested_pickup_at": "2026-01-01T08:00:00",
            "requested_delivery_at": "2026-01-02T08:00:00",
            "actual_delivery_at": "",
            "revenue_vnd": 100000,
            "status": "confirmed",
            "trip_id": 1,
            "created_at": "2025-12-30T08:00:00",
        }
    ],
    "cost_types": [{"id": 1, "code": "toll", "name_vi": "Phí cầu đường"}],
    "trips": [
        {
            "id": 1,
            "trip_code": "CH-TEST-1",
            "vehicle_id": 1,
            "driver_id": 1,
            "route_id": 1,
            "planned_start_at": "2026-01-01T08:00:00",
            "planned_end_at": "2026-01-01T10:00:00",
            "actual_start_at": "",
            "actual_end_at": "",
            "distance_km_actual": 25,
            "is_empty_return": "false",
            "status": "planned",
            "closed_at": "",
        }
    ],
    "trip_costs": [
        {
            "id": 1,
            "trip_id": 1,
            "cost_type": "toll",
            "amount_vnd": -1500,
            "incurred_at": "2026-01-01T08:00:00",
            "entered_at": "2026-01-01T09:00:00",
            "note": "Hoàn phí",
        }
    ],
    "order_trip_allocations": [
        {"id": 1, "order_id": 1, "trip_id": 1, "weight_kg": 10, "revenue_vnd_allocated": 100000}
    ],
}


class ImportTmsCsvTests(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.csv_dir = Path(self.temp_dir.name)
        self.write_sample()

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_sample(self, overrides=None):
        rows_by_file = {name: [dict(row) for row in rows] for name, rows in SAMPLE_ROWS.items()}
        for name, rows in (overrides or {}).items():
            rows_by_file[name] = rows
        for name, rows in rows_by_file.items():
            headers = HEADERS[name].split(",")
            with (self.csv_dir / f"{name}.csv").open(
                "w", encoding="utf-8-sig", newline=""
            ) as csv_file:
                writer = csv.DictWriter(csv_file, fieldnames=headers)
                writer.writeheader()
                writer.writerows(rows)

    def run_import(self):
        output = StringIO()
        call_command("import_tms_csv", dir=str(self.csv_dir), stdout=output)
        return output.getvalue()

    def counts(self):
        return [
            Customer.objects.count(),
            Location.objects.count(),
            VehicleType.objects.count(),
            Vehicle.objects.count(),
            Driver.objects.count(),
            Route.objects.count(),
            Order.objects.count(),
            Trip.objects.count(),
            TripCost.objects.count(),
            CostType.objects.count(),
            OrderTripAllocation.objects.count(),
        ]

    def test_small_csv_sample_imports_successfully(self):
        output = self.run_import()

        self.assertIn("[PASS] số bản ghi DB khớp số dòng hợp lệ của 11 CSV", output)
        self.assertEqual(Order.objects.get().trip_id, 1)

    def test_running_import_twice_does_not_duplicate_records(self):
        self.run_import()
        first_counts = self.counts()

        second_output = self.run_import()

        self.assertEqual(self.counts(), first_counts)
        self.assertIn("trip_costs.csv: đọc 1, tạo 0, cập nhật 1, bỏ qua 0", second_output)

    def test_nonpositive_weight_skips_only_bad_order_row(self):
        good = dict(SAMPLE_ROWS["orders"][0])
        zero_weight = dict(good, id=2, order_code="DH-TEST-2", weight_kg=0)
        negative_weight = dict(good, id=3, order_code="DH-TEST-3", weight_kg=-1)
        self.write_sample({"orders": [good, zero_weight, negative_weight]})

        output = self.run_import()

        self.assertEqual(Order.objects.count(), 1)
        self.assertIn("dòng 3: weight_kg phải lớn hơn 0", output)
        self.assertIn("dòng 4: weight_kg phải lớn hơn 0", output)
        self.assertIn("orders.csv: đọc 3, tạo 1, cập nhật 0, bỏ qua 2", output)

    def test_missing_foreign_key_skips_only_bad_order_row(self):
        good = dict(SAMPLE_ROWS["orders"][0])
        bad = dict(good, id=2, order_code="DH-TEST-2", customer_id=999)
        self.write_sample({"orders": [good, bad]})

        output = self.run_import()

        self.assertEqual(Order.objects.count(), 1)
        self.assertIn("customer_id='999'", output)

    def test_invalid_datetime_skips_row_without_aborting_file(self):
        good = dict(SAMPLE_ROWS["orders"][0])
        bad = dict(good, id=2, order_code="DH-TEST-2", requested_pickup_at="không-phải-ngày")
        self.write_sample({"orders": [good, bad]})

        output = self.run_import()

        self.assertEqual(Order.objects.count(), 1)
        self.assertIn("requested_pickup_at không phải ngày giờ ISO hợp lệ", output)

    def test_negative_cost_is_imported(self):
        self.run_import()

        self.assertEqual(TripCost.objects.get().amount_vnd, -1500)
