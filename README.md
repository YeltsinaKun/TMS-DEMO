# TMS Demo

Ứng dụng nội bộ xử lý chứng từ kho vận: import file đơn hàng, tô màu PO/BB, lập bảng kê giao hàng theo tuyến. Dùng Django, SQLite, HTMX và Tailwind CSS.

## Yêu cầu

- Python 3.13 (Python 3.12+ có thể dùng nếu tương thích với dependencies).
- Node.js 22+ và npm để build CSS Tailwind và đóng gói HTMX.

Không cần Docker hoặc cài riêng database server.

## Cài đặt và chạy trên Windows

Mở PowerShell tại thư mục dự án, chạy:

~~~powershell
py -m venv .venv
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm install
npm run assets:build
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver
~~~

Tạo tài khoản ở bước createsuperuser. Khi server báo đang chạy, mở http://127.0.0.1:8000 và đăng nhập. Database SQLite được tạo tự động thành `db.sqlite3` trong thư mục dự án.

Để chạy lại lần sau, chỉ cần:

~~~powershell
.\.venv\Scripts\python.exe manage.py runserver
~~~

## Test và lint

~~~powershell
.\check.ps1
~~~

Script này chạy lint, kiểm tra format, test và kiểm tra cấu hình deploy.

## Build lại Tailwind

Sau khi đổi CSS hoặc thêm utility class vào template:

~~~powershell
npm run assets:build
~~~

HTMX được đóng gói local; app không cần tải HTMX từ CDN khi chạy.

## Tài liệu

- `docs/documents-spec.md`: tổng quan app Documents và luồng xử lý.
- `docs/documents-import-spec.md`, `docs/documents-statement-spec.md`, `docs/documents-po-bb-spec.md`, `docs/documents-manual-checklist.md`: các spec chi tiết.
- `docs/ui-spec.md`: giao diện và quy tắc kỹ thuật.
