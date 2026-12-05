from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

root = Path(__file__).resolve().parents[1]
out = root / "Huong_dan_tu_quan_tri_TMS_Demo.docx"
navy, teal, ink, muted = "16324F", "0F766E", "263445", "5B6878"
pale, pale_teal, grid, white = "F2F5F8", "E8F5F2", "D6E0E8", "FFFFFF"


def font(run, size=9.5, color=ink, bold=False, face="Arial"):
    run.font.name = face
    rpr = run._element.get_or_add_rPr()
    rpr.rFonts.set(qn("w:ascii"), face)
    rpr.rFonts.set(qn("w:hAnsi"), face)
    rpr.rFonts.set(qn("w:eastAsia"), face)
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    run.bold = bold


def shade(cell, color):
    pr = cell._tc.get_or_add_tcPr()
    node = OxmlElement("w:shd")
    node.set(qn("w:fill"), color)
    pr.append(node)


def margins(cell, top=75, start=100, bottom=75, end=100):
    pr = cell._tc.get_or_add_tcPr()
    node = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        item = OxmlElement(f"w:{side}")
        item.set(qn("w:w"), str(val))
        item.set(qn("w:type"), "dxa")
        node.append(item)
    pr.append(node)


def para(text="", size=9.5, color=ink, bold=False, after=4, style=None):
    p = doc.add_paragraph(style=style) if style else doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.06
    if text:
        font(p.add_run(text), size=size, color=color, bold=bold)
    return p


def heading(text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(5 if level == 1 else 4)
    p.paragraph_format.space_after = Pt(6 if level == 1 else 3)
    font(
        p.add_run(text),
        size=15 if level == 1 else 11,
        color=navy if level == 1 else teal,
        bold=True,
    )
    return p


def bullet(text):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Inches(0.23)
    p.paragraph_format.first_line_indent = Inches(-0.13)
    p.paragraph_format.space_after = Pt(2.5)
    p.paragraph_format.line_spacing = 1.03
    font(p.add_run(text), size=9.2)
    return p


def number(text):
    p = doc.add_paragraph(style="List Number")
    p.paragraph_format.left_indent = Inches(0.25)
    p.paragraph_format.first_line_indent = Inches(-0.16)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.03
    font(p.add_run(text), size=9.2)
    return p


def code(text):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    c = t.cell(0, 0)
    shade(c, pale)
    margins(c, top=75, start=130, bottom=75, end=130)
    c.text = ""
    for i, line in enumerate(text.splitlines()):
        p = c.paragraphs[0] if i == 0 else c.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        font(p.add_run(line or " "), size=8.1, color="25364A", face="Consolas")
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def table(headers, rows, widths, size=8.1):
    t = doc.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    t.style = "Table Grid"
    for i, h in enumerate(headers):
        c = t.rows[0].cells[i]
        c.width = Inches(widths[i])
        c.text = h
        shade(c, navy)
        margins(c)
        c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        for p in c.paragraphs:
            p.paragraph_format.space_after = Pt(0)
            for r in p.runs:
                font(r, size=8.1, color=white, bold=True)
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    t.rows[0]._tr.get_or_add_trPr().append(repeat)
    for ri, row in enumerate(rows):
        cells = t.add_row().cells
        for i, value in enumerate(row):
            c = cells[i]
            c.width = Inches(widths[i])
            c.text = value
            margins(c)
            c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if ri % 2:
                shade(c, "F7F9FB")
            for p in c.paragraphs:
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.02
                for r in p.runs:
                    font(r, size=size)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return t


def callout(title, text, color=pale_teal):
    t = doc.add_table(rows=1, cols=1)
    c = t.cell(0, 0)
    shade(c, color)
    margins(c, top=110, start=145, bottom=100, end=145)
    c.text = ""
    p = c.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    font(p.add_run(title), size=9.5, color=teal, bold=True)
    p = c.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.03
    font(p.add_run(text), size=8.9)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def page(title, intro):
    doc.add_page_break()
    heading(title, 1)
    para(intro, after=7)


doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.27), Inches(11.69)
sec.top_margin = sec.bottom_margin = Inches(0.62)
sec.left_margin = sec.right_margin = Inches(0.68)
normal = doc.styles["Normal"]
normal.font.name = "Arial"
normal.font.size = Pt(9.5)
normal.font.color.rgb = RGBColor.from_string(ink)
normal._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
normal.paragraph_format.space_after = Pt(4)
normal.paragraph_format.line_spacing = 1.06
for name, size, color in (("Heading 1", 15, navy), ("Heading 2", 11, teal)):
    st = doc.styles[name]
    st.font.name = "Arial"
    st.font.size = Pt(size)
    st.font.bold = True
    st.font.color.rgb = RGBColor.from_string(color)
    st._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    st._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    st._element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")
doc.core_properties.title = "Tự quản trị project TMS Demo"
doc.core_properties.subject = "Hướng dẫn đọc code, sửa giao diện và phát triển project Django"
doc.core_properties.author = "TMS Demo"

# Page 1
p = doc.add_paragraph(style="Title")
p.paragraph_format.space_before = Pt(7)
p.paragraph_format.space_after = Pt(3)
font(p.add_run("Tự quản trị project TMS Demo"), size=24, color=navy, bold=True)
p = doc.add_paragraph()
p.paragraph_format.space_after = Pt(12)
font(p.add_run("Hướng dẫn đọc code, sửa giao diện và thêm tính năng"), size=11.5, color=teal)
para(
    "Mục tiêu của tài liệu này là giúp bạn tự tìm đúng file khi muốn thay đổi project. "
    "Bạn không cần học thuộc toàn bộ code. Hãy xác định điều muốn đổi, lần theo đường đi của nó "
    "qua các lớp, rồi sửa ở nơi chịu trách nhiệm cho phần đó.",
    after=7,
)
callout(
    "Quy tắc nhớ nhanh",
    "Nội dung và bố cục nằm trong template. Dữ liệu và xử lý nằm trong view. "
    "URL nối trình duyệt tới view. CSS được tạo từ Tailwind. "
    "Tài khoản và phiên đăng nhập nằm trong SQLite.",
)
heading("01 Mô hình hoạt động", 1)
table(
    ["Trình duyệt", "URL", "View", "Template", "Trang hiện ra"],
    [
        [
            "Gửi yêu cầu",
            "config/urls.py rồi core/urls.py",
            "core/views.py chuẩn bị dữ liệu",
            "HTML trong templates",
            "HTML, CSS và HTMX",
        ]
    ],
    [1.36, 1.36, 1.36, 1.36, 1.36],
    size=7.8,
)
para(
    "Ví dụ: khi mở trang chủ, Django tìm URL, gọi view dashboard, đưa dữ liệu cho template rồi gửi "
    "HTML về trình duyệt. Template dùng khung chung để nạp CSS và thư viện HTMX.",
    after=5,
)
heading("Luồng đăng nhập", 2)
number("Bạn mở trang; nếu chưa đăng nhập, Django chuyển đến /accounts/login/.")
number("Bạn gửi tên đăng nhập và mật khẩu qua form có CSRF token.")
number("Django kiểm tra tài khoản, lưu phiên đăng nhập trong SQLite và gửi cookie về trình duyệt.")
number("Các view có @login_required chỉ tiếp tục khi phiên đăng nhập hợp lệ.")
callout(
    "Trạng thái dữ liệu hiện tại",
    "db.sqlite3 lưu tài khoản và phiên đăng nhập. Các vận đơn và chỉ số trên dashboard "
    "vẫn là dữ liệu "
    "mẫu trong code, chưa được lưu thành bản ghi vận tải.",
    color=pale,
)

# Page 2
page(
    "02 Tìm đúng file trước khi sửa",
    "Bắt đầu từ nơi gần nhất với phần bạn nhìn thấy trên màn hình. Bảng này cho biết "
    "vai trò của các "
    "file chính trong repo.",
)
table(
    ["File hoặc thư mục", "Nhiệm vụ"],
    [
        ["manage.py", "Cửa vào cho các lệnh Django như runserver, migrate và test."],
        [
            "config/settings.py",
            "Cấu hình Django, SQLite, ngôn ngữ, múi giờ, static files và URL đăng nhập.",
        ],
        ["config/urls.py", "Nối login, logout, admin và URL của app core."],
        ["core/urls.py", "Khai báo URL dashboard và URL trả phần HTML cho HTMX."],
        ["core/views.py", "Xử lý yêu cầu, giữ dữ liệu mẫu và truyền dữ liệu vào template."],
        ["core/templates/core/", "Template của dashboard và phần hoạt động gần đây."],
        [
            "templates/base.html",
            "Khung trang chung, thanh trên cùng, CSS Tailwind và thư viện HTMX.",
        ],
        ["templates/registration/login.html", "Màn hình đăng nhập."],
        [
            "assets/css/input.css",
            "Điểm bắt đầu của Tailwind và nơi chỉ định thư mục template cần quét.",
        ],
        [
            "package.json và package-lock.json",
            "Khai báo công cụ JavaScript; lock file giữ phiên bản dependency đã cài.",
        ],
        ["scripts/copy-htmx.mjs", "Chép HTMX từ node_modules vào static/vendor khi build assets."],
        [
            "static/css/app.css và static/vendor/",
            "Assets được tạo ra. Không sửa trực tiếp; hãy build lại từ nguồn.",
        ],
        ["requirements.txt và pyproject.toml", "Thư viện Python và quy tắc lint/format."],
        ["core/tests.py", "Kiểm tra đăng nhập, bảo vệ dashboard và phản hồi HTML của HTMX."],
        [
            "gen_tms_data.py và data_small/",
            "Bộ sinh dữ liệu TMS riêng; hiện chưa được dashboard sử dụng.",
        ],
    ],
    [2.35, 4.45],
    size=7.7,
)
callout(
    "Mẹo tìm code",
    "Trong VS Code, dùng Ctrl+Shift+F để tìm chữ đang hiện trên trang hoặc tên URL. Dùng Ctrl+P để "
    "mở nhanh file theo tên. Tìm trước, rồi đọc hàm hoặc template quanh kết quả.",
)

# Page 3
page(
    "03 Muốn đổi gì thì sửa ở đâu",
    "Thay đổi thường cần phối hợp vài file. Sửa nhỏ từng lớp sẽ dễ biết lỗi xuất phát từ đâu.",
)
table(
    ["Mục tiêu", "Nơi sửa", "Cách nghĩ"],
    [
        [
            "Đổi tiêu đề, nhãn hoặc bố cục",
            "core/templates/core/dashboard.html",
            "HTML quyết định nội dung; class Tailwind quyết định cách trình bày.",
        ],
        [
            "Đổi số KPI",
            "Hiện các số được ghi trực tiếp trong dashboard.html.",
            "Muốn tính tự động thì tính trong view, truyền biến cho template.",
        ],
        [
            "Đổi vận đơn mẫu",
            "DEMO_SHIPMENTS ở đầu core/views.py.",
            "Sửa route, carrier, status hoặc eta; template đã lặp danh sách.",
        ],
        [
            "Đổi hoạt động mẫu",
            "DEMO_ACTIVITY trong core/views.py.",
            "View gửi danh sách này tới template hoạt động.",
        ],
        [
            "Thêm tương tác HTMX",
            "partials/activity.html, core/urls.py, core/views.py.",
            "Nút gọi URL; URL gọi view; view trả HTML fragment.",
        ],
        [
            "Thêm trang mới",
            "View, core/urls.py và template mới trong core/templates/core/.",
            "Nếu trang riêng tư, thêm @login_required.",
        ],
        [
            "Đổi login hoặc logout",
            "config/urls.py và templates/registration/login.html.",
            "Giữ CSRF token trên form POST; dùng Django auth.",
        ],
    ],
    [1.55, 2.3, 2.95],
    size=7.7,
)
heading("Ví dụ thay tuyến đường của một vận đơn", 2)
para(
    "Mở core/views.py, tìm DEMO_SHIPMENTS, đổi giá trị route của mã TMS-2048. View gửi danh sách "
    "shipments sang dashboard.html; template đọc shipment.route để hiện tuyến đường. "
    "Bạn không cần sửa SQLite vì dòng này chưa nằm trong database."
)
heading("Ví dụ thêm nút cập nhật", 2)
para(
    "Trong partials/activity.html, xem hx-get, hx-target và hx-swap. Chúng chỉ ra URL "
    "được gọi, vùng "
    "sẽ thay thế và cách thay. Tiếp theo tìm tên URL trong core/urls.py rồi mở view cùng tên "
    "trong core/views.py."
)
callout(
    "Sau khi thêm class Tailwind",
    "Chạy npm run assets:build để quét template và tạo lại static/css/app.css. "
    "Không sửa file CSS đã build.",
)

# Page 4
page(
    "04 Khi muốn lưu dữ liệu thật",
    "SQLite hiện hoạt động cho các bảng Django như tài khoản và phiên đăng nhập. "
    "Project chưa có model vận đơn riêng.",
)
heading("Database và file db.sqlite3", 2)
para(
    "Cấu hình trong config/settings.py trỏ Django tới db.sqlite3 ở thư mục gốc. "
    "File database có thể "
    "chứa tài khoản bạn đã tạo. Không mở và sửa file bằng trình soạn thảo văn bản; hãy dùng lệnh "
    "Django. Sao lưu file trước khi thay đổi lớn hoặc thử migration có thể ảnh hưởng dữ liệu."
)
heading("Thêm bảng vận đơn", 2)
number(
    "Tạo core/models.py và định nghĩa model, ví dụ mã vận đơn, tuyến đường, trạng thái "
    "và thời gian "
    "dự kiến."
)
number("Tạo migration rồi áp dụng vào SQLite:")
code(
    ".\\.venv\\Scripts\\python.exe manage.py makemigrations\n"
    ".\\.venv\\Scripts\\python.exe manage.py migrate"
)
number("Sửa view dashboard để truy vấn model qua Django ORM thay vì dùng DEMO_SHIPMENTS.")
number("Truyền kết quả query vào template; template tiếp tục hiển thị danh sách.")
number(
    "Thêm test cho việc đọc dữ liệu. Nếu muốn chỉnh bản ghi qua Django Admin, đăng ký model trong "
    "core/admin.py."
)
callout(
    "Migration là lịch sử thay đổi database",
    "Sau khi thêm hoặc sửa model, tạo migration rồi chạy migrate. "
    "Đừng xóa migration cũ để sửa lỗi; "
    "hãy tạo migration mới hoặc khôi phục từ backup.",
    color=pale,
)
heading("Dữ liệu có sẵn bên cạnh app", 2)
para(
    "gen_tms_data.py sinh CSV, Excel và dữ liệu kiểm thử trong data_small/. Script này độc lập với "
    "Django. Muốn hiện các file đó trên dashboard thì cần thêm bước import hoặc model/query riêng; "
    "chạy script không tự đưa dữ liệu vào db.sqlite3."
)

# Page 5
page(
    "05 Các lệnh dùng thường xuyên",
    "Các lệnh giả sử bạn đã tạo môi trường .venv theo README.md và đang ở thư mục project trong "
    "PowerShell.",
)
heading("Chạy website hằng ngày", 2)
code(".\\.venv\\Scripts\\python.exe manage.py runserver")
para("Mở http://127.0.0.1:8000. Giữ cửa sổ PowerShell đang chạy server mở; nhấn Ctrl+C để dừng.")
heading("Database và tài khoản", 2)
code(
    "# Áp dụng migration đang chờ\n.\\.venv\\Scripts\\python.exe manage.py migrate\n\n"
    "# Tạo tài khoản quản trị\n.\\.venv\\Scripts\\python.exe manage.py createsuperuser"
)
heading("Test và kiểm tra cấu hình", 2)
code(".\\.venv\\Scripts\\python.exe manage.py test\n.\\.venv\\Scripts\\python.exe manage.py check")
heading("Build giao diện và kiểm tra Python", 2)
code(
    "# Build Tailwind CSS và chép HTMX vào static/\nnpm run assets:build\n\n"
    "# Lint và kiểm tra format\n.\\.venv\\Scripts\\ruff.exe check .\n"
    ".\\.venv\\Scripts\\ruff.exe format --check ."
)
heading("Thêm thư viện", 2)
bullet(
    "Thư viện Python: thêm vào requirements.txt rồi cài bằng "
    "python -m pip install -r requirements.txt."
)
bullet(
    "Thư viện JavaScript: dùng npm install ten-goi để cập nhật package.json và package-lock.json."
)
bullet("Không sửa bên trong node_modules; npm có thể xóa và tạo lại thư mục đó.")
callout(
    "Tệp sinh tự động",
    "static/css/app.css được build từ assets/css/input.css và class trong template. "
    "static/vendor/htmx.min.js được chép từ package HTMX. Sửa nguồn rồi build lại "
    "thay vì sửa các file này.",
)

# Page 6
page(
    "06 Tìm lỗi và sửa an toàn",
    "Bắt đầu từ biểu hiện và kiểm tra đúng lớp của ứng dụng thay vì sửa nhiều file cùng lúc.",
)
table(
    ["Biểu hiện", "Nơi kiểm tra đầu tiên"],
    [
        ["URL bị 404", "Kiểm tra path trong config/urls.py và core/urls.py."],
        [
            "Dữ liệu sai hoặc trống",
            "Kiểm tra view truyền đúng key trong context và template dùng đúng tên biến.",
        ],
        [
            "Không có kiểu dáng Tailwind",
            "Chạy npm run assets:build; kiểm tra static/css/app.css và đường dẫn trong base.html.",
        ],
        [
            "HTMX không cập nhật",
            "Kiểm tra htmx.min.js, hx-get/hx-target, URL và view trả fragment.",
        ],
        [
            "Không đăng nhập được",
            "Kiểm tra tài khoản, auth URL, template login, mật khẩu và session database.",
        ],
        [
            "Model mới không có bảng",
            "Tạo migration rồi chạy migrate; đọc thông báo của makemigrations.",
        ],
    ],
    [1.8, 5.0],
    size=8.0,
)
heading("Một vòng sửa code dễ theo dõi", 2)
number("Mô tả cụ thể điều muốn đổi, ví dụ sửa nhãn KPI hoặc thêm cột trạng thái.")
number("Tìm chữ hoặc tên biến trong VS Code bằng Ctrl+Shift+F.")
number("Đọc view và template liên quan trước khi sửa để biết dữ liệu đi từ đâu đến đâu.")
number("Sửa một thay đổi nhỏ; nếu thêm class Tailwind thì build assets lại.")
number("Chạy test hoặc manage.py check; mở trang và thử đúng thao tác vừa thay.")
number("Nếu xuất hiện lỗi mới, xem terminal server và kiểm tra lớp vừa thay đổi trước.")
callout(
    "Ba bài tập khởi đầu",
    "1. Đổi tiêu đề trong dashboard.html. 2. Đổi tuyến đường TMS-2048 trong views.py. "
    "3. Thêm class Tailwind, chạy assets:build và xem thay đổi trên trang.",
)
para(
    "Đọc README.md để cài và chạy project. CLAUDE.md ghi stack, lệnh thường dùng, quy ước code và "
    "các phần chưa thuộc MVP.",
    after=0,
)

doc.save(out)
print(out)
