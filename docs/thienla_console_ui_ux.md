# Thiên La — thiết kế bàn điều hành, phiên bản 2

## Mục tiêu

Nhân viên cần nhìn thấy ưu tiên, chọn cảnh báo, đối chiếu nguồn và lưu xác minh
nhanh. Giao diện nhấn vào công việc điều tra. Giữ màu hồng thương hiệu, menu xanh
than, nền xám sáng; tăng cỡ chữ và phân cấp thông tin để đọc được các nội dung dài.

## Tổng quan

- KPI từ dữ liệu backend, trình bày theo quy trình xử lý; có nhãn tập mô phỏng.
- Khối điều hướng công việc ngắn: mở hàng đợi hoặc kiểm tra tin báo.
- Các nhóm phát hiện nhanh lấy từ số liệu đánh giá, không dựng biểu đồ hoặc số tăng trưởng giả.
- Hiệu quả sàng lọc thể hiện cả kết quả khớp và gắn nhầm; nhấn mạnh nhận định chưa xác minh.
- Bảng thời gian có nhóm, thời điểm và thời lượng rõ ràng, hỗ trợ cuộn trong khung.

## Điều tra và xác minh

Desktop: bộ lọc phía trên, danh sách cảnh báo bên trái, vùng làm việc bên phải.
Kết quả chờ xác minh hiển thị trong khối gọn phía trên. Vùng làm việc có 4 tab:

| Tab | Nội dung |
|---|---|
| Quan hệ | Graph, chú giải và lịch sử cảnh báo |
| Nhận định AI | Kết luận theo cụm/hồ sơ/giao dịch, giới hạn, nguồn đối chiếu |
| Xác minh | Chọn phiên bản, bằng chứng, ý kiến nhân viên, trạng thái vụ việc |
| Nhật ký | Các lần truy xuất và kết quả tool của phiên điều tra |

Chọn kết quả trong danh sách xác minh mở đúng tab Xác minh; bấm chạy điều tra mở
Nhật ký; khi có kết quả mới mở Nhận định AI. Graph được resize khi quay lại tab.
Trên mobile, các vùng xếp dọc và có nút đi thẳng tới cảnh báo đang chọn.

## Thành phần và ngôn ngữ

- Tiêu đề trang 28 px; nội dung điều tra 13–14 px; nhãn phụ 11–12 px.
- Card viền nhẹ, bo 14 px; trường nhập/nút có chiều cao rõ và focus bàn phím.
- Đỏ: khẩn; hổ phách: cần kiểm tra; xanh: trạng thái đã được xác nhận từ nguồn;
  màu tím/hồng dùng cho thao tác và nhận định AI, không đồng nghĩa kết luận đúng.
- Bản mẫu luật, kết quả Agent và xác minh nhân viên được ghi tên rõ.
- Không hiển thị JSON thô. Số tiền/ngày giờ dùng bộ định dạng hiện tại.
- Tab có `aria-selected`, phím mũi tên/Home/End, trạng thái trống và lỗi có chỉ dẫn.

## Phạm vi triển khai

Chỉnh `web/index.html`, các module giao diện đội rủi ro và CSS tương ứng. Giữ API
nghiệp vụ hiện tại; không thay giao diện FinVay. Kiểm tra local bằng phản hồi mô
phỏng cho các thao tác AI; không gửi dữ liệu tới domain hoặc DeepSeek khi kiểm tra UI.
