# Quy ước dự án

## Stack
- Python 3.13, Django 5.2, SQLite trong db.sqlite3.
- Django templates, HTMX 2 và Tailwind CSS 4 CLI; app chính là core.
- Node.js 22 dùng để biên dịch Tailwind và đóng gói HTMX local.
- Dữ liệu vận đơn trên dashboard hiện là dữ liệu mẫu trong core/views.py.

## Lệnh
- Cài Python dependencies: python -m pip install -r requirements.txt
- Cài và build frontend assets: npm install && npm run assets:build
- Tạo database: python manage.py migrate
- Chạy ứng dụng: python manage.py runserver
- Tạo tài khoản đăng nhập: python manage.py createsuperuser
- Test: python manage.py test
- Lint: ruff check .
- Kiểm tra format: ruff format --check .

## Quy ước
- Dùng Django templates và views cho giao diện; HTMX gửi/nhận HTML fragment.
- Bảo vệ trang bằng Django auth; mọi form POST phải có CSRF token.
- Đặt logic giao diện trong app core; thay đổi schema phải kèm migration.
- Không commit db.sqlite3, secret hoặc assets build sinh ra.

## Phạm vi MVP
- Đăng nhập/đăng xuất, dashboard vận tải được bảo vệ đăng nhập và một thao tác HTMX tải lại hoạt động mẫu.
- SQLite lưu dữ liệu Django; số liệu vận đơn trên dashboard vẫn là dữ liệu minh họa.

## Không làm trong MVP
- Không thêm CRUD vận đơn, khách hàng hoặc nhà vận chuyển.
- Không tích hợp tracking/carrier API, bản đồ, thanh toán hay hóa đơn.
- Không thêm đăng ký công khai, phân quyền nhiều vai trò, đa tenant hoặc frontend SPA.
- Không coi cấu hình hiện tại là cấu hình production.
