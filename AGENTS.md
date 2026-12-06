# Quy ước dự án

## Stack
- Python 3.13, Django 5.2, SQLite trong db.sqlite3.
- Django templates, HTMX 2 và Tailwind CSS 4 CLI; app chính là core.
- Node.js 22 dùng để biên dịch Tailwind và đóng gói HTMX local.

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
- Trước khi sửa Orders, Dispatch hoặc phần lãi/lỗ, đọc `docs/ui-spec.md`.
- Dùng Django templates và views cho giao diện; HTMX gửi/nhận HTML fragment.
- Bảo vệ trang bằng Django auth; mọi form POST phải có CSRF token.
- Đặt logic giao diện trong app core; thay đổi schema phải kèm migration.
- Không commit db.sqlite3, secret hoặc assets build sinh ra.

## Phạm vi MVP
- Ứng dụng nội bộ cho nhân viên điều phối vận tải: đăng nhập và đăng xuất; không có đăng ký công khai.
- Tạo, xem, tìm kiếm/lọc và cập nhật vận đơn với thông tin khách hàng, điểm lấy/giao, thời gian dự kiến và trạng thái.
- Điều phối vận đơn bằng cách gán tài xế và phương tiện; quản lý danh sách tài xế và phương tiện ở mức cơ bản, có thể dùng Django Admin ban đầu.
- Theo dõi vòng đời vận đơn bằng các trạng thái hợp lệ; thay đổi được lưu bền vững trong SQLite và còn nguyên sau khi tải lại trang.
- Dashboard hiển thị số liệu và hoạt động gần đây được tính từ dữ liệu đã lưu, không ghi cố định trong template.
- Các trang và thao tác ghi dữ liệu yêu cầu đăng nhập; dữ liệu đầu vào được kiểm tra và các luồng chính có test.

## Tạm thời
- Dashboard hiện còn dùng dữ liệu mẫu khai báo trong core/views.py; một số KPI đang ghi trực tiếp trong template. Đây là trạng thái demo, chưa phải chức năng MVP hoàn tất.
- Dùng dữ liệu mẫu để phát triển giao diện; khi xây luồng vận đơn thật, thay bằng model/query Django và giữ dữ liệu mẫu trong fixture hoặc công cụ seed riêng.
- Tracking/carrier API, bản đồ, thanh toán, hóa đơn, đăng ký công khai, phân quyền nhiều vai trò, đa tenant và frontend SPA nằm ngoài MVP ban đầu.

## Không làm trong MVP
- Không coi cấu hình hiện tại là cấu hình production.
