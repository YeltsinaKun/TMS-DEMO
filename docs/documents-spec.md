# Spec tổng: app Documents (chứng từ kho vận)

Đây là nguồn sự thật cho app Documents. Các spec chi tiết nằm trong cùng thư mục `docs/`. Nếu mâu thuẫn với tài liệu cũ, file này và file chi tiết thắng.

## Phạm vi hiện tại
- Chỉ làm app Documents: import file đơn, tô màu PO/BB, bảng kê theo sheet, và checklist thủ công.
- Đăng nhập và đăng xuất. Mọi trang yêu cầu đăng nhập.
- Ngoài phạm vi: Orders, Dispatch, lãi/lỗ, Dashboard, Vehicles, Drivers, Customers, Reports. Các tài liệu cũ nằm trong `docs/deferred/`, không đọc và không sửa nếu không được yêu cầu.

## Luồng xử lý
1. Nhận file đơn thô từ điều phối (upload thủ công).
2. Tô màu PO/BB theo quy tắc trong `documents-po-bb-spec.md`. Xuất file đã tô màu.
3. Phân tuyến HCM/MK: hiện làm thủ công, tách thành hai sheet `HCM` và `MK`. Tự động hóa để sau (chưa có spec).
4. Import file hai sheet theo `documents-import-spec.md`.
5. Lập bảng kê theo từng sheet theo `documents-statement-spec.md`.
6. Hiển thị checklist thủ công theo `documents-manual-checklist.md`.

## Trạng thái
| Bước | Trạng thái |
|---|---|
| Import (bỏ Total, alias cột, nhiều sheet) | Đã có |
| Bảng kê theo sheet | Đã có, trừ nhãn B3 |
| Tô màu PO/BB | Chưa làm, đã có spec |
| Phân tuyến tự động | Hoãn |
| Checklist thủ công | Chưa làm |

## Quy tắc chung
- Các mục đánh dấu **(chờ xác nhận)** dùng mặc định trong spec và ghi rõ trong phần tóm tắt.
- Dữ liệu đầu vào lấy từ file upload, không dùng dữ liệu mẫu trong code.
- Thông tin đăng nhập cổng e-invoice và AEON không đưa vào repo.
- Mọi thao tác ghi có CSRF token.
