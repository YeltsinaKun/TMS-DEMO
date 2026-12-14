# Spec bảng kê giao hàng

## Nguyên tắc
- Bảng kê tính theo từng sheet nguồn. Một sheet ra một bảng kê.
- Logic khớp với file Excel `BANG_KE_TU_DONG.xlsx` mà đội đang dùng.

## Cách tính cho mỗi Shipment
| Cột | Cách tính |
|---|---|
| Truck | Phần trước dấu `_` của cột Truck. Không lặp lại khi cùng xe với dòng trên |
| SHIPMENT | Mã shipment, sắp xếp tăng dần hoặc giảm dần theo lựa chọn (mặc định tăng dần) |
| HÓA ĐƠN | Số `Delivery` duy nhất trong các dòng không phải mã 514 |
| KÉT NHỰA | Tổng PC của mã 1030HDC |
| PALLET | Tổng PC của mã 514 |
| CO2 | Tổng PC của mã 0720F |
| KHÁCH HÀNG | Tên khách duy nhất trong các dòng không phải mã 514, nối bằng `, ` |

- Ô bằng 0 hiển thị trống.
- Mã 514 là pallet trả hàng, không tính vào số HĐ.

## Nhãn tuyến (B3)
- Mục tiêu: nhãn lấy theo tên sheet nguồn (`HCM` hoặc `MK`).
- Trạng thái hiện tại: code ghi cứng `HCM`. **Chưa sửa**, chờ quyết định.

## Ngày
- Ngày trên bảng kê định dạng `NGÀY: dd/mm/yyyy`, lấy từ ngày xuất.

## Xuất file
- Xuất nhiều sheet thành một workbook, mỗi sheet một bảng kê, theo đúng thứ tự sheet nguồn.
- Xuất một sheet thì ra một workbook.
