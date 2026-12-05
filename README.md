# TMS Demo

Khung MVP cho ứng dụng quản lý vận tải: Django, SQLite, HTMX và Tailwind CSS. Dashboard yêu cầu đăng nhập; số liệu và hoạt động trên trang là dữ liệu minh họa.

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

Tạo tài khoản ở bước createsuperuser. Khi server báo đang chạy, mở http://127.0.0.1:8000 và đăng nhập. Database SQLite được tạo tự động thành db.sqlite3 trong thư mục dự án.

Để chạy lại lần sau, chỉ cần:

~~~powershell
.\.venv\Scripts\python.exe manage.py runserver
~~~

## Test và lint

~~~powershell
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
~~~

## Build lại Tailwind

Sau khi đổi CSS hoặc thêm utility class vào template:

~~~powershell
npm run assets:build
~~~

HTMX được đóng gói local; app không cần tải HTMX từ CDN khi chạy.
