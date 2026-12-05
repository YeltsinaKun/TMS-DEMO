#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Script sinh dữ liệu giả lập cho phần mềm Quản lý Vận tải (TMS) nội địa Việt Nam.
Chỉ sử dụng thư viện chuẩn Python + faker + openpyxl (không phụ thuộc Django).

Cách chạy:
    python gen_tms_data.py --size small|medium|large --seed 42 --out ./data
"""

import argparse
import csv
import hashlib
import io
import json
import os
import random
import re
import shutil
import tempfile
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from faker import Faker
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

# ==============================================================================
# CẤU HÌNH QUY MÔ & THỜI GIAN
# ==============================================================================
SIZE_CONFIG = {
    "small": {"target_orders": 150, "months": 1},
    "medium": {"target_orders": 3000, "months": 6},
    "large": {"target_orders": 15000, "months": 12},
}

# Ngày mốc cố định để đảm bảo tính tái lập tuyệt đối khi chạy cùng seed ở mọi thời điểm
REFERENCE_END_DATE = datetime(2026, 11, 30, 23, 59, 0)

# ==============================================================================
# HẰNG SỐ TỶ LỆ TÌNH HUỐNG BIÊN (BẮT BUỘC)
# ==============================================================================
# Tỷ lệ chuyến bị LỖ (tổng chi phí > tổng doanh thu) trên các chuyến có hàng hoàn tất/đóng
LOSS_TRIP_RATE = 0.12
# Tỷ lệ chuyến lãi rất mỏng (0 <= lãi < 3% doanh thu) trên các chuyến có hàng hoàn tất/đóng
THIN_MARGIN_TRIP_RATE = 0.08
# Tỷ lệ chuyến có nhiều đơn hàng / nhiều điểm giao (>= 2 đơn) trên các chuyến có hàng
MULTI_ORDER_TRIP_RATE = 0.20
# Tỷ lệ chuyến về rỗng (is_empty_return=True, có chi phí nhưng doanh thu = 0)
EMPTY_RETURN_TRIP_RATE = 0.10
# Tỷ lệ chuyến thiếu chi phí (chưa nhập đủ các loại chi phí cơ bản như fuel/toll/driver_allowance)
MISSING_COST_TRIP_RATE = 0.05
# Tỷ lệ chi phí được nhập muộn sau khi chuyến đã đóng (entered_at > closed_at) trên các chuyến closed
LATE_COST_ENTRY_RATE = 0.03
# Tỷ lệ đơn hàng lẻ chưa ghép chuyến (status=draft/confirmed, trip_id=None)
UNASSIGNED_ORDER_RATE = 0.08
# Tỷ lệ đơn hàng bị hủy (status=cancelled, trip_id=None)
CANCELLED_ORDER_RATE = 0.04
# Tỷ lệ đơn hàng giao trễ so với thời gian yêu cầu (actual_delivery_at > requested_delivery_at) trên đơn delivered
LATE_DELIVERY_ORDER_RATE = 0.10
# Tỷ lệ đơn hàng lớn phải tách thành nhiều chuyến (lưu trong order_trip_allocations.csv)
SPLIT_ORDER_RATE = 0.02
# Tỷ lệ dòng lỗi cố ý trong các file Excel "bẩn"
MESSY_ERROR_ROW_RATE = 0.02
# Tỷ lệ dòng trùng lặp cố ý trong các file Excel "bẩn"
MESSY_DUPLICATE_ROW_RATE = 0.015

# Dung sai cho phép khi kiểm tra tỷ lệ tình huống biên (±3%)
RATE_TOLERANCE = 0.03

# ==============================================================================
# DỮ LIỆU CỐ ĐỊNH (VIẾT TAY THEO THỰC TẾ VIỆT NAM)
# ==============================================================================
# Giá dầu diesel theo tháng (VND/lít), dao động thực tế 18.000 - 24.000 VND
DIESEL_PRICE_BY_MONTH: Dict[str, int] = {
    "2025-11": 19450,
    "2025-12": 19800,
    "2026-01": 20350,
    "2026-02": 21100,
    "2026-03": 21850,
    "2026-04": 22400,
    "2026-05": 23150,
    "2026-06": 22700,
    "2026-07": 21900,
    "2026-08": 21200,
    "2026-09": 20600,
    "2026-10": 19950,
    "2026-11": 20500,
    "2026-12": 20800,
}

# Danh mục loại chi phí (id, code, name_vi)
COST_TYPES_DATA: List[Dict[str, Any]] = [
    {"id": 1, "code": "fuel", "name_vi": "Nhiên liệu (dầu diesel)"},
    {"id": 2, "code": "toll", "name_vi": "Phí cầu đường / BOT"},
    {"id": 3, "code": "driver_allowance", "name_vi": "Phụ cấp / công tác phí tài xế"},
    {"id": 4, "code": "loading", "name_vi": "Chi phí bốc xếp / nâng hạ"},
    {"id": 5, "code": "parking", "name_vi": "Phí bến bãi / lưu ca"},
    {"id": 6, "code": "repair", "name_vi": "Sửa chữa / vá vỏ dọc đường"},
    {"id": 7, "code": "fine", "name_vi": "Phạt vi phạm / quá tải"},
    {"id": 8, "code": "other", "name_vi": "Chi phí khác"},
]

# 6 loại xe tải chuẩn
VEHICLE_TYPES_DATA: List[Dict[str, Any]] = [
    {"id": 1, "name": "Xe tải 1,5 tấn", "payload_kg": 1500, "fuel_l_per_100km_loaded": 11.0, "fuel_l_per_100km_empty": 8.5},
    {"id": 2, "name": "Xe tải 3,5 tấn", "payload_kg": 3500, "fuel_l_per_100km_loaded": 14.5, "fuel_l_per_100km_empty": 11.0},
    {"id": 3, "name": "Xe tải 8 tấn", "payload_kg": 8000, "fuel_l_per_100km_loaded": 20.0, "fuel_l_per_100km_empty": 15.0},
    {"id": 4, "name": "Xe tải 15 tấn", "payload_kg": 15000, "fuel_l_per_100km_loaded": 26.5, "fuel_l_per_100km_empty": 19.5},
    {"id": 5, "name": "Xe container 40ft", "payload_kg": 28000, "fuel_l_per_100km_loaded": 34.0, "fuel_l_per_100km_empty": 24.0},
    {"id": 6, "name": "Xe đầu kéo moóc sàn", "payload_kg": 32000, "fuel_l_per_100km_loaded": 36.0, "fuel_l_per_100km_empty": 25.5},
]

# 60 địa điểm thật tại các tỉnh/thành trọng điểm (KCN, cảng, kho, điểm giao nhận)
LOCATIONS_RAW: List[Tuple[str, str, str, str, float, float, str]] = [
    # TP. Hồ Chí Minh (1-10)
    ("LOC-HCM-01", "Kho Tổng Tân Tạo", "Lô 12 Đường số 7, KCN Tân Tạo, Bình Tân", "TP. Hồ Chí Minh", 10.7435, 106.5922, "warehouse"),
    ("LOC-HCM-02", "Cảng Cát Lái", "Đường Nguyễn Thị Định, Cát Lái, TP. Thủ Đức", "TP. Hồ Chí Minh", 10.7612, 106.7918, "port"),
    ("LOC-HCM-03", "Cảng Hiệp Phước", "KCN Hiệp Phước, Nhà Bè", "TP. Hồ Chí Minh", 10.6358, 106.7465, "port"),
    ("LOC-HCM-04", "Kho KCN Tân Bình", "Đường CN1, KCN Tân Bình, Tân Phú", "TP. Hồ Chí Minh", 10.8165, 106.6152, "warehouse"),
    ("LOC-HCM-05", "Bãi xe An Sương", "Quốc lộ 1A, Bà Điểm, Hóc Môn", "TP. Hồ Chí Minh", 10.8442, 106.6128, "depot"),
    ("LOC-HCM-06", "Kho KCX Linh Trung 1", "Quốc lộ 1A, Linh Trung, TP. Thủ Đức", "TP. Hồ Chí Minh", 10.8695, 106.7745, "warehouse"),
    ("LOC-HCM-07", "Nhà máy KCN Vĩnh Lộc", "Đường số 2, KCN Vĩnh Lộc, Bình Chánh", "TP. Hồ Chí Minh", 10.8214, 106.5841, "customer_site"),
    ("LOC-HCM-08", "Kho KCN Tây Bắc Củ Chi", "Quốc lộ 22, Tân An Hội, Củ Chi", "TP. Hồ Chí Minh", 10.9712, 106.4895, "customer_site"),
    ("LOC-HCM-09", "Cảng ICD Phước Long", "Xa lộ Hà Nội, Trường Thọ, TP. Thủ Đức", "TP. Hồ Chí Minh", 10.8275, 106.7591, "port"),
    ("LOC-HCM-10", "Bãi xe Miền Đông Mới", "Đường Hoàng Hữu Nam, Long Bình, TP. Thủ Đức", "TP. Hồ Chí Minh", 10.8805, 106.8142, "depot"),
    # Bình Dương (11-16)
    ("LOC-BD-01", "Kho VSIP 1 Thuận An", "Đại lộ Hữu Nghị, KCN VSIP 1, Thuận An", "Bình Dương", 10.9355, 106.7128, "warehouse"),
    ("LOC-BD-02", "Bãi xe Sóng Thần", "KCN Sóng Thần 1, Dĩ An", "Bình Dương", 10.8924, 106.7485, "depot"),
    ("LOC-BD-03", "Nhà máy KCN Mỹ Phước 3", "Đại lộ Bình Dương, Bến Cát", "Bình Dương", 11.1165, 106.6052, "customer_site"),
    ("LOC-BD-04", "Kho KCN Nam Tân Uyên", "Đường ĐT746, Khánh Bình, Tân Uyên", "Bình Dương", 11.0312, 106.7685, "warehouse"),
    ("LOC-BD-05", "Cảng ICD Tân Cảng Sóng Thần", "Đường ĐT743, Bình Hòa, Thuận An", "Bình Dương", 10.9015, 106.7392, "port"),
    ("LOC-BD-06", "Nhà máy KCN Bàu Bàng", "Quốc lộ 13, Lai Uyên, Bàu Bàng", "Bình Dương", 11.2485, 106.6215, "customer_site"),
    # Đồng Nai - Biên Hòa (17-21)
    ("LOC-DN-01", "Kho KCN Amata Biên Hòa", "Đường Amata, Long Bình, Biên Hòa", "Đồng Nai", 10.9312, 106.8795, "warehouse"),
    ("LOC-DN-02", "Nhà máy KCN Biên Hòa 2", "Đường số 3A, An Bình, Biên Hòa", "Đồng Nai", 10.9185, 106.8512, "customer_site"),
    ("LOC-DN-03", "Bãi xe KCN Long Thành", "Quốc lộ 51, Tam An, Long Thành", "Đồng Nai", 10.7852, 106.9541, "depot"),
    ("LOC-DN-04", "Nhà máy KCN Nhơn Trạch 3", "Đường 25B, Hiệp Phước, Nhơn Trạch", "Đồng Nai", 10.7155, 106.9125, "customer_site"),
    ("LOC-DN-05", "Kho KCN Giang Điền", "Xã Giang Điền, Trảng Bom", "Đồng Nai", 10.9285, 106.9924, "warehouse"),
    # Bà Rịa - Vũng Tàu (22-24)
    ("LOC-VT-01", "Cảng Cái Mép - Thị Vải", "Phường Tân Phước, TX. Phú Mỹ", "Bà Rịa - Vũng Tàu", 10.5215, 107.0185, "port"),
    ("LOC-VT-02", "Kho KCN Phú Mỹ 1", "Quốc lộ 51, Phú Mỹ", "Bà Rịa - Vũng Tàu", 10.5842, 107.0492, "warehouse"),
    ("LOC-VT-03", "Nhà máy KCN Đông Xuyên", "Phường Rạch Dừa, TP. Vũng Tàu", "Bà Rịa - Vũng Tàu", 10.3915, 107.1124, "customer_site"),
    # Long An (25-27)
    ("LOC-LA-01", "Kho KCN Tân Đức", "Xã Đức Hòa Hạ, Đức Hòa", "Long An", 10.8012, 106.4725, "warehouse"),
    ("LOC-LA-02", "Nhà máy KCN Long Hậu", "Xã Long Hậu, Cần Giuộc", "Long An", 10.6425, 106.7185, "customer_site"),
    ("LOC-LA-03", "Cảng Quốc tế Long An", "Xã Tân Tập, Cần Giuộc", "Long An", 10.5625, 106.7512, "port"),
    # Cần Thơ (28-31)
    ("LOC-CT-01", "Kho KCN Trà Nóc 1", "Phường Trà Nóc, Bình Thủy", "Cần Thơ", 10.0985, 105.7025, "warehouse"),
    ("LOC-CT-02", "Cảng Cái Cui", "Phường Tân Phú, Cái Răng", "Cần Thơ", 9.9925, 105.8124, "port"),
    ("LOC-CT-03", "Bãi xe Hưng Phú", "Khu đô thị Hưng Phú, Cái Răng", "Cần Thơ", 10.0155, 105.7892, "depot"),
    ("LOC-CT-04", "Nhà máy KCN Thốt Nốt", "Phường Thới Thuận, Thốt Nốt", "Cần Thơ", 10.2712, 105.5345, "customer_site"),
    # Hà Nội (32-39)
    ("LOC-HN-01", "Kho Tổng Long Biên", "Đường Nguyễn Văn Linh, Sài Đồng, Long Biên", "Hà Nội", 21.0315, 105.9085, "warehouse"),
    ("LOC-HN-02", "Kho KCN Bắc Thăng Long", "Xã Kim Chung, Đông Anh", "Hà Nội", 21.1325, 105.7785, "warehouse"),
    ("LOC-HN-03", "Nhà máy KCN Quang Minh", "Thị trấn Quang Minh, Mê Linh", "Hà Nội", 21.1925, 105.7642, "customer_site"),
    ("LOC-HN-04", "Bãi xe Ngọc Hồi", "Km 14 Quốc lộ 1A, Ngọc Hồi, Thanh Trì", "Hà Nội", 20.9215, 105.8452, "depot"),
    ("LOC-HN-05", "Cảng ICD Mỹ Đình", "Đường Tôn Thất Thuyết, Nam Từ Liêm", "Hà Nội", 21.0285, 105.7812, "port"),
    ("LOC-HN-06", "Nhà máy KCN Nội Bài", "Xã Quang Tiến, Sóc Sơn", "Hà Nội", 21.2245, 105.7895, "customer_site"),
    ("LOC-HN-07", "Kho KCN Phú Nghĩa", "Quốc lộ 6, Phú Nghĩa, Chương Mỹ", "Hà Nội", 20.9145, 105.6892, "warehouse"),
    ("LOC-HN-08", "Bãi xe Yên Sở", "Phường Yên Sở, Hoàng Mai", "Hà Nội", 20.9685, 105.8645, "depot"),
    # Hải Phòng (40-43)
    ("LOC-HP-01", "Cảng Đình Vũ - Hải Phòng", "Phường Đông Hải 2, Hải An", "Hải Phòng", 20.8425, 106.7585, "port"),
    ("LOC-HP-02", "Cảng Lạch Huyện", "Đảo Cát Hải, Cát Hải", "Hải Phòng", 20.8115, 106.8925, "port"),
    ("LOC-HP-03", "Kho KCN VSIP Hải Phòng", "Xã An Lư, Thủy Nguyên", "Hải Phòng", 20.9125, 106.6892, "warehouse"),
    ("LOC-HP-04", "Nhà máy KCN Tràng Duệ", "Xã Lê Lợi, An Dương", "Hải Phòng", 20.8215, 106.5642, "customer_site"),
    # Bắc Ninh (44-46)
    ("LOC-BN-01", "Kho KCN Yên Phong", "Xã Long Châu, Yên Phong", "Bắc Ninh", 21.1955, 105.9785, "warehouse"),
    ("LOC-BN-02", "Nhà máy KCN Quế Võ", "Phường Vân Dương, TP. Bắc Ninh", "Bắc Ninh", 21.1485, 106.1052, "customer_site"),
    ("LOC-BN-03", "Kho KCN Tiên Sơn", "Xã Hoàn Sơn, Tiên Du", "Bắc Ninh", 21.1125, 105.9985, "warehouse"),
    # Vinh - Nghệ An (47-49)
    ("LOC-NA-01", "Kho KCN Bắc Vinh", "Xã Hưng Đông, TP. Vinh", "Nghệ An", 18.7185, 105.6642, "warehouse"),
    ("LOC-NA-02", "Cảng Cửa Lò", "Phường Nghi Tân, TX. Cửa Lò", "Nghệ An", 18.8215, 105.7142, "port"),
    ("LOC-NA-03", "Nhà máy KCN VSIP Nghệ An", "Xã Hưng Tây, Hưng Nguyên", "Nghệ An", 18.6915, 105.6125, "customer_site"),
    # Huế - Thừa Thiên Huế (50-52)
    ("LOC-HUE-01", "Kho KCN Phú Bài", "Phường Phú Bài, TX. Hương Thủy", "Thừa Thiên Huế", 16.3985, 107.6925, "warehouse"),
    ("LOC-HUE-02", "Cảng Chân Mây", "Xã Lộc Vĩnh, Phú Lộc", "Thừa Thiên Huế", 16.3315, 107.9985, "port"),
    ("LOC-HUE-03", "Nhà máy KCN Phong Điền", "Thị trấn Phong Điền, Phong Điền", "Thừa Thiên Huế", 16.5825, 107.3585, "customer_site"),
    # Đà Nẵng (53-56)
    ("LOC-DAD-01", "Kho KCN Hòa Khánh", "Phường Hòa Khánh Bắc, Liên Chiểu", "Đà Nẵng", 16.0825, 108.1385, "warehouse"),
    ("LOC-DAD-02", "Cảng Tiên Sa", "Phường Thọ Quang, Sơn Trà", "Đà Nẵng", 16.1215, 108.2185, "port"),
    ("LOC-DAD-03", "Bãi xe Hòa Cầm", "Phường Hòa Thọ Tây, Cẩm Lệ", "Đà Nẵng", 16.0085, 108.1792, "depot"),
    ("LOC-DAD-04", "Nhà máy KCN Đà Nẵng", "Phường An Hải Bắc, Sơn Trà", "Đà Nẵng", 16.0715, 108.2345, "customer_site"),
    # Quy Nhơn - Bình Định (57-58)
    ("LOC-BDH-01", "Cảng Quy Nhơn", "Phường Hải Cảng, TP. Quy Nhơn", "Bình Định", 13.7755, 109.2485, "port"),
    ("LOC-BDH-02", "Kho KCN Phú Tài", "Phường Trần Quang Diệu, TP. Quy Nhơn", "Bình Định", 13.7685, 109.1525, "warehouse"),
    # Nha Trang - Khánh Hòa (59-60)
    ("LOC-KH-01", "Kho KCN Suối Dầu", "Xã Suối Tân, Cam Lâm", "Khánh Hòa", 12.1525, 109.1185, "warehouse"),
    ("LOC-KH-02", "Cảng Nha Trang", "Phường Vĩnh Nguyên, TP. Nha Trang", "Khánh Hòa", 12.2045, 109.2145, "port"),
]

# 15 cặp tuyến chuẩn (phủ cả hai chiều => 30 tuyến có hướng)
# (origin_code, dest_code, distance_km, toll_cost_vnd, base_rate_per_ton_vnd)
ROUTE_PAIRS_RAW: List[Tuple[str, str, int, int, int]] = [
    ("LOC-HCM-01", "LOC-HN-01", 1710, 1450000, 1850000),   # HCM - Hà Nội
    ("LOC-HCM-02", "LOC-DAD-01", 960, 820000, 1150000),    # HCM - Đà Nẵng
    ("LOC-HCM-01", "LOC-CT-01", 170, 140000, 320000),      # HCM - Cần Thơ
    ("LOC-HCM-02", "LOC-DN-01", 35, 35000, 140000),        # HCM - Biên Hòa
    ("LOC-HCM-01", "LOC-BD-01", 30, 30000, 130000),        # HCM - Bình Dương
    ("LOC-HN-01", "LOC-HP-01", 120, 210000, 260000),       # Hà Nội - Hải Phòng
    ("LOC-HN-04", "LOC-NA-01", 300, 280000, 480000),       # Hà Nội - Vinh
    ("LOC-DAD-01", "LOC-HUE-01", 105, 110000, 240000),     # Đà Nẵng - Huế
    ("LOC-HCM-02", "LOC-KH-01", 430, 380000, 620000),      # HCM - Nha Trang
    ("LOC-DAD-01", "LOC-BDH-02", 310, 260000, 490000),     # Đà Nẵng - Quy Nhơn
    ("LOC-HCM-02", "LOC-VT-01", 95, 90000, 220000),        # HCM - Cái Mép (Vũng Tàu)
    ("LOC-HCM-01", "LOC-LA-01", 45, 40000, 150000),        # HCM - Long An
    ("LOC-HN-01", "LOC-BN-01", 40, 35000, 145000),         # Hà Nội - Bắc Ninh
    ("LOC-DAD-01", "LOC-NA-01", 470, 410000, 660000),      # Đà Nẵng - Vinh
    ("LOC-CT-01", "LOC-BD-01", 200, 170000, 360000),       # Cần Thơ - Bình Dương
]

# Danh sách mô tả hàng hóa thực tế nội địa Việt Nam
CARGO_DESCRIPTIONS = [
    "Hạt nhựa nguyên sinh PP/PE đóng bao 25kg",
    "Thép cuộn cán nguội đóng kiện",
    "Linh kiện điện tử đóng pallet",
    "Bia lon và nước giải khát đóng thùng carton",
    "Gạo xuất khẩu đóng bao 50kg",
    "Thức ăn chăn nuôi gia súc đóng bao",
    "Vật liệu xây dựng - gạch men ốp lát",
    "Hàng tiêu dùng nhanh (FMCG) hỗn hợp",
    "Bao bì giấy carton và màng co PE",
    "Thiết bị cơ khí và phụ tùng máy công nghiệp",
    "Phân bón NPK đóng bao 50kg",
    "Cà phê nhân xô đóng bao đay",
    "Hóa chất công nghiệp đóng phuy 200L",
    "Vải cuộn và phụ liệu ngành may mặc",
    "Đồ gia dụng và thiết bị điện lạnh",
]

# Một số khách hàng đặc biệt có tên gần giống nhau & tên tiếng Việt dài có dấu
SPECIAL_CUSTOMERS = [
    ("Cty ABC", "0312456789", "TP. Hồ Chí Minh"),
    ("Công ty TNHH ABC", "0312456790", "TP. Hồ Chí Minh"),
    ("Công ty CP Vận Tải & Thương Mại ABC Miền Nam", "0312456791", "Bình Dương"),
    ("Cty Minh Phát", "0105678123", "Hà Nội"),
    ("Công ty TNHH Sản xuất Thương mại Minh Phát", "0105678124", "Hà Nội"),
    (
        "Công ty Cổ phần Thương mại Dịch vụ Xuất nhập khẩu Nông sản Thực phẩm Đắk Lắk – Chi nhánh Thành phố Hồ Chí Minh",
        "6000123456-001",
        "TP. Hồ Chí Minh",
    ),
    (
        "Công ty TNHH Một thành viên Chế biến Thủy hải sản và Kho vận Đồng bằng Sông Cửu Long",
        "1801234567",
        "Cần Thơ",
    ),
]


# ==============================================================================
# HÀM TIỆN ÍCH
# ==============================================================================
def round_to_thousand(val: float) -> int:
    """Làm tròn số tiền đến hàng nghìn đồng (trả về int)."""
    return int(round(val / 1000.0) * 1000)


def iso_dt(dt: Optional[datetime]) -> str:
    """Chuyển datetime sang chuỗi ISO 8601 hoặc rỗng nếu None."""
    return dt.strftime("%Y-%m-%dT%H:%M:%S") if dt is not None else ""


def iso_d(dt: Optional[datetime]) -> str:
    """Chuyển date/datetime sang YYYY-MM-DD."""
    return dt.strftime("%Y-%m-%d") if dt is not None else ""


def strip_accents(text: str) -> str:
    """Bỏ dấu tiếng Việt để tạo dữ liệu bẩn."""
    s = unicodedata.normalize("NFD", text)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def get_diesel_price(dt: datetime) -> int:
    """Lấy giá dầu diesel theo tháng của ngày bắt đầu chuyến."""
    ym = dt.strftime("%Y-%m")
    if ym in DIESEL_PRICE_BY_MONTH:
        return DIESEL_PRICE_BY_MONTH[ym]
    keys = sorted(DIESEL_PRICE_BY_MONTH.keys())
    if ym < keys[0]:
        return DIESEL_PRICE_BY_MONTH[keys[0]]
    return DIESEL_PRICE_BY_MONTH[keys[-1]]


def write_csv_bom(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]]) -> None:
    """Ghi file CSV UTF-8 có BOM để Excel mở chuẩn tiếng Việt."""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            clean_row = {}
            for k in fieldnames:
                v = row.get(k)
                if v is None:
                    clean_row[k] = ""
                elif isinstance(v, bool):
                    clean_row[k] = "true" if v else "false"
                else:
                    clean_row[k] = v
            writer.writerow(clean_row)


# ==============================================================================
# SINH MASTER DATA
# ==============================================================================
def build_master_data(fake: Faker, rng: random.Random) -> Dict[str, Any]:
    """Sinh dữ liệu danh mục: locations, vehicle_types, routes, cost_types, customers, vehicles, drivers."""
    locations: List[Dict[str, Any]] = []
    loc_code_to_id: Dict[str, int] = {}
    loc_by_province: Dict[str, List[int]] = defaultdict(list)

    for idx, (code, name, addr, prov, lat, lng, ltype) in enumerate(LOCATIONS_RAW, start=1):
        locations.append({
            "id": idx,
            "code": code,
            "name": name,
            "address": addr,
            "province": prov,
            "lat": lat,
            "lng": lng,
            "location_type": ltype,
        })
        loc_code_to_id[code] = idx
        loc_by_province[prov].append(idx)

    vehicle_types = [dict(vt) for vt in VEHICLE_TYPES_DATA]
    cost_types = [dict(ct) for ct in COST_TYPES_DATA]

    # Tuyến chuẩn 2 chiều
    routes: List[Dict[str, Any]] = []
    rid = 1
    for o_code, d_code, dist, toll, rate in ROUTE_PAIRS_RAW:
        o_id = loc_code_to_id[o_code]
        d_id = loc_code_to_id[d_code]
        routes.append({
            "id": rid,
            "origin_location_id": o_id,
            "destination_location_id": d_id,
            "distance_km": dist,
            "toll_cost_vnd": toll,
            "base_rate_per_ton_vnd": rate,
        })
        rid += 1
        routes.append({
            "id": rid,
            "origin_location_id": d_id,
            "destination_location_id": o_id,
            "distance_km": dist,
            "toll_cost_vnd": toll,
            "base_rate_per_ton_vnd": int(round(rate * rng.uniform(0.92, 1.05) / 1000) * 1000),
        })
        rid += 1

    # Customers (~42 khách hàng)
    provinces = sorted(loc_by_province.keys())
    customers: List[Dict[str, Any]] = []
    cid = 1
    for name, tax_code, prov in SPECIAL_CUSTOMERS:
        customers.append({
            "id": cid,
            "code": f"KH-{cid:04d}",
            "name": name,
            "tax_code": tax_code,
            "phone": f"0{rng.choice(['28', '24', '236', '292'])}{rng.randint(30000000, 39999999)}",
            "email": f"ketoan{cid}@khachhang{cid}.vn",
            "address": fake.street_address() + f", {prov}",
            "province": prov,
            "payment_terms_days": rng.choice([15, 30, 45]),
            "is_active": True,
        })
        cid += 1

    company_prefixes = ["Công ty TNHH", "Công ty CP", "Cty TNHH SX-TM", "Doanh nghiệp Tư nhân"]
    company_sectors = [
        "Thực phẩm", "Vật liệu Xây dựng", "Bao bì", "Thép", "Nông sản",
        "Hóa chất", "Logistics", "Dệt may", "Nhựa", "Cơ khí", "Điện máy", "Thương mại",
    ]
    while len(customers) < 42:
        prov = rng.choice(provinces)
        cname = f"{rng.choice(company_prefixes)} {rng.choice(company_sectors)} {fake.last_name()} {fake.first_name()}"
        customers.append({
            "id": cid,
            "code": f"KH-{cid:04d}",
            "name": cname,
            "tax_code": "".join(str(rng.randint(0, 9)) for _ in range(10)),
            "phone": f"0{rng.choice(['90', '91', '98', '93', '97'])}{rng.randint(1000000, 9999999)}",
            "email": f"logistics{cid}@{strip_accents(fake.last_name()).lower()}{cid}.com.vn",
            "address": fake.street_address() + f", {prov}",
            "province": prov,
            "payment_terms_days": rng.choice([0, 7, 15, 30, 45, 60]),
            "is_active": cid <= 40,
        })
        cid += 1

    # Vehicles (105 xe > 100 xe tải)
    plate_prefixes = ["51C", "51D", "50H", "29H", "29C", "43C", "60C", "61C", "15C", "65C", "72C", "62C"]
    depot_ids = [loc["id"] for loc in locations if loc["location_type"] in ("depot", "warehouse")]
    vehicles: List[Dict[str, Any]] = []
    used_plates = set()
    # Phân bổ hợp lý: ~90 active, ~8 maintenance, ~7 retired
    for vid in range(1, 106):
        while True:
            plate = f"{rng.choice(plate_prefixes)}-{rng.randint(100, 999)}.{rng.randint(10, 99)}"
            if plate not in used_plates:
                used_plates.add(plate)
                break
        if vid <= 90:
            v_status = "active"
        elif vid <= 98:
            v_status = "maintenance"
        else:
            v_status = "retired"

        # Phân bố loại xe thực tế cho đội xe >100 chiếc
        vt_id = rng.choices([1, 2, 3, 4, 5, 6], weights=[15, 20, 25, 20, 12, 8], k=1)[0]
        vehicles.append({
            "id": vid,
            "plate_number": plate,
            "vehicle_type_id": vt_id,
            "year": rng.randint(2016, 2025),
            "status": v_status,
            "home_location_id": rng.choice(depot_ids),
        })

    # Drivers (125 tài xế)
    drivers: List[Dict[str, Any]] = []
    for did in range(1, 126):
        if did <= 105:
            d_status = "active"
        elif did <= 115:
            d_status = "on_leave"
        else:
            d_status = "resigned"

        l_class = rng.choices(["B2", "C", "FC"], weights=[15, 55, 30], k=1)[0]
        hired_days_ago = rng.randint(180, 3650)
        hired_dt = REFERENCE_END_DATE - timedelta(days=hired_days_ago)
        drivers.append({
            "id": did,
            "code": f"TX-{did:04d}",
            "full_name": fake.name(),
            "phone": f"0{rng.choice(['90', '91', '98', '97', '93', '86'])}{rng.randint(1000000, 9999999)}",
            "license_class": l_class,
            "status": d_status,
            "hired_date": iso_d(hired_dt),
        })

    return {
        "locations": locations,
        "vehicle_types": vehicle_types,
        "cost_types": cost_types,
        "routes": routes,
        "customers": customers,
        "vehicles": vehicles,
        "drivers": drivers,
        "loc_by_province": dict(loc_by_province),
    }


# ==============================================================================
# HÀM KIỂM TRA LỊCH RẢNH XE & TÀI XẾ
# ==============================================================================
def is_slot_free(intervals: List[Tuple[datetime, datetime]], start: datetime, end: datetime) -> bool:
    """Kiểm tra khoảng [start, end] có trùng với lịch đã đặt (có buffer 2 giờ) không."""
    buf = timedelta(hours=2)
    for s, e in intervals:
        if start < (e + buf) and end > (s - buf):
            return False
    return True


def estimate_trip_hours(distance_km: int) -> float:
    """Ước lượng thời gian chạy xe (bao gồm bốc dỡ và nghỉ tài xế)."""
    if distance_km <= 80:
        return max(3.5, distance_km / 35.0 + 2.0)
    if distance_km <= 350:
        return distance_km / 48.0 + 3.0
    # Đường dài cần nghỉ dọc đường
    driving_hours = distance_km / 52.0
    rest_hours = (driving_hours // 10) * 8.0
    return driving_hours + rest_hours + 4.0


# ==============================================================================
# SINH DỮ LIỆU GIAO DỊCH (TRIPS, ORDERS, ALLOCATIONS, TRIP_COSTS)
# ==============================================================================
def generate_transactions(
    master: Dict[str, Any],
    size: str,
    rng: random.Random,
) -> Dict[str, Any]:
    """Sinh trips, orders, order_trip_allocations và trip_costs theo đúng thứ tự nhất quán."""
    cfg = SIZE_CONFIG[size]
    target_orders = cfg["target_orders"]
    months = cfg["months"]

    end_dt = REFERENCE_END_DATE
    start_dt = (end_dt - timedelta(days=months * 30)).replace(hour=6, minute=0, second=0)
    total_days = (end_dt - start_dt).days

    locations_by_id = {l["id"]: l for l in master["locations"]}
    loc_by_province = master["loc_by_province"]
    vtypes_by_id = {vt["id"]: vt for vt in master["vehicle_types"]}
    routes = master["routes"]
    routes_by_id = {r["id"]: r for r in routes}
    active_customers = [c for c in master["customers"] if c["is_active"]]

    # Chỉ chọn xe active và tài xế active để không vi phạm ràng buộc
    active_vehicles = [v for v in master["vehicles"] if v["status"] == "active"]
    active_drivers = [d for d in master["drivers"] if d["status"] == "active"]

    # Phân nhóm tài xế theo bằng lái (FC lái được container/đầu kéo)
    fc_drivers = [d for d in active_drivers if d["license_class"] == "FC"]
    c_drivers = [d for d in active_drivers if d["license_class"] in ("C", "FC")]
    b2_drivers = active_drivers

    # Ước lượng số chuyến cần sinh:
    # Tổng đơn = target_orders.
    # ~8% đơn chưa ghép + ~4% đơn hủy = ~12% đơn không gắn chuyến => ~88% đơn có chuyến.
    # ~2% đơn tách nhiều chuyến (mỗi đơn tách thành 2 chuyến).
    # ~20% chuyến có >=2 đơn (trung bình 2.3 đơn), ~10% chuyến về rỗng (0 đơn).
    n_unassigned = round(target_orders * UNASSIGNED_ORDER_RATE)
    n_cancelled = round(target_orders * CANCELLED_ORDER_RATE)
    n_split_orders = max(2 if size == "small" else 5, round(target_orders * SPLIT_ORDER_RATE))
    n_assigned_orders = target_orders - n_unassigned - n_cancelled - n_split_orders

    # Số chuyến có hàng bình thường (1 đơn hoặc multi-order)
    # Giả sử 20% chuyến có hàng là multi-order (2 hoặc 3 đơn, avg 2.2)
    # avg_orders_per_loaded_trip = 0.8 * 1 + 0.2 * 2.2 = 1.24
    n_loaded_trips = max(10, round(n_assigned_orders / 1.24))
    # Chuyến dành cho đơn tách: mỗi đơn tách cần 2 chuyến riêng (hoặc ghép) -> tạo riêng n_split_orders * 2 chuyến cho sạch
    n_split_trips = n_split_orders * 2
    # Tổng chuyến có hàng = n_loaded_trips + n_split_trips
    # Chuyến về rỗng ~10% tổng số chuyến
    # Chuyến cancelled/planned/in_progress: nằm trong tổng chuyến
    n_base_trips = n_loaded_trips + n_split_trips
    n_empty_return = max(1, round(n_base_trips * EMPTY_RETURN_TRIP_RATE / (1.0 - EMPTY_RETURN_TRIP_RATE)))
    n_trips_total = n_base_trips + n_empty_return

    vehicle_schedule: Dict[int, List[Tuple[datetime, datetime]]] = defaultdict(list)
    driver_schedule: Dict[int, List[Tuple[datetime, datetime]]] = defaultdict(list)

    trips: List[Dict[str, Any]] = []
    # Tạo sẵn lịch các chuyến
    # Đảm bảo có một số chuyến vắt qua cuối tháng (cuối tháng trước -> đầu tháng sau)
    month_end_anchors: List[datetime] = []
    cur = start_dt.replace(day=1)
    while cur < end_dt:
        # Ngày cuối tháng hoặc gần cuối tháng
        next_m = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
        m_end = next_m - timedelta(days=1)
        if start_dt <= m_end <= end_dt - timedelta(days=2):
            month_end_anchors.append(m_end.replace(hour=18, minute=0, second=0))
        cur = next_m

    # Tuyến đường dài (> 400km) phù hợp cho chuyến vắt qua cuối tháng
    long_routes = [r for r in routes if r["distance_km"] >= 400]

    for tid in range(1, n_trips_total + 1):
        # Chọn ngày khởi hành; ép vài chuyến đầu tiên vắt qua cuối tháng
        force_cross_month = (tid <= min(len(month_end_anchors), max(2, n_trips_total // 20)))
        placed = False
        for attempt in range(40):
            if force_cross_month and attempt < 15:
                route = rng.choice(long_routes)
                anchor = month_end_anchors[(tid - 1) % len(month_end_anchors)]
                p_start = anchor - timedelta(hours=rng.randint(2, 12))
            else:
                route = rng.choice(routes)
                day_offset = rng.randint(0, max(1, total_days - 2))
                p_start = start_dt + timedelta(
                    days=day_offset,
                    hours=rng.randint(5, 19),
                    minutes=rng.choice([0, 15, 30, 45]),
                )

            est_h = estimate_trip_hours(route["distance_km"])
            p_end = p_start + timedelta(hours=est_h)

            # Chọn xe phù hợp (đường dài ưu tiên xe lớn)
            if route["distance_km"] >= 800:
                cand_vehicles = [v for v in active_vehicles if v["vehicle_type_id"] in (3, 4, 5, 6)]
            else:
                cand_vehicles = active_vehicles

            rng.shuffle(cand_vehicles)
            chosen_v = None
            chosen_d = None
            for v in cand_vehicles[:15]:
                if not is_slot_free(vehicle_schedule[v["id"]], p_start, p_end):
                    continue
                if v["vehicle_type_id"] in (5, 6):
                    cand_d = fc_drivers
                elif v["vehicle_type_id"] in (3, 4):
                    cand_d = c_drivers
                else:
                    cand_d = b2_drivers
                d = rng.choice(cand_d)
                if is_slot_free(driver_schedule[d["id"]], p_start, p_end):
                    chosen_v = v
                    chosen_d = d
                    break

            if chosen_v and chosen_d:
                placed = True
                break

        if not placed:
            # Fallback mở rộng thời gian sau cùng nếu lịch quá dày
            route = rng.choice(routes)
            chosen_v = rng.choice(active_vehicles)
            chosen_d = rng.choice(fc_drivers if chosen_v["vehicle_type_id"] in (5, 6) else c_drivers)
            last_v = max([e for _, e in vehicle_schedule[chosen_v["id"]]] + [start_dt])
            last_d = max([e for _, e in driver_schedule[chosen_d["id"]]] + [start_dt])
            p_start = max(last_v, last_d) + timedelta(hours=3)
            p_end = p_start + timedelta(hours=estimate_trip_hours(route["distance_km"]))

        # Xác định trạng thái chuyến dựa vào thời gian so với REFERENCE_END_DATE
        # Đảm bảo đủ mọi trạng thái: planned, in_progress, completed, closed, cancelled
        if tid == 1 or p_start >= end_dt:
            t_status = "planned"
            if p_start < end_dt:
                # Dời sang tương lai nhưng vẫn kiểm tra không trùng lịch xe & tài xế
                last_v = max([e for _, e in vehicle_schedule[chosen_v["id"]]] + [end_dt])
                last_d = max([e for _, e in driver_schedule[chosen_d["id"]]] + [end_dt])
                p_start = max(last_v, last_d) + timedelta(hours=rng.randint(4, 12))
                p_end = p_start + timedelta(hours=estimate_trip_hours(route["distance_km"]))
        elif tid == 2 or (p_start > end_dt - timedelta(days=2) and rng.random() < 0.35) or p_end > end_dt:
            t_status = "in_progress"
        elif tid == 3 and n_trips_total > 10:
            t_status = "cancelled"
        elif p_end > end_dt - timedelta(days=5):
            t_status = rng.choice(["completed", "closed"])
        else:
            t_status = rng.choices(["closed", "completed", "cancelled"], weights=[82, 16, 2], k=1)[0]

        actual_start: Optional[datetime] = None
        actual_end: Optional[datetime] = None
        closed_at: Optional[datetime] = None
        dist_actual = int(round(route["distance_km"] * rng.uniform(0.97, 1.06)))

        if t_status == "in_progress":
            actual_start = p_start + timedelta(minutes=rng.randint(0, 45))
            if actual_start > end_dt:
                actual_start = p_start
        elif t_status in ("completed", "closed"):
            actual_start = p_start + timedelta(minutes=rng.randint(0, 45))
            # Giữ actual_end <= p_end + 1.5h để không bao giờ chạm buffer 2h của chuyến kế tiếp
            max_end = min(end_dt - timedelta(minutes=10), p_end + timedelta(minutes=90))
            if max_end <= actual_start:
                actual_start = p_start
                actual_end = p_end
            else:
                dur_min = max(60, int((max_end - actual_start).total_seconds() // 60))
                actual_end = actual_start + timedelta(minutes=rng.randint(max(60, int(dur_min * 0.8)), dur_min))
            if t_status == "closed":
                closed_at = min(end_dt, actual_end + timedelta(hours=rng.randint(4, 48)))

        sched_s = actual_start if actual_start is not None else p_start
        sched_e = actual_end if actual_end is not None else p_end
        vehicle_schedule[chosen_v["id"]].append((min(p_start, sched_s), max(p_end, sched_e)))
        driver_schedule[chosen_d["id"]].append((min(p_start, sched_s), max(p_end, sched_e)))

        trips.append({
            "id": tid,
            "trip_code": f"CH-{p_start.strftime('%y%m')}-{tid:05d}",
            "vehicle_id": chosen_v["id"],
            "driver_id": chosen_d["id"],
            "route_id": route["id"],
            "planned_start_at": p_start,
            "planned_end_at": p_end,
            "actual_start_at": actual_start,
            "actual_end_at": actual_end,
            "distance_km_actual": dist_actual,
            "is_empty_return": False,
            "status": t_status,
            "closed_at": closed_at,
        })

    # Phân vai trò tình huống biên cho trips theo đúng tỷ lệ cố định
    # 1. Chọn đúng n_empty_return chuyến về rỗng (không phải cancelled)
    eligible_empty = [t["id"] for t in trips if t["status"] != "cancelled"]
    rng.shuffle(eligible_empty)
    empty_trip_ids = set(eligible_empty[:n_empty_return])
    for t in trips:
        if t["id"] in empty_trip_ids:
            t["is_empty_return"] = True

    # Các chuyến có hàng (không về rỗng, không cancelled)
    loaded_trips = [t for t in trips if not t["is_empty_return"] and t["status"] != "cancelled"]
    rng.shuffle(loaded_trips)

    # Tách riêng n_split_trips cho đơn tách nhiều chuyến (ưu tiên chuyến completed/closed)
    completed_loaded = [t for t in loaded_trips if t["status"] in ("completed", "closed")]
    split_trip_pool = completed_loaded[:n_split_trips]
    if len(split_trip_pool) < n_split_trips:
        extra = [t for t in loaded_trips if t not in split_trip_pool]
        split_trip_pool.extend(extra[: n_split_trips - len(split_trip_pool)])
    split_trip_ids = {t["id"] for t in split_trip_pool}

    regular_loaded_trips = [t for t in loaded_trips if t["id"] not in split_trip_ids]

    # Chọn chuyến nhiều đơn (~20% của các chuyến có hàng)
    n_multi = round(len(loaded_trips) * MULTI_ORDER_TRIP_RATE)
    multi_trip_ids = {t["id"] for t in regular_loaded_trips[:n_multi]}

    # Chọn chuyến thiếu chi phí (~5% tổng số chuyến)
    all_non_cancelled = [t for t in trips if t["status"] != "cancelled"]
    rng.shuffle(all_non_cancelled)
    n_missing_cost = max(1, round(len(trips) * MISSING_COST_TRIP_RATE))
    missing_cost_trip_ids = {t["id"] for t in all_non_cancelled[:n_missing_cost]}

    # Chọn chuyến LỖ (~12% tổng chuyến) và chuyến LÃI MỎNG (~8% tổng chuyến)
    # Lưu ý: chuyến về rỗng vốn dĩ đã lỗ (doanh thu = 0, chi phí > 0), nên ta tính tổng chuyến lỗ
    # gồm cả chuyến về rỗng hoặc điều chỉnh số chuyến có hàng lỗ sao cho tổng tỷ lệ ~12%!
    target_total_loss_trips = round(len(trips) * LOSS_TRIP_RATE)
    extra_loss_needed = max(0, target_total_loss_trips - len(empty_trip_ids))
    # Ưu tiên chọn từ các chuyến có hàng bình thường (không phải split)
    loss_candidates = [t for t in regular_loaded_trips if t["id"] not in missing_cost_trip_ids]
    rng.shuffle(loss_candidates)
    loss_trip_ids = {t["id"] for t in loss_candidates[:extra_loss_needed]}

    target_thin_trips = round(len(trips) * THIN_MARGIN_TRIP_RATE)
    thin_candidates = [t for t in loss_candidates[extra_loss_needed:] if t["id"] not in loss_trip_ids]
    thin_trip_ids = {t["id"] for t in thin_candidates[:target_thin_trips]}

    # --------------------------------------------------------------------------
    # SINH ORDERS GẮN VÀO TRIPS
    # --------------------------------------------------------------------------
    orders: List[Dict[str, Any]] = []
    order_trip_allocations: List[Dict[str, Any]] = []
    oid = 1
    alloc_id = 1
    trip_revenue_map: Dict[int, int] = defaultdict(int)

    # Map vehicle_id -> payload_kg
    vehicle_payload_map = {
        v["id"]: vtypes_by_id[v["vehicle_type_id"]]["payload_kg"]
        for v in master["vehicles"]
    }

    def map_order_status(trip_status: str) -> str:
        if trip_status == "planned":
            return "assigned"
        if trip_status == "in_progress":
            return "in_transit"
        if trip_status in ("completed", "closed"):
            return "delivered"
        return "confirmed"

    # 1) Sinh đơn cho regular_loaded_trips
    boundary_weight_assigned = False
    for t in regular_loaded_trips:
        route = routes_by_id[t["route_id"]]
        payload_kg = vehicle_payload_map[t["vehicle_id"]]
        n_ord = rng.choice([2, 2, 3]) if t["id"] in multi_trip_ids else 1

        # Chọn tổng trọng lượng chuyến <= payload_kg
        if not boundary_weight_assigned and n_ord == 1:
            # Giá trị biên: trọng lượng sát bằng payload xe
            total_w = payload_kg
            boundary_weight_assigned = True
        else:
            total_w = int(payload_kg * rng.uniform(0.55, 0.96))

        # Chia trọng lượng cho n_ord đơn
        weights: List[int] = []
        rem = total_w
        for idx in range(n_ord):
            if idx == n_ord - 1:
                weights.append(max(100, rem))
            else:
                w = max(100, int(rem * rng.uniform(0.3, 0.6)))
                weights.append(w)
                rem -= w
        # Đảm bảo tuyệt đối tổng weights <= payload_kg
        while sum(weights) > payload_kg:
            weights[-1] -= (sum(weights) - payload_kg)

        o_status = map_order_status(t["status"])
        orig_loc = locations_by_id[route["origin_location_id"]]
        dest_loc = locations_by_id[route["destination_location_id"]]

        for idx, w in enumerate(weights):
            cust = rng.choice(active_customers)
            # Nếu multi-order, đôi khi lấy điểm giao khác cùng tỉnh để thể hiện nhiều điểm giao
            p_loc_id = route["origin_location_id"]
            d_loc_id = route["destination_location_id"]
            if n_ord > 1 and idx > 0:
                same_prov_dests = loc_by_province.get(dest_loc["province"], [d_loc_id])
                d_loc_id = rng.choice(same_prov_dests)

            # Doanh thu = base_rate_per_ton * (w / 1000) * nhiễu (0.9 - 1.1)
            raw_rev = route["base_rate_per_ton_vnd"] * (w / 1000.0) * rng.uniform(0.90, 1.10)
            rev = max(200000, round_to_thousand(raw_rev))

            req_pickup = t["planned_start_at"] - timedelta(hours=rng.randint(1, 4))
            req_delivery = t["planned_end_at"] + timedelta(hours=rng.randint(1, 6))
            created_at = req_pickup - timedelta(days=rng.randint(1, 5))
            actual_deliv: Optional[datetime] = None
            if o_status == "delivered":
                # Mặc định giao đúng hẹn; sẽ đánh dấu trễ ~10% sau
                actual_deliv = t["actual_end_at"]
                if actual_deliv > req_delivery:
                    req_delivery = actual_deliv + timedelta(hours=rng.randint(1, 4))

            orders.append({
                "id": oid,
                "order_code": f"DH-{created_at.strftime('%y%m')}-{oid:06d}",
                "customer_id": cust["id"],
                "pickup_location_id": p_loc_id,
                "delivery_location_id": d_loc_id,
                "cargo_description": rng.choice(CARGO_DESCRIPTIONS),
                "weight_kg": w,
                "volume_m3": round(w / rng.uniform(280.0, 450.0), 2),
                "requested_pickup_at": req_pickup,
                "requested_delivery_at": req_delivery,
                "actual_delivery_at": actual_deliv,
                "revenue_vnd": rev,
                "status": o_status,
                "trip_id": t["id"],
                "created_at": created_at,
            })
            trip_revenue_map[t["id"]] += rev
            oid += 1

    # 2) Sinh đơn lớn tách thành nhiều chuyến (mỗi đơn tách cho 2 chuyến trong split_trip_pool)
    for i in range(0, len(split_trip_pool) - 1, 2):
        t1 = split_trip_pool[i]
        t2 = split_trip_pool[i + 1]
        p1 = vehicle_payload_map[t1["vehicle_id"]]
        p2 = vehicle_payload_map[t2["vehicle_id"]]
        w1 = int(p1 * rng.uniform(0.75, 0.95))
        w2 = int(p2 * rng.uniform(0.75, 0.95))
        total_w = w1 + w2

        r1 = routes_by_id[t1["route_id"]]
        r2 = routes_by_id[t2["route_id"]]
        rev1 = max(500000, round_to_thousand(r1["base_rate_per_ton_vnd"] * (w1 / 1000.0) * rng.uniform(0.92, 1.08)))
        rev2 = max(500000, round_to_thousand(r2["base_rate_per_ton_vnd"] * (w2 / 1000.0) * rng.uniform(0.92, 1.08)))
        total_rev = rev1 + rev2

        cust = rng.choice(active_customers)
        earliest_start = min(t1["planned_start_at"], t2["planned_start_at"])
        latest_end = max(t1["planned_end_at"], t2["planned_end_at"])
        created_at = earliest_start - timedelta(days=rng.randint(2, 6))
        req_pickup = earliest_start - timedelta(hours=2)
        req_delivery = latest_end + timedelta(hours=6)

        both_delivered = (t1["status"] in ("completed", "closed")) and (t2["status"] in ("completed", "closed"))
        o_status = "delivered" if both_delivered else "in_transit"
        actual_deliv = max(t1["actual_end_at"], t2["actual_end_at"]) if both_delivered else None
        if actual_deliv and actual_deliv > req_delivery:
            req_delivery = actual_deliv + timedelta(hours=2)

        orders.append({
            "id": oid,
            "order_code": f"DH-{created_at.strftime('%y%m')}-{oid:06d}",
            "customer_id": cust["id"],
            "pickup_location_id": r1["origin_location_id"],
            "delivery_location_id": r1["destination_location_id"],
            "cargo_description": rng.choice(CARGO_DESCRIPTIONS) + " (Lô lớn tách chuyến)",
            "weight_kg": total_w,
            "volume_m3": round(total_w / 320.0, 2),
            "requested_pickup_at": req_pickup,
            "requested_delivery_at": req_delivery,
            "actual_delivery_at": actual_deliv,
            "revenue_vnd": total_rev,
            "status": o_status,
            "trip_id": None,  # Đơn tách nhiều chuyến tham chiếu qua bảng order_trip_allocations
            "created_at": created_at,
        })

        order_trip_allocations.append({
            "id": alloc_id,
            "order_id": oid,
            "trip_id": t1["id"],
            "weight_kg": w1,
            "revenue_vnd_allocated": rev1,
        })
        alloc_id += 1
        order_trip_allocations.append({
            "id": alloc_id,
            "order_id": oid,
            "trip_id": t2["id"],
            "weight_kg": w2,
            "revenue_vnd_allocated": rev2,
        })
        alloc_id += 1
        trip_revenue_map[t1["id"]] += rev1
        trip_revenue_map[t2["id"]] += rev2
        oid += 1

    # 3) Sinh thêm đơn lẻ chưa ghép chuyến (~8%) và đơn hủy (~4%)
    for idx in range(n_unassigned + n_cancelled):
        is_cancel = idx >= n_unassigned
        route = rng.choice(routes)
        cust = rng.choice(active_customers)
        day_offset = rng.randint(0, max(1, total_days - 1))
        created_at = start_dt + timedelta(days=day_offset, hours=rng.randint(8, 17))
        if not is_cancel:
            # Đơn mới thường nằm gần cuối kỳ
            created_at = end_dt - timedelta(days=rng.randint(0, 5), hours=rng.randint(1, 10))
        req_pickup = created_at + timedelta(days=rng.randint(1, 3))
        req_delivery = req_pickup + timedelta(hours=estimate_trip_hours(route["distance_km"]) + 4)
        w = rng.randint(500, 12000)
        rev = max(250000, round_to_thousand(route["base_rate_per_ton_vnd"] * (w / 1000.0) * rng.uniform(0.92, 1.08)))
        o_status = "cancelled" if is_cancel else rng.choice(["draft", "confirmed"])

        orders.append({
            "id": oid,
            "order_code": f"DH-{created_at.strftime('%y%m')}-{oid:06d}",
            "customer_id": cust["id"],
            "pickup_location_id": route["origin_location_id"],
            "delivery_location_id": route["destination_location_id"],
            "cargo_description": rng.choice(CARGO_DESCRIPTIONS),
            "weight_kg": w,
            "volume_m3": round(w / 350.0, 2),
            "requested_pickup_at": req_pickup,
            "requested_delivery_at": req_delivery,
            "actual_delivery_at": None,
            "revenue_vnd": rev,
            "status": o_status,
            "trip_id": None,
            "created_at": created_at,
        })
        oid += 1

    # 4) Đánh dấu ~10% đơn delivered giao trễ
    delivered_orders = [o for o in orders if o["status"] == "delivered" and o["actual_delivery_at"] is not None]
    rng.shuffle(delivered_orders)
    n_late_deliv = round(len(delivered_orders) * LATE_DELIVERY_ORDER_RATE)
    for o in delivered_orders[:n_late_deliv]:
        # Kéo lùi requested_delivery_at hoặc đẩy actual_delivery_at trễ 2-12h
        o["requested_delivery_at"] = o["actual_delivery_at"] - timedelta(hours=rng.randint(2, 10))

    # --------------------------------------------------------------------------
    # SINH TRIP_COSTS SUY RA TỪ DỮ LIỆU CHUYẾN
    # --------------------------------------------------------------------------
    trip_costs: List[Dict[str, Any]] = []
    cost_id = 1
    vehicles_by_id = {v["id"]: v for v in master["vehicles"]}

    # Đảm bảo có ít nhất 1 chi phí = 0 và 1 chi phí âm (hoàn tiền/điều chỉnh)
    zero_cost_done = False
    negative_cost_done = False

    # Nhóm các chuyến closed để chèn ~3% chi phí nhập muộn
    closed_trips = [t for t in trips if t["status"] == "closed" and t["closed_at"] is not None]
    rng.shuffle(closed_trips)
    n_late_entry_trips = max(1 if closed_trips else 0, round(len(closed_trips) * LATE_COST_ENTRY_RATE))
    late_entry_trip_ids = {t["id"] for t in closed_trips[:n_late_entry_trips]}

    for t in trips:
        if t["status"] == "cancelled":
            continue

        route = routes_by_id[t["route_id"]]
        veh = vehicles_by_id[t["vehicle_id"]]
        vtype = vtypes_by_id[veh["vehicle_type_id"]]
        diesel_price = get_diesel_price(t["planned_start_at"])
        is_empty = t["is_empty_return"]

        # 1. Fuel
        l_per_100 = vtype["fuel_l_per_100km_empty"] if is_empty else vtype["fuel_l_per_100km_loaded"]
        fuel_cost = round_to_thousand((t["distance_km_actual"] / 100.0) * l_per_100 * diesel_price)

        # 2. Toll
        toll_cost = round_to_thousand(route["toll_cost_vnd"] * rng.uniform(0.95, 1.08))

        # 3. Driver allowance theo số ngày chuyến
        trip_days = max(1, int(((t["actual_end_at"] or t["planned_end_at"]) - t["planned_start_at"]).total_seconds() // 86400) + 1)
        allowance_cost = trip_days * rng.choice([250000, 300000, 350000])

        base_time = t["actual_start_at"] or t["planned_start_at"]
        end_time = t["actual_end_at"] or t["planned_end_at"]

        candidate_costs: List[Tuple[str, int, str]] = [
            ("fuel", fuel_cost, f"Đổ dầu theo định mức {l_per_100}L/100km"),
            ("toll", toll_cost, "Phí trạm thu phí BOT toàn tuyến"),
            ("driver_allowance", allowance_cost, f"Công tác phí tài xế {trip_days} ngày"),
        ]

        if not is_empty and rng.random() < 0.45:
            candidate_costs.append(("loading", round_to_thousand(rng.randint(150000, 600000)), "Phí bốc xếp tại kho/cảng"))
        if rng.random() < 0.30:
            if not zero_cost_done:
                candidate_costs.append(("parking", 0, "Miễn phí lưu bãi theo hợp đồng kho"))
                zero_cost_done = True
            else:
                candidate_costs.append(("parking", round_to_thousand(rng.randint(50000, 250000)), "Phí gửi xe / lưu ca"))
        if rng.random() < 0.08:
            candidate_costs.append(("repair", round_to_thousand(rng.randint(200000, 1500000)), "Vá vỏ / sửa chữa nhỏ dọc đường"))
        if rng.random() < 0.04:
            candidate_costs.append(("fine", round_to_thousand(rng.randint(300000, 1200000)), "Phạt vi phạm hành chính giao thông"))
        if rng.random() < 0.15:
            candidate_costs.append(("other", round_to_thousand(rng.randint(50000, 200000)), "Chi phí phát sinh khác"))

        # Chèn chi phí âm (hoàn tiền / điều chỉnh giảm) trên chuyến không phải missing_cost
        if not negative_cost_done and not is_empty and t["id"] not in missing_cost_trip_ids:
            candidate_costs.append(("toll", -150000, "Hoàn tiền vé trạm thu phí tính trùng"))
            negative_cost_done = True

        # Nếu là chuyến thiếu chi phí: bỏ bớt 1-2 loại chi phí cơ bản (nhưng vẫn giữ ít nhất 1 dòng)
        if t["id"] in missing_cost_trip_ids and len(candidate_costs) >= 2:
            candidate_costs = candidate_costs[1:]  # Thiếu fuel

        # Điều chỉnh doanh thu hoặc chi phí cho chuyến LỖ (~12%) và LÃI MỎNG (~8%)
        # Lưu ý: với chuyến có hàng bình thường, có thể điều chỉnh chi phí phát sinh hoặc doanh thu đơn
        rev = trip_revenue_map.get(t["id"], 0)
        cur_cost_sum = sum(c[1] for c in candidate_costs)

        if t["id"] in loss_trip_ids and rev > 0:
            # Ép lỗ: tổng chi phí > doanh thu (105% - 130% doanh thu)
            if cur_cost_sum <= rev:
                extra_needed = round_to_thousand(rev * rng.uniform(1.06, 1.25) - cur_cost_sum)
                if extra_needed > 0:
                    candidate_costs.append(("repair", extra_needed, "Sửa chữa sự cố lớn dọc tuyến (gây lỗ chuyến)"))
        elif t["id"] in thin_trip_ids and rev > 0:
            # Ép lãi mỏng: 0 <= lãi < 3% doanh thu => tổng chi phí trong [97.5% rev, 99.8% rev]
            target_cost = round_to_thousand(rev * rng.uniform(0.975, 0.996))
            if cur_cost_sum < target_cost:
                diff = target_cost - cur_cost_sum
                if diff >= 1000:
                    candidate_costs.append(("loading", diff, "Phí bốc xếp tăng cường / chờ ca"))
            elif cur_cost_sum > rev:
                # Giảm fuel hoặc loading để đưa về lãi mỏng
                scale = target_cost / max(1, cur_cost_sum)
                candidate_costs = [
                    (ct, round_to_thousand(amt * scale) if amt > 0 else amt, note)
                    for ct, amt, note in candidate_costs
                ]
        elif not is_empty and rev > 0 and cur_cost_sum >= rev * 0.97:
            # Các chuyến bình thường phải có lãi rõ ràng (>= 5%) để không làm lệch tỷ lệ lỗ/lãi mỏng
            target_cost = round_to_thousand(rev * rng.uniform(0.65, 0.88))
            scale = target_cost / max(1, cur_cost_sum)
            candidate_costs = [
                (ct, round_to_thousand(amt * scale) if amt > 0 else amt, note)
                for ct, amt, note in candidate_costs
            ]

        for idx_c, (c_type, amt, note) in enumerate(candidate_costs):
            incurred_at = base_time + timedelta(hours=rng.randint(0, max(1, int((end_time - base_time).total_seconds() // 3600))))
            if t["id"] in late_entry_trip_ids and idx_c == len(candidate_costs) - 1 and t["closed_at"] is not None:
                # Chi phí nhập muộn sau khi chuyến đã closed
                entered_at = t["closed_at"] + timedelta(hours=rng.randint(3, 72))
            else:
                entered_at = incurred_at + timedelta(hours=rng.randint(1, 12))
                if t["closed_at"] is not None and entered_at > t["closed_at"]:
                    entered_at = t["closed_at"] - timedelta(minutes=rng.randint(10, 120))

            trip_costs.append({
                "id": cost_id,
                "trip_id": t["id"],
                "cost_type": c_type,
                "amount_vnd": amt,
                "incurred_at": incurred_at,
                "entered_at": entered_at,
                "note": note,
            })
            cost_id += 1

    return {
        "trips": trips,
        "orders": orders,
        "order_trip_allocations": order_trip_allocations,
        "trip_costs": trip_costs,
        "meta": {
            "empty_trip_ids": empty_trip_ids,
            "multi_trip_ids": multi_trip_ids,
            "missing_cost_trip_ids": missing_cost_trip_ids,
            "late_entry_trip_ids": late_entry_trip_ids,
        },
    }


# ==============================================================================
# BỘ GOLDEN CASES (8 CHUYẾN VIẾT TAY, TÍNH TAY EXPECTED_PROFIT_VND)
# ==============================================================================
def build_golden_cases() -> List[Dict[str, Any]]:
    """Trả về 8 golden cases độc lập với --size, expected_profit_vnd được tính tay sẵn."""
    return [
        {
            "case_id": "GOLDEN-01",
            "scenario": "Chuyến lãi bình thường",
            "trip": {
                "trip_code": "CH-GOLD-001",
                "route": "HCM - Cần Thơ (170 km)",
                "is_empty_return": False,
                "status": "closed",
            },
            "orders": [
                {"order_code": "DH-GOLD-001", "weight_kg": 8000, "revenue_vnd": 2560000}
            ],
            "trip_costs": [
                {"cost_type": "fuel", "amount_vnd": 750000},
                {"cost_type": "toll", "amount_vnd": 140000},
                {"cost_type": "driver_allowance", "amount_vnd": 300000},
            ],
            "expected_profit_vnd": 1370000,
            "explain": "Tổng doanh thu 2.560.000 - Tổng chi phí (750.000 + 140.000 + 300.000 = 1.190.000) = 1.370.000 VND.",
        },
        {
            "case_id": "GOLDEN-02",
            "scenario": "Chuyến lỗ do sửa chữa phát sinh",
            "trip": {
                "trip_code": "CH-GOLD-002",
                "route": "Hà Nội - Vinh (300 km)",
                "is_empty_return": False,
                "status": "closed",
            },
            "orders": [
                {"order_code": "DH-GOLD-002", "weight_kg": 5000, "revenue_vnd": 2400000}
            ],
            "trip_costs": [
                {"cost_type": "fuel", "amount_vnd": 1200000},
                {"cost_type": "toll", "amount_vnd": 280000},
                {"cost_type": "driver_allowance", "amount_vnd": 350000},
                {"cost_type": "repair", "amount_vnd": 1100000},
            ],
            "expected_profit_vnd": -530000,
            "explain": "Tổng doanh thu 2.400.000 - Tổng chi phí (1.200.000 + 280.000 + 350.000 + 1.100.000 = 2.930.000) = -530.000 VND (Lỗ).",
        },
        {
            "case_id": "GOLDEN-03",
            "scenario": "Chuyến hòa vốn",
            "trip": {
                "trip_code": "CH-GOLD-003",
                "route": "HCM - Biên Hòa (35 km)",
                "is_empty_return": False,
                "status": "completed",
            },
            "orders": [
                {"order_code": "DH-GOLD-003", "weight_kg": 4000, "revenue_vnd": 600000}
            ],
            "trip_costs": [
                {"cost_type": "fuel", "amount_vnd": 200000},
                {"cost_type": "toll", "amount_vnd": 35000},
                {"cost_type": "driver_allowance", "amount_vnd": 250000},
                {"cost_type": "loading", "amount_vnd": 115000},
            ],
            "expected_profit_vnd": 0,
            "explain": "Tổng doanh thu 600.000 - Tổng chi phí (200.000 + 35.000 + 250.000 + 115.000 = 600.000) = 0 VND (Hòa vốn).",
        },
        {
            "case_id": "GOLDEN-04",
            "scenario": "Chuyến về rỗng (doanh thu 0, có chi phí)",
            "trip": {
                "trip_code": "CH-GOLD-004",
                "route": "Đà Nẵng - Huế (105 km)",
                "is_empty_return": True,
                "status": "closed",
            },
            "orders": [],
            "trip_costs": [
                {"cost_type": "fuel", "amount_vnd": 350000},
                {"cost_type": "toll", "amount_vnd": 110000},
                {"cost_type": "driver_allowance", "amount_vnd": 250000},
            ],
            "expected_profit_vnd": -710000,
            "explain": "Chuyến về rỗng doanh thu = 0 - Tổng chi phí (350.000 + 110.000 + 250.000 = 710.000) = -710.000 VND.",
        },
        {
            "case_id": "GOLDEN-05",
            "scenario": "Chuyến nhiều đơn ghép cùng tuyến",
            "trip": {
                "trip_code": "CH-GOLD-005",
                "route": "HCM - Đà Nẵng (960 km)",
                "is_empty_return": False,
                "status": "closed",
            },
            "orders": [
                {"order_code": "DH-GOLD-005A", "weight_kg": 6000, "revenue_vnd": 6900000},
                {"order_code": "DH-GOLD-005B", "weight_kg": 4500, "revenue_vnd": 5175000},
                {"order_code": "DH-GOLD-005C", "weight_kg": 3000, "revenue_vnd": 3450000},
            ],
            "trip_costs": [
                {"cost_type": "fuel", "amount_vnd": 5400000},
                {"cost_type": "toll", "amount_vnd": 820000},
                {"cost_type": "driver_allowance", "amount_vnd": 900000},
                {"cost_type": "loading", "amount_vnd": 450000},
            ],
            "expected_profit_vnd": 7955000,
            "explain": "Tổng doanh thu 3 đơn (6.900.000 + 5.175.000 + 3.450.000 = 15.525.000) - Tổng chi phí (5.400.000 + 820.000 + 900.000 + 450.000 = 7.570.000) = 7.955.000 VND.",
        },
        {
            "case_id": "GOLDEN-06",
            "scenario": "Chuyến thiếu chi phí (chưa nhập xăng dầu)",
            "trip": {
                "trip_code": "CH-GOLD-006",
                "route": "Hà Nội - Hải Phòng (120 km)",
                "is_empty_return": False,
                "status": "completed",
            },
            "orders": [
                {"order_code": "DH-GOLD-006", "weight_kg": 10000, "revenue_vnd": 2600000}
            ],
            "trip_costs": [
                {"cost_type": "toll", "amount_vnd": 210000},
                {"cost_type": "driver_allowance", "amount_vnd": 300000},
            ],
            "expected_profit_vnd": 2090000,
            "explain": "Doanh thu 2.600.000 - Chi phí đã ghi nhận (210.000 + 300.000 = 510.000; thiếu fuel) = 2.090.000 VND.",
        },
        {
            "case_id": "GOLDEN-07",
            "scenario": "Chuyến có khoản chi âm (hoàn tiền vé BOT)",
            "trip": {
                "trip_code": "CH-GOLD-007",
                "route": "HCM - Nha Trang (430 km)",
                "is_empty_return": False,
                "status": "closed",
            },
            "orders": [
                {"order_code": "DH-GOLD-007", "weight_kg": 12000, "revenue_vnd": 7440000}
            ],
            "trip_costs": [
                {"cost_type": "fuel", "amount_vnd": 2300000},
                {"cost_type": "toll", "amount_vnd": 380000},
                {"cost_type": "toll", "amount_vnd": -120000, "note": "Hoàn tiền trạm thu phí"},
                {"cost_type": "driver_allowance", "amount_vnd": 600000},
            ],
            "expected_profit_vnd": 4280000,
            "explain": "Doanh thu 7.440.000 - Tổng chi phí (2.300.000 + 380.000 - 120.000 + 600.000 = 3.160.000) = 4.280.000 VND.",
        },
        {
            "case_id": "GOLDEN-08",
            "scenario": "Đơn lớn tách nhiều chuyến (tính lãi trên chuyến thứ 1 theo doanh thu phân bổ)",
            "trip": {
                "trip_code": "CH-GOLD-008A",
                "route": "HCM - Hà Nội (1.710 km)",
                "is_empty_return": False,
                "status": "closed",
            },
            "orders": [
                {
                    "order_code": "DH-GOLD-008",
                    "total_order_weight_kg": 36000,
                    "total_order_revenue_vnd": 66600000,
                    "allocated_weight_kg": 20000,
                    "revenue_vnd_allocated": 37000000,
                }
            ],
            "trip_costs": [
                {"cost_type": "fuel", "amount_vnd": 12500000},
                {"cost_type": "toll", "amount_vnd": 1450000},
                {"cost_type": "driver_allowance", "amount_vnd": 1500000},
                {"cost_type": "loading", "amount_vnd": 550000},
            ],
            "expected_profit_vnd": 21000000,
            "explain": "Đơn DH-GOLD-008 (66.600.000) tách 2 chuyến; chuyến CH-GOLD-008A được phân bổ 37.000.000 - Tổng chi phí (12.500.000 + 1.450.000 + 1.500.000 + 550.000 = 16.000.000) = 21.000.000 VND.",
        },
    ]


# ==============================================================================
# XUẤT FILE EXCEL "BẨN" + DIRTY_MAPPING.JSON
# ==============================================================================
def messy_date_str(dt: Optional[datetime], rng: random.Random) -> Any:
    """Biến đổi ngày giờ thành nhiều định dạng lộn xộn như file nhập tay."""
    if dt is None:
        return ""
    fmt = rng.choice(["dmy_slash", "dmy_short", "vn_text", "iso"])
    if fmt == "dmy_slash":
        return dt.strftime("%d/%m/%Y")
    if fmt == "dmy_short":
        return f"{dt.day}/{dt.month}/{str(dt.year)[2:]}"
    if fmt == "vn_text":
        return f"{dt.day} tháng {dt.month}"
    return dt.strftime("%Y-%m-%d")


def messy_money_val(amount: int, rng: random.Random) -> Any:
    """Biến đổi tiền VND: số nguyên, chuỗi dấu chấm, dấu phẩy hoặc kèm chữ 'đ'."""
    mode = rng.choice(["int", "dot_str", "comma_str", "vnd_str"])
    if mode == "int":
        return amount
    if mode == "dot_str":
        return f"{amount:,}".replace(",", ".")
    if mode == "comma_str":
        return f"{amount:,}"
    return f"{amount:,}".replace(",", ".") + " đ"


def messy_customer_name(name: str, rng: random.Random) -> str:
    """Làm bẩn tên khách hàng: viết tắt, hoa/thường, bỏ dấu."""
    s = name
    if rng.random() < 0.4:
        s = s.replace("Công ty TNHH", "Cty TNHH").replace("Công ty CP", "CTCP")
    if rng.random() < 0.35:
        s = strip_accents(s)
    case_mode = rng.choice(["as_is", "upper", "lower"])
    if case_mode == "upper":
        return s.upper()
    if case_mode == "lower":
        return s.lower()
    return s


def messy_plate(plate: str, rng: random.Random) -> str:
    """Làm bẩn biển số xe: bỏ dấu gạch/chấm."""
    if rng.random() < 0.5:
        return plate.replace("-", "").replace(".", "")
    return plate


def export_messy_excels(
    out_dir: Path,
    master: Dict[str, Any],
    tx: Dict[str, Any],
    rng: random.Random,
) -> None:
    """Xuất dump_orders_messy.xlsx, dump_trip_costs_messy.xlsx và dirty_mapping.json."""
    cust_map = {c["id"]: c for c in master["customers"]}
    loc_map = {l["id"]: l for l in master["locations"]}
    trip_map = {t["id"]: t for t in tx["trips"]}
    veh_map = {v["id"]: v for v in master["vehicles"]}

    # 1. dump_orders_messy.xlsx (chia sheet theo tháng created_at)
    wb_ord = openpyxl.Workbook()
    wb_ord.remove(wb_ord.active)

    orders_by_month: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for o in tx["orders"]:
        orders_by_month[o["created_at"].strftime("%Y-%m")].append(o)

    order_headers = [
        "Mã đơn", "Khách hàng", "Tên KH", "Điểm lấy", "Điểm giao",
        "Trọng lượng (kg)", "Ngày giao", "Ngày giao thực tế",
        "Doanh thu", "Trạng thái", "Mã chuyến",
    ]
    bold_font = Font(bold=True, size=11)
    header_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")

    for ym in sorted(orders_by_month.keys()):
        ws = wb_ord.create_sheet(title=f"T{ym[5:]}_{ym[:4]}")
        # Dòng tiêu đề công ty phía trên (merged cells) - header nằm ở dòng 4
        ws.merge_cells("A1:K1")
        ws["A1"] = "CÔNG TY CỔ PHẦN VẬN TẢI NỘI ĐỊA VIỆT NAM - BÁO CÁO ĐƠN HÀNG"
        ws["A1"].font = Font(bold=True, size=13)
        ws["A1"].alignment = Alignment(horizontal="center")
        ws.merge_cells("A2:K2")
        ws["A2"] = f"Kỳ dữ liệu: Tháng {ym[5:]}/{ym[:4]} (Dữ liệu xuất từ sổ theo dõi)"
        # Dòng 3 để trống
        for col_idx, h in enumerate(order_headers, start=1):
            cell = ws.cell(row=4, column=col_idx, value=h)
            cell.font = bold_font
            cell.fill = header_fill

        month_rows = orders_by_month[ym]
        row_idx = 5
        total_rev = 0
        for idx, o in enumerate(month_rows):
            cname = messy_customer_name(cust_map[o["customer_id"]]["name"], rng)
            t_code = trip_map[o["trip_id"]]["trip_code"] if o["trip_id"] else ""
            # Chèn dòng trống ngẫu nhiên
            if idx > 0 and idx % 45 == 0:
                row_idx += 1

            is_err = rng.random() < MESSY_ERROR_ROW_RATE
            weight_val: Any = -o["weight_kg"] if is_err else o["weight_kg"]
            deliv_str = "N/A" if is_err else messy_date_str(o["actual_delivery_at"], rng)
            kh_col2 = "" if is_err else cname

            row_vals = [
                o["order_code"],
                cname,
                kh_col2,
                loc_map[o["pickup_location_id"]]["name"],
                loc_map[o["delivery_location_id"]]["name"],
                weight_val,
                messy_date_str(o["requested_delivery_at"], rng),
                deliv_str,
                messy_money_val(o["revenue_vnd"], rng),
                o["status"].upper() if rng.random() < 0.5 else o["status"],
                t_code,
            ]
            for c_i, val in enumerate(row_vals, start=1):
                ws.cell(row=row_idx, column=c_i, value=val)
            total_rev += o["revenue_vnd"]
            row_idx += 1

            # Chèn dòng trùng lặp cố ý
            if rng.random() < MESSY_DUPLICATE_ROW_RATE:
                for c_i, val in enumerate(row_vals, start=1):
                    ws.cell(row=row_idx, column=c_i, value=val)
                row_idx += 1

        # Dòng tổng cộng ở cuối
        ws.cell(row=row_idx, column=1, value="TỔNG CỘNG").font = bold_font
        ws.cell(row=row_idx, column=9, value=total_rev).font = bold_font

    wb_ord.save(out_dir / "dump_orders_messy.xlsx")

    # 2. dump_trip_costs_messy.xlsx (chia sheet theo tháng incurred_at)
    wb_cost = openpyxl.Workbook()
    wb_cost.remove(wb_cost.active)

    costs_by_month: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for c in tx["trip_costs"]:
        costs_by_month[c["incurred_at"].strftime("%Y-%m")].append(c)

    cost_headers = [
        "Mã chuyến", "Biển số xe", "Loại chi phí", "Số tiền (VND)",
        "Ngày phát sinh", "Ngày nhập sổ", "Ghi chú",
    ]
    cost_vi_map = {ct["code"]: ct["name_vi"] for ct in master["cost_types"]}

    for ym in sorted(costs_by_month.keys()):
        ws = wb_cost.create_sheet(title=f"CP_{ym[5:]}_{ym[:4]}")
        ws.merge_cells("A1:G1")
        ws["A1"] = "BẢNG KÊ CHI PHÍ CHUYẾN XE (PHÒNG KẾ TOÁN)"
        ws["A1"].font = Font(bold=True, size=13)
        ws["A2"] = f"Tháng {ym[5:]}/{ym[:4]}"
        for col_idx, h in enumerate(cost_headers, start=1):
            cell = ws.cell(row=4, column=col_idx, value=h)
            cell.font = bold_font
            cell.fill = header_fill

        row_idx = 5
        total_amt = 0
        for idx, c in enumerate(costs_by_month[ym]):
            t = trip_map[c["trip_id"]]
            plate = messy_plate(veh_map[t["vehicle_id"]]["plate_number"], rng)
            if idx > 0 and idx % 60 == 0:
                row_idx += 1

            is_err = rng.random() < MESSY_ERROR_ROW_RATE
            ctype_str = c["cost_type"] if rng.random() < 0.5 else cost_vi_map.get(c["cost_type"], c["cost_type"])
            amt_val = "lỗi nhập" if is_err else messy_money_val(c["amount_vnd"], rng)

            row_vals = [
                t["trip_code"],
                plate,
                ctype_str,
                amt_val,
                messy_date_str(c["incurred_at"], rng),
                messy_date_str(c["entered_at"], rng),
                c["note"],
            ]
            for c_i, val in enumerate(row_vals, start=1):
                ws.cell(row=row_idx, column=c_i, value=val)
            total_amt += c["amount_vnd"]
            row_idx += 1

            if rng.random() < MESSY_DUPLICATE_ROW_RATE:
                for c_i, val in enumerate(row_vals, start=1):
                    ws.cell(row=row_idx, column=c_i, value=val)
                row_idx += 1

        ws.cell(row=row_idx, column=1, value="TỔNG CỘNG").font = bold_font
        ws.cell(row=row_idx, column=4, value=total_amt).font = bold_font

    wb_cost.save(out_dir / "dump_trip_costs_messy.xlsx")

    # 3. dirty_mapping.json
    dirty_mapping = {
        "dump_orders_messy.xlsx": {
            "header_row": 4,
            "summary_row_marker": "TỔNG CỘNG",
            "column_mapping": {
                "Mã đơn": "orders.order_code",
                "Khách hàng": "customers.name",
                "Tên KH": "customers.name (cột trùng nghĩa - dùng để đối chiếu nếu cột Khách hàng trống)",
                "Điểm lấy": "locations.name -> orders.pickup_location_id",
                "Điểm giao": "locations.name -> orders.delivery_location_id",
                "Trọng lượng (kg)": "orders.weight_kg",
                "Ngày giao": "orders.requested_delivery_at",
                "Ngày giao thực tế": "orders.actual_delivery_at",
                "Doanh thu": "orders.revenue_vnd",
                "Trạng thái": "orders.status",
                "Mã chuyến": "trips.trip_code -> orders.trip_id",
            },
        },
        "dump_trip_costs_messy.xlsx": {
            "header_row": 4,
            "summary_row_marker": "TỔNG CỘNG",
            "column_mapping": {
                "Mã chuyến": "trips.trip_code -> trip_costs.trip_id",
                "Biển số xe": "vehicles.plate_number (tham khảo đối chiếu)",
                "Loại chi phí": "cost_types.code / cost_types.name_vi -> trip_costs.cost_type",
                "Số tiền (VND)": "trip_costs.amount_vnd",
                "Ngày phát sinh": "trip_costs.incurred_at",
                "Ngày nhập sổ": "trip_costs.entered_at",
                "Ghi chú": "trip_costs.note",
            },
        },
    }
    with open(out_dir / "dirty_mapping.json", "w", encoding="utf-8") as f:
        json.dump(dirty_mapping, f, ensure_ascii=False, indent=2)


# ==============================================================================
# BỘ KIỂM TRA TÍNH NHẤT QUÁN (PASS / FAIL)
# ==============================================================================
def hash_csv_dir(out_dir: Path) -> Dict[str, str]:
    """Tính SHA-256 của toàn bộ file CSV trong thư mục."""
    hashes: Dict[str, str] = {}
    for p in sorted(out_dir.glob("*.csv")):
        h = hashlib.sha256()
        with open(p, "rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                h.update(chunk)
        hashes[p.name] = h.hexdigest()
    return hashes


def run_consistency_checks(
    master: Dict[str, Any],
    tx: Dict[str, Any],
    out_dir: Path,
    size: str,
    seed: int,
) -> bool:
    """Chạy toàn bộ kiểm tra tính nhất quán và in kết quả PASS/FAIL."""
    results: List[Tuple[str, bool, str]] = []

    cust_ids = {c["id"] for c in master["customers"]}
    loc_ids = {l["id"] for l in master["locations"]}
    vt_ids = {vt["id"] for vt in master["vehicle_types"]}
    veh_map = {v["id"]: v for v in master["vehicles"]}
    drv_map = {d["id"]: d for d in master["drivers"]}
    route_ids = {r["id"] for r in master["routes"]}
    ct_codes = {ct["code"] for ct in master["cost_types"]}
    trip_map = {t["id"]: t for t in tx["trips"]}
    order_map = {o["id"]: o for o in tx["orders"]}

    # 1. Kiểm tra khóa ngoại
    fk_errors = 0
    for v in master["vehicles"]:
        if v["vehicle_type_id"] not in vt_ids or v["home_location_id"] not in loc_ids:
            fk_errors += 1
    for r in master["routes"]:
        if r["origin_location_id"] not in loc_ids or r["destination_location_id"] not in loc_ids:
            fk_errors += 1
    for t in tx["trips"]:
        if t["vehicle_id"] not in veh_map or t["driver_id"] not in drv_map or t["route_id"] not in route_ids:
            fk_errors += 1
    for o in tx["orders"]:
        if o["customer_id"] not in cust_ids or o["pickup_location_id"] not in loc_ids or o["delivery_location_id"] not in loc_ids:
            fk_errors += 1
        if o["trip_id"] is not None and o["trip_id"] not in trip_map:
            fk_errors += 1
    for a in tx["order_trip_allocations"]:
        if a["order_id"] not in order_map or a["trip_id"] not in trip_map:
            fk_errors += 1
    for c in tx["trip_costs"]:
        if c["trip_id"] not in trip_map or c["cost_type"] not in ct_codes:
            fk_errors += 1
    results.append(("Khóa ngoại toàn vẹn", fk_errors == 0, f"lỗi={fk_errors}"))

    # 2. Không xe/tài xế nào có 2 chuyến trùng thời gian
    overlap_errors = 0
    v_slots: Dict[int, List[Tuple[datetime, datetime]]] = defaultdict(list)
    d_slots: Dict[int, List[Tuple[datetime, datetime]]] = defaultdict(list)
    for t in tx["trips"]:
        s = t["actual_start_at"] or t["planned_start_at"]
        e = t["actual_end_at"] or t["planned_end_at"]
        v_slots[t["vehicle_id"]].append((s, e))
        d_slots[t["driver_id"]].append((s, e))
    for slots in list(v_slots.values()) + list(d_slots.values()):
        slots.sort(key=lambda x: x[0])
        for i in range(len(slots) - 1):
            if slots[i][1] > slots[i + 1][0]:
                overlap_errors += 1
    results.append(("Không trùng lịch xe/tài xế", overlap_errors == 0, f"trùng={overlap_errors}"))

    # 3. Tổng weight_kg đơn trong chuyến <= payload xe
    vt_map = {vt["id"]: vt for vt in master["vehicle_types"]}
    trip_weight: Dict[int, int] = defaultdict(int)
    for o in tx["orders"]:
        if o["trip_id"] is not None:
            trip_weight[o["trip_id"]] += o["weight_kg"]
    for a in tx["order_trip_allocations"]:
        trip_weight[a["trip_id"]] += a["weight_kg"]

    overweight_errors = 0
    for tid, w in trip_weight.items():
        payload = vt_map[veh_map[trip_map[tid]["vehicle_id"]]["vehicle_type_id"]]["payload_kg"]
        if w > payload:
            overweight_errors += 1
    results.append(("Trọng tải chuyến <= payload xe", overweight_errors == 0, f"vượt tải={overweight_errors}"))

    # 4. Tổng phân bổ đơn tách chuyến == revenue đơn
    alloc_rev: Dict[int, int] = defaultdict(int)
    alloc_w: Dict[int, int] = defaultdict(int)
    for a in tx["order_trip_allocations"]:
        alloc_rev[a["order_id"]] += a["revenue_vnd_allocated"]
        alloc_w[a["order_id"]] += a["weight_kg"]
    alloc_errors = 0
    for oid_s, s_rev in alloc_rev.items():
        if s_rev != order_map[oid_s]["revenue_vnd"] or alloc_w[oid_s] != order_map[oid_s]["weight_kg"]:
            alloc_errors += 1
    results.append(("Tổng phân bổ đơn tách = revenue đơn", alloc_errors == 0, f"lệch={alloc_errors}"))

    # 5. Trạng thái và timestamp không mâu thuẫn
    state_errors = 0
    for o in tx["orders"]:
        if o["status"] == "delivered" and o["actual_delivery_at"] is None:
            state_errors += 1
        if o["status"] == "cancelled" and o["trip_id"] is not None:
            state_errors += 1
    for t in tx["trips"]:
        if t["status"] == "closed" and t["closed_at"] is None:
            state_errors += 1
        if t["status"] in ("completed", "closed") and (t["actual_start_at"] is None or t["actual_end_at"] is None):
            state_errors += 1
        if t["status"] == "planned" and (t["actual_start_at"] is not None or t["actual_end_at"] is not None):
            state_errors += 1
    results.append(("Trạng thái & timestamp nhất quán", state_errors == 0, f"mâu thuẫn={state_errors}"))

    # 6. Xe maintenance/retired và tài xế on_leave/resigned không được gán chuyến
    avail_errors = 0
    for t in tx["trips"]:
        if veh_map[t["vehicle_id"]]["status"] in ("maintenance", "retired"):
            avail_errors += 1
        if drv_map[t["driver_id"]]["status"] in ("on_leave", "resigned"):
            avail_errors += 1
    results.append(("Xe/tài xế nghỉ không bị gán chuyến", avail_errors == 0, f"vi phạm={avail_errors}"))

    # 7. Tỷ lệ các tình huống biên nằm trong ±3%
    n_trips = len(tx["trips"])
    n_orders = len(tx["orders"])
    trip_rev: Dict[int, int] = defaultdict(int)
    for o in tx["orders"]:
        if o["trip_id"] is not None:
            trip_rev[o["trip_id"]] += o["revenue_vnd"]
    for a in tx["order_trip_allocations"]:
        trip_rev[a["trip_id"]] += a["revenue_vnd_allocated"]
    trip_cost_sum: Dict[int, int] = defaultdict(int)
    for c in tx["trip_costs"]:
        trip_cost_sum[c["trip_id"]] += c["amount_vnd"]

    loss_cnt = 0
    thin_cnt = 0
    for t in tx["trips"]:
        if t["status"] == "cancelled":
            continue
        r = trip_rev.get(t["id"], 0)
        c = trip_cost_sum.get(t["id"], 0)
        p = r - c
        if p < 0:
            loss_cnt += 1
        elif r > 0 and p < r * 0.03:
            thin_cnt += 1

    empty_rate = len(tx["meta"]["empty_trip_ids"]) / max(1, n_trips)
    loss_rate = loss_cnt / max(1, n_trips)
    thin_rate = thin_cnt / max(1, n_trips)
    missing_cost_rate = len(tx["meta"]["missing_cost_trip_ids"]) / max(1, n_trips)
    unassigned_rate = sum(1 for o in tx["orders"] if o["status"] in ("draft", "confirmed") and o["trip_id"] is None) / max(1, n_orders)
    cancelled_rate = sum(1 for o in tx["orders"] if o["status"] == "cancelled") / max(1, n_orders)
    delivered_list = [o for o in tx["orders"] if o["status"] == "delivered" and o["actual_delivery_at"] is not None]
    late_deliv_rate = sum(1 for o in delivered_list if o["actual_delivery_at"] > o["requested_delivery_at"]) / max(1, len(delivered_list))

    rate_checks = [
        ("Chuyến về rỗng", empty_rate, EMPTY_RETURN_TRIP_RATE),
        ("Chuyến lỗ", loss_rate, LOSS_TRIP_RATE),
        ("Chuyến lãi mỏng", thin_rate, THIN_MARGIN_TRIP_RATE),
        ("Chuyến thiếu chi phí", missing_cost_rate, MISSING_COST_TRIP_RATE),
        ("Đơn chưa ghép", unassigned_rate, UNASSIGNED_ORDER_RATE),
        ("Đơn hủy", cancelled_rate, CANCELLED_ORDER_RATE),
        ("Đơn giao trễ", late_deliv_rate, LATE_DELIVERY_ORDER_RATE),
    ]
    rate_ok = all(abs(actual - target) <= RATE_TOLERANCE for _, actual, target in rate_checks)
    rate_detail = ", ".join(f"{name}={actual:.1%}(mục tiêu {target:.0%})" for name, actual, target in rate_checks)
    results.append(("Tỷ lệ tình huống biên (±3%)", rate_ok, rate_detail))

    # 8. Chạy 2 lần cùng seed -> hash CSV giống hệt nhau
    hashes_1 = hash_csv_dir(out_dir)
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        # Chạy lại cùng seed (với size nhỏ hơn nếu large để kiểm tra nhanh, hoặc cùng size)
        test_size = size if size != "large" else "small"
        generate_all(size=test_size, seed=seed, out_dir=tmp_path, skip_excel=True, run_checks=False)
        if test_size == size:
            hashes_2 = hash_csv_dir(tmp_path)
            det_ok = hashes_1 == hashes_2
        else:
            # Với large, chạy thêm 1 lần small vào tmp2 để so hash
            with tempfile.TemporaryDirectory() as tmp_dir2:
                tmp_path2 = Path(tmp_dir2)
                generate_all(size="small", seed=seed, out_dir=tmp_path2, skip_excel=True, run_checks=False)
                det_ok = hash_csv_dir(tmp_path) == hash_csv_dir(tmp_path2)
    results.append(("Tái lập cùng seed (SHA-256 CSV)", det_ok, f"{len(hashes_1)} files CSV khớp hash"))

    print("\n" + "=" * 70)
    print(f"KẾT QUẢ KIỂM TRA TÍNH NHẤT QUÁN (size={size}, seed={seed})")
    print("=" * 70)
    all_pass = True
    for label, ok, detail in results:
        status_str = "PASS" if ok else "FAIL"
        if not ok:
            all_pass = False
        print(f"[{status_str}] {label}: {detail}")
    print("=" * 70)
    print(f"TỔNG KẾT: {'PASS' if all_pass else 'FAIL'}")
    return all_pass


# ==============================================================================
# HÀM ĐIỀU PHỐI CHÍNH
# ==============================================================================
def generate_all(
    size: str,
    seed: int,
    out_dir: Path,
    skip_excel: bool = False,
    run_checks: bool = True,
) -> bool:
    """Thực thi toàn bộ quy trình sinh dữ liệu, golden cases, Excel bẩn và kiểm tra."""
    out_dir.mkdir(parents=True, exist_ok=True)

    random.seed(seed)
    Faker.seed(seed)
    fake = Faker("vi_VN")
    fake.seed_instance(seed)
    rng = random.Random(seed)

    master = build_master_data(fake, rng)
    tx = generate_transactions(master, size, rng)

    # Xuất các bảng CSV UTF-8 có BOM
    write_csv_bom(
        out_dir / "customers.csv",
        ["id", "code", "name", "tax_code", "phone", "email", "address", "province", "payment_terms_days", "is_active"],
        master["customers"],
    )
    write_csv_bom(
        out_dir / "locations.csv",
        ["id", "code", "name", "address", "province", "lat", "lng", "location_type"],
        master["locations"],
    )
    write_csv_bom(
        out_dir / "vehicle_types.csv",
        ["id", "name", "payload_kg", "fuel_l_per_100km_loaded", "fuel_l_per_100km_empty"],
        master["vehicle_types"],
    )
    write_csv_bom(
        out_dir / "vehicles.csv",
        ["id", "plate_number", "vehicle_type_id", "year", "status", "home_location_id"],
        master["vehicles"],
    )
    write_csv_bom(
        out_dir / "drivers.csv",
        ["id", "code", "full_name", "phone", "license_class", "status", "hired_date"],
        master["drivers"],
    )
    write_csv_bom(
        out_dir / "routes.csv",
        ["id", "origin_location_id", "destination_location_id", "distance_km", "toll_cost_vnd", "base_rate_per_ton_vnd"],
        master["routes"],
    )
    write_csv_bom(
        out_dir / "cost_types.csv",
        ["id", "code", "name_vi"],
        master["cost_types"],
    )

    orders_csv = []
    for o in tx["orders"]:
        row = dict(o)
        row["requested_pickup_at"] = iso_dt(o["requested_pickup_at"])
        row["requested_delivery_at"] = iso_dt(o["requested_delivery_at"])
        row["actual_delivery_at"] = iso_dt(o["actual_delivery_at"])
        row["created_at"] = iso_dt(o["created_at"])
        orders_csv.append(row)
    write_csv_bom(
        out_dir / "orders.csv",
        [
            "id", "order_code", "customer_id", "pickup_location_id", "delivery_location_id",
            "cargo_description", "weight_kg", "volume_m3", "requested_pickup_at",
            "requested_delivery_at", "actual_delivery_at", "revenue_vnd", "status", "trip_id", "created_at",
        ],
        orders_csv,
    )

    trips_csv = []
    for t in tx["trips"]:
        row = dict(t)
        row["planned_start_at"] = iso_dt(t["planned_start_at"])
        row["planned_end_at"] = iso_dt(t["planned_end_at"])
        row["actual_start_at"] = iso_dt(t["actual_start_at"])
        row["actual_end_at"] = iso_dt(t["actual_end_at"])
        row["closed_at"] = iso_dt(t["closed_at"])
        trips_csv.append(row)
    write_csv_bom(
        out_dir / "trips.csv",
        [
            "id", "trip_code", "vehicle_id", "driver_id", "route_id",
            "planned_start_at", "planned_end_at", "actual_start_at", "actual_end_at",
            "distance_km_actual", "is_empty_return", "status", "closed_at",
        ],
        trips_csv,
    )

    write_csv_bom(
        out_dir / "order_trip_allocations.csv",
        ["id", "order_id", "trip_id", "weight_kg", "revenue_vnd_allocated"],
        tx["order_trip_allocations"],
    )

    costs_csv = []
    for c in tx["trip_costs"]:
        row = dict(c)
        row["incurred_at"] = iso_dt(c["incurred_at"])
        row["entered_at"] = iso_dt(c["entered_at"])
        costs_csv.append(row)
    write_csv_bom(
        out_dir / "trip_costs.csv",
        ["id", "trip_id", "cost_type", "amount_vnd", "incurred_at", "entered_at", "note"],
        costs_csv,
    )

    # Golden cases
    golden = build_golden_cases()
    with open(out_dir / "golden_cases.json", "w", encoding="utf-8") as f:
        json.dump(golden, f, ensure_ascii=False, indent=2)

    # Messy Excels + mapping
    if not skip_excel:
        export_messy_excels(out_dir, master, tx, rng)

    if run_checks:
        return run_consistency_checks(master, tx, out_dir, size, seed)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Sinh dữ liệu giả lập TMS vận tải nội địa Việt Nam.")
    parser.add_argument("--size", choices=["small", "medium", "large"], default="small", help="Quy mô dữ liệu")
    parser.add_argument("--seed", type=int, default=42, help="Seed ngẫu nhiên cố định")
    parser.add_argument("--out", type=str, default="./data", help="Thư mục đầu ra")
    args = parser.parse_args()

    ok = generate_all(size=args.size, seed=args.seed, out_dir=Path(args.out))
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()