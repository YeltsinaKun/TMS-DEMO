# Spec giao diện và quy tắc kỹ thuật (app Documents)

Đây là nguồn về giao diện, bố cục sidebar và quy tắc kỹ thuật cho giao diện. Nghiệp vụ của app Documents nằm trong `docs/documents-spec.md`. Phần Orders, Dispatch và lãi/lỗ đã hoãn, nằm trong `docs/deferred/`.

Các mục đánh dấu **(chờ xác nhận)** là mặc định tạm thời, cần người nghiệp vụ xác nhận.

## 1. Quy tắc kỹ thuật cho giao diện

- Giao diện dùng Django templates + HTMX. Mỗi thao tác ghi là một request POST, server trả về đúng đoạn HTML của vùng thay đổi.
- Mọi request ghi gửi kèm CSRF token (đặt `hx-headers` ở thẻ `body`). Không tắt CSRF dưới bất kỳ lý do nào.
- Mọi view yêu cầu đăng nhập.
- Không dùng `|safe` hay `mark_safe` với dữ liệu người dùng.
- Xuất Excel: ô văn bản bắt đầu bằng `=`, `+`, `-`, `@` phải được vô hiệu hóa công thức.
- Giữ bảng màu và font Inter của prototype; dùng class Tailwind tương đương.

## 2. Responsive và kiểm tra giao diện

- Cỡ màn hình cần kiểm tra: 1920, 1366, 1280, 1024 và 390 px. Tại 1366 px, kiểm tra thêm Windows scaling 125% và 150%.
- Trang không được cuộn ngang. Bảng rộng đặt trong khung có cuộn ngang riêng.
- Dưới 1024 px, sidebar ẩn hoặc thu gọn. Dưới 768 px, drawer chiếm toàn bộ chiều rộng.
- Cột bảng có chiều rộng tối thiểu. Số tiền, mã đơn, ngày và badge không xuống dòng (`whitespace-nowrap`). Tên khách hàng và địa điểm có thể cắt bằng dấu ba chấm, kèm tooltip đầy đủ.
- Chip bộ lọc được phép xuống dòng nhưng không che nút khác.
- Không đặt chiều rộng cố định bằng pixel trong template, trừ khi có lý do ghi trong comment.
- Trước khi báo hoàn thành thay đổi giao diện, kiểm tra ít nhất ở 1366 px và 390 px.
- Khi báo hoàn thành một màn giao diện, đính kèm ảnh chụp ở 1920, 1366 và 390 px trong `docs/screenshots/<tên-màn>/`; đặt tên mỗi ảnh theo cỡ màn hình.
- Kiểm tra cấu trúc tự động (test HTML) là bổ sung, không thay thế kiểm tra bằng mắt.

## Sidebar điều hướng

**Ngôn ngữ**
- Nhãn sidebar dùng tiếng Anh (Documents, Shipment, Import, Statement, Coming soon...). Nội dung trong trang vẫn theo ngôn ngữ đã chốt cho từng trang.

**Cấu trúc**
- Mục đơn: liên kết thẳng tới một trang.
- Nhóm: nút mở/thu gọn, KHÔNG chuyển trang khi bấm. Tối đa 2 cấp lồng nhau.
- Không tạo mục giữ chỗ trùng ý nghĩa với tính năng đã có. Khi một tính năng thật thay cho mục "Coming soon" thì xóa mục "Coming soon" tương ứng.
- Nhóm hiện có: Documents > Shipment > Import, Statement.

**Bố cục**
- Sidebar rộng 272 px theo frame Sidebar 6 trong Figma (gồm padding ngang 16 px); nội dung trang bắt đầu ngay bên phải, không có thanh header toàn cục chứa tài khoản.
- Help là vị trí giữ chỗ chưa có chức năng; Log out đặt dưới cùng sidebar và tiếp tục gửi POST có CSRF.

**Kiểu hiển thị (mọi mục dùng chung)**
- Mỗi mục có icon nét mảnh size-4; chiều cao gọn, bo góc rounded-lg, padding ngang px-3, cỡ chữ text-sm.
- Chữ thường text-slate-600; rê chuột hover:bg-slate-50. Các mục trong nhóm cách nhau gap-1; các section cách nhau gap-4.
- Mục con thụt lề theo cấp, không dùng đường kẻ dọc; nhóm Documents có Shipment làm mục cha, Import và Statement thụt lề bên dưới.
- Mục "Coming soon" dùng chữ mờ, không bấm được, có aria-disabled="true".

**Nhóm mở/thu gọn**
- Dùng nút có aria-expanded phản ánh đúng trạng thái.
- Mũi tên là icon SVG, xoay 180° khi mở, có transition ngắn. Không dùng ký tự văn bản như "v".
- Khi đang ở trang con, các nhóm cha chứa trang đó mở sẵn.
- Không dùng viền đen quanh nút khi bấm chuột. Chỉ hiện vòng focus nhẹ khi dùng bàn phím (focus-visible, ví dụ ring xanh nhạt).

**Trạng thái active**
- Mục của trang đang mở: nền pill bg-blue-50, chữ text-blue-600 font-medium, có aria-current="page".

**Responsive**
- Dưới 1024 px sidebar ẩn hoặc thu gọn theo cách hiện có; các mục con vẫn phải truy cập được.
- Không đặt chiều rộng cố định bằng pixel trong template, trừ sidebar 272 px theo Figma Sidebar 6.
- Sidebar desktop có thể thu gọn thành mini-sidebar rộng 64 px; trạng thái lưu trong localStorage, nội dung chính chuyển lề đồng bộ với hiệu ứng 200 ms.
- Ở mini-sidebar, chỉ hiện icon và tooltip; bấm mục cha có submenu sẽ mở rộng sidebar để truy cập mục con.

**Kiểm tra khi sửa sidebar**
- Test: nhãn có mặt, mục đang mở có aria-current, nhóm cha mở sẵn ở trang con, mục "Sắp có" không còn trùng với tính năng thật.
- Kiểm tra bằng mắt ở 1366 và 390 px, lưu ảnh 1920/1366/390 vào docs/screenshots/<tên-màn>/ như quy định ở mục responsive.
- Không thêm thư viện JS cho việc mở/thu gọn.
