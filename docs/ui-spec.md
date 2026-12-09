# Spec giao diện và quy tắc nghiệp vụ MVP (TMS)

Đây là nguồn duy nhất về giao diện và quy tắc gán/lãi lỗ cho MVP. Nếu mâu thuẫn với prototype HTML hoặc các tài liệu đề xuất cũ, file này thắng. Prototype HTML chỉ dùng làm mẫu CSS và bố cục. Dữ liệu luôn lấy từ database, không dùng dữ liệu mẫu trong JavaScript.

Các mục đánh dấu **(chờ xác nhận)** là mặc định tạm thời, cần người nghiệp vụ của công ty xác nhận.

## 1. Phạm vi và thứ tự xây (vertical slice)

1. **Orders**: bảng, bộ lọc đã lưu, phân trang server, drawer cơ bản.
2. **Dispatch**: gán đơn vào chuyến bằng nút, kiểm tra ở server.
3. **Lãi/lỗ**: dòng trên thẻ chuyến, khối trong drawer đơn, tổng trong ngày, nhãn "tạm tính".
4. **Xuất Excel**.

**Hoãn khỏi MVP:** gợi ý gán tự động; tạo/sửa đơn tách chuyến trên giao diện (chỉ hiển thị chỉ đọc); kéo thả; phím tắt; skeleton; thông điệp rỗng riêng theo từng bộ lọc.

## 2. Trạng thái đơn và chuyến

- Đơn: `draft`, `confirmed`, `assigned`, `in_transit`, `delivered`, `cancelled`.
- Chuyến: `planned`, `in_progress`, `completed`, `closed`, `cancelled`.
- "Sắp trễ" và "Trễ" **không phải trạng thái lưu**. Suy ra khi hiển thị:
  - Trễ: đơn chưa giao/chưa hủy mà đã quá `requested_delivery_at`.
  - Sắp trễ: còn không quá `LATE_WARNING_HOURS` giờ tới hạn giao (hằng số cấu hình, mặc định 4, **chờ xác nhận**).
  - Đơn đã giao có `actual_delivery_at` > `requested_delivery_at` hiển thị nhãn "Giao trễ".

## 3. Màn Orders

- Cột theo thứ tự: Mã đơn, Khách hàng, Điểm lấy, Điểm giao (tên địa điểm thật), Khối lượng/Thể tích, Doanh thu, Trạng thái (kèm nhãn phụ trễ), Ngày yêu cầu giao.
- Bỏ cột "SL (kiện)" và "Phụ trách". Model vẫn lưu `created_by` để truy vết; hiển thị trong drawer.
- Đơn tách nhiều chuyến: biểu tượng nhỏ cạnh mã đơn. Đơn hủy: dòng mờ kèm badge.
- Bộ lọc đã lưu (slice 1): Tất cả, Chưa gán chuyến, Đang vận chuyển, Giao trễ. Bộ lọc "Đơn liên quan chuyến lỗ" làm ở slice 3.
- Phân trang **ở server**. Bộ đếm của bộ lọc tính trên **toàn bộ kết quả lọc**.
- Thao tác hàng loạt chỉ áp dụng cho **các dòng đang tick (theo ID)**. Không có "chọn tất cả qua mọi trang".
- Drawer chi tiết, thứ tự khối: thông tin đơn, "Chuyến và lãi lỗ", timeline trạng thái thật.
- Tiền hiển thị số nguyên VND, dấu chấm phân cách nghìn, hậu tố "đ". Ngày giờ định dạng dd/mm/yyyy HH:MM, múi giờ Asia/Ho_Chi_Minh.

## 4. Màn Dispatch và quy tắc gán

**Danh sách chờ điều phối** chỉ gồm đơn `confirmed` và chưa có chuyến. Đơn `draft` không xuất hiện.

**Gán đơn O vào chuyến có sẵn T.** Server kiểm tra đủ 4 điều kiện, thiếu một là từ chối kèm lý do:

1. Đơn `confirmed` và chưa thuộc chuyến nào.
2. Chuyến T chưa `closed`, `cancelled` hay `completed`.
3. Còn tải trọng: (tổng khối lượng hiện có của T + `weight_kg` của O) <= `payload_kg` của loại xe. Tổng hiện có tính cả `orders.weight_kg` (đơn gắn trực tiếp) và `order_trip_allocations.weight_kg` (phần đơn tách).
4. **Khớp tuyến:** tỉnh của điểm lấy O = tỉnh của điểm đi của tuyến T, và tỉnh của điểm giao O = tỉnh của điểm đến của tuyến T (so sánh qua `locations.province`).

**Chuyển trạng thái (chỉ làm ở server, kiểm tra và ghi trong cùng một transaction):**
- Gán thành công: đơn `confirmed` -> `assigned`.
- Bỏ gán: đơn `assigned` -> `confirmed`. Đơn `in_transit` không bỏ gán được **(chờ xác nhận)**.

**Giao diện:**
- Đường chính là nút "Gán vào chuyến đang chọn". Giao diện chỉ gợi ý nhanh (tải còn lại, trạng thái chuyến); server luôn kiểm tra lại.
- Thông báo lỗi gắn tại đúng thẻ chuyến hoặc đúng dòng đơn, không dùng toast chung.
- Thẻ chuyến hiển thị: mã chuyến và trạng thái, tuyến thật (kèm km), thanh tải trọng, dòng lãi/lỗ (xem mục 5), nhãn "Về rỗng" khi có.

**Điều kiện về xe, tài xế, hạng bằng thuộc về chuyến, kiểm tra ở form tạo/sửa chuyến, không phải lúc gán đơn:**
- Xe phải `active`; tài xế phải `active`.
- Xe và tài xế không trùng lịch với chuyến khác (khoảng thời gian kế hoạch/thực tế, có thể có đệm cấu hình được).
- Hạng bằng lái **chặn cứng**: FC cho container/đầu kéo; C hoặc FC cho xe 8 tấn và 15 tấn; xe nhỏ hơn dùng được mọi hạng. Ánh xạ này lấy theo dữ liệu mẫu, **cần đối chiếu quy định thực tế**.

## 5. Lãi/lỗ theo chuyến

- Lãi/lỗ = tổng doanh thu - tổng chi phí.
  - Doanh thu: `orders.revenue_vnd` của đơn gắn trực tiếp vào chuyến, cộng `order_trip_allocations.revenue_vnd_allocated` của phần đơn tách.
  - Chi phí: tổng `trip_costs.amount_vnd`, **kể cả khoản âm** (hoàn tiền/điều chỉnh).
- Chuyến `cancelled` không tính. Chuyến "về rỗng": doanh thu 0, chi phí cộng bình thường, chỉ thêm nhãn phụ.
- Nhãn **"tạm tính"** khi chuyến chưa `closed`, hoặc thiếu dòng chi phí của một trong ba loại `fuel`, `toll`, `driver_allowance`. Không ẩn con số, chỉ gắn nhãn. Chi phí chưa nhập đủ vẫn cộng phần đã ghi nhận.
- Hiển thị: "Doanh thu - Chi phí = Lãi/Lỗ", xanh khi lãi, đỏ khi lỗ.
- Có một dòng tổng lãi/lỗ trong ngày cho các chuyến đang hiển thị, kèm số chuyến còn "tạm tính".
- Chuyến `closed` khóa sửa chi phí/doanh thu. Khoản nhập muộn đi qua "điều chỉnh" có ghi log.
- **Tiêu chí nghiệm thu:** 8 case trong `golden_cases.json` phải thành test tự động (case 08 tính theo doanh thu phân bổ của chuyến).

## 6. Mặc định nghiệp vụ (chờ xác nhận)

- Không có bước duyệt chi phí: nhập là tính, gắn nhãn "tạm tính" tới khi chuyến đóng.
- Một vai trò người dùng; ghi log người đổi trạng thái; dùng Django Groups khi cần thêm vai trò.
- Đơn tách chuyến ở bản sau: chia theo tỷ lệ khối lượng, cho sửa tay, tổng phân bổ phải bằng doanh thu đơn (ràng buộc ở DB).

## 7. Quy tắc kỹ thuật cho giao diện

- Giao diện dùng Django templates + HTMX. Mỗi thao tác ghi là một request POST, server trả về đúng đoạn HTML của vùng thay đổi.
- Mọi request ghi gửi kèm CSRF token (đặt `hx-headers` ở thẻ `body`). Không tắt CSRF dưới bất kỳ lý do nào.
- Mọi view yêu cầu đăng nhập.
- Không dùng `|safe` hay `mark_safe` với dữ liệu người dùng.
- Xuất Excel: ô văn bản bắt đầu bằng `=`, `+`, `-`, `@` phải được vô hiệu hóa công thức.
- Giữ bảng màu và font Inter của prototype; dùng class Tailwind tương đương.

## 9. Responsive và kiểm tra giao diện

- Cỡ màn hình cần kiểm tra: 1920, 1366, 1280, 1024 và 390 px. Tại 1366 px, kiểm tra thêm Windows scaling 125% và 150%.
- Trang không được cuộn ngang. Bảng rộng đặt trong khung có cuộn ngang riêng.
- Dưới 1024 px, sidebar ẩn hoặc thu gọn. Dưới 768 px, drawer chiếm toàn bộ chiều rộng.
- Cột bảng có chiều rộng tối thiểu. Số tiền, mã đơn, ngày và badge không xuống dòng (`whitespace-nowrap`). Tên khách hàng và địa điểm có thể cắt bằng dấu ba chấm, kèm tooltip đầy đủ.
- Chip bộ lọc được phép xuống dòng nhưng không che nút khác.
- Không đặt chiều rộng cố định bằng pixel trong template, trừ khi có lý do ghi trong comment.
- Trước khi báo hoàn thành thay đổi giao diện, kiểm tra ít nhất ở 1366 px và 390 px.
- Khi báo hoàn thành một màn giao diện, đính kèm ảnh chụp ở 1920, 1366 và 390 px trong `docs/screenshots/<tên-màn>/`; đặt tên mỗi ảnh theo cỡ màn hình.
- Kiểm tra cấu trúc tự động (test HTML) là bổ sung, không thay thế kiểm tra bằng mắt.

## 8. Chưa chốt

- Có cho gán đơn vào chuyến đang `in_progress` không. Hiện theo quy tắc 2: cho phép.
- Có cho bỏ gán đơn đã `in_transit` không. Hiện: không.
- Ngưỡng "sắp trễ" 4 giờ.
- Toàn bộ các mục đánh dấu "chờ xác nhận" ở trên.

## Sidebar điều hướng

**Ngôn ngữ**
- Nhãn sidebar dùng tiếng Anh (Operations, Master data, Dashboard, Orders, Dispatch, Documents, Shipment, Import, Statement, Coming soon...). Nội dung trong trang vẫn theo ngôn ngữ đã chốt cho từng trang.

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
