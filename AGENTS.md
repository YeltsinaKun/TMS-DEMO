# Quy ước dự án

## Nguồn sự thật
- Nghiệp vụ app Documents: `docs/documents-spec.md`, và các spec con cùng thư mục `docs/`.
- Giao diện, sidebar và quy tắc kỹ thuật: `docs/ui-spec.md`.
- Nội dung đã hoãn (Orders, Dispatch, lãi/lỗ): `docs/deferred/`. Không đọc, không sửa, trừ khi được yêu cầu.
- Nếu tài liệu mâu thuẫn, spec trong `docs/` thắng.

## Cổng kiểm tra
- Trước khi báo hoàn thành, chạy `.\check.ps1` và báo kết quả. Không báo xong khi check chưa qua.
- Thay đổi giao diện: chụp ảnh ở 1920, 1366 và 390 px vào `docs/screenshots/<tên-màn>/`.

## Mục "chờ xác nhận"
- Dùng mặc định trong spec và ghi rõ trong phần tóm tắt.
- Không tự đổi quy tắc nghiệp vụ.

## Stack
- Python 3.13, Django 5.2, SQLite trong `db.sqlite3`.
- Django templates, HTMX 2 và Tailwind CSS 4 CLI. App chính là `documents`.
- Node.js 22 dùng để biên dịch Tailwind và đóng gói HTMX local.

## Lệnh
- Cài Python dependencies: `python -m pip install -r requirements.txt`
- Cài và build frontend assets: `npm install && npm run assets:build`
- Tạo database: `python manage.py migrate`
- Chạy ứng dụng: `python manage.py runserver`
- Tạo tài khoản đăng nhập: `python manage.py createsuperuser`
- Test: `python manage.py test`
- Lint: `ruff check .`
- Kiểm tra format: `ruff format --check .`

## Quy ước
- Dùng Django templates và views cho giao diện; HTMX gửi và nhận HTML fragment.
- Bảo vệ trang bằng Django auth. Mọi form POST phải có CSRF token. Không tắt CSRF.
- Không dùng `|safe` hay `mark_safe` với dữ liệu người dùng.
- Xuất Excel: ô văn bản bắt đầu bằng `=`, `+`, `-`, `@` phải được vô hiệu hóa công thức.
- Thay đổi schema phải kèm migration.
- Không commit `db.sqlite3`, secret hoặc assets build sinh ra.
- Không dùng dữ liệu mẫu trong code. Dữ liệu test tạo trong test case.
- Không đưa thông tin đăng nhập của cổng e-invoice hoặc AEON vào repo.

## Phạm vi hiện tại
- Ứng dụng nội bộ cho nhân viên chứng từ kho vận: đăng nhập và đăng xuất, không có đăng ký công khai.
- Import file đơn hàng Excel đã sơ lý, theo alias cột, bỏ dòng Total, đọc nhiều sheet.
- Tô màu PO/BB theo quy tắc trong `docs/documents-po-bb-spec.md`.
- Bảng kê giao hàng theo từng sheet theo `docs/documents-statement-spec.md`.
- Checklist thủ công theo `docs/documents-manual-checklist.md`. App chỉ nhắc, không tự làm.
- Mọi trang và thao tác ghi yêu cầu đăng nhập.

## Ngoài phạm vi hiện tại
- Orders, Dispatch, lãi/lỗ, Dashboard, Vehicles, Drivers, Customers, Reports.
- Phân tuyến HCM/MK tự động (làm thủ công trước).
- Tracking/carrier API, bản đồ, thanh toán, đăng ký công khai, đa tenant, frontend SPA.

## Sidebar
- Chỉ hiện nhóm Documents và các mục con đang hoạt động.
- Sidebar chỉ hiển thị các mục đang hoạt động. Không tạo mục giữ chỗ.
