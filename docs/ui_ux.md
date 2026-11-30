# Thiết kế giao diện Thiên La

## Mục tiêu và phạm vi

Bàn điều hành cho nhân viên rủi ro: tìm cảnh báo, hiểu bằng chứng, xem nhận định
Agent và lưu xác minh. Đồng bộ nhận diện với app ví F1 Vay; giữ nguyên API và
nghiệp vụ. Phân biệt dữ liệu mô phỏng, nhận định AI và kết quả con người xác minh.

## Cấu trúc màn hình

- Menu trái: Tổng quan, Lá chắn, Chuyển tiền, Điều tra & xác minh, Kho chỉ báo.
  Hướng dẫn, luồng nghiệp vụ và app khách nằm trong nhóm liên kết riêng.
- Thanh đầu trang: vị trí hiện tại, tìm mã hồ sơ, trạng thái AI, tài khoản nhân viên.
- Tổng quan: phạm vi dữ liệu thực tế từ API, quy trình sàng lọc, kết quả đối chiếu
  trên tập mô phỏng và thời gian phát hiện. Không đặt số liệu minh họa vào KPI.
- Điều tra: bộ lọc, danh sách cảnh báo, graph quan hệ, nhận định có nguồn và khu
  xác minh. Phân bố thời gian và mô phỏng được thu gọn để ưu tiên công việc chính.
- Lá chắn, chuyển tiền và kho chỉ báo: cột nhập/chọn bên trái, kết quả bên phải;
  trạng thái chưa chọn, đang xử lý, lỗi và kết quả hoàn thành phải khác nhau.
- Ví khách: bố cục điện thoại trên desktop, toàn chiều rộng trên mobile; giữ
  form chuyển tiền, số dư, khoản vay và thông báo dễ đọc.

## Hệ thống hình ảnh

| Thành phần | Quy tắc |
|---|---|
| Nền | Xám sáng `#f5f6fa`, vùng nội dung trắng |
| Menu | Xanh than `#182235`, chữ sáng, mục đang chọn có nền riêng |
| Thương hiệu | Hồng `#a50064`, dùng cho thao tác chính và điểm nhấn |
| Chữ | Be Vietnam Pro, nền tảng 14 px; tiêu đề trang 26–30 px |
| Khoảng cách | Thang 4, 8, 12, 16, 24, 32 px |
| Khối nội dung | Viền mảnh, bo 12–16 px, bóng nhẹ |
| Nút / trường nhập | Cao tối thiểu 40–44 px, có focus rõ, trạng thái disabled |
| Khẩn / cần xem xét / đã xác minh | Đỏ / hổ phách / xanh lá, luôn kèm chữ |
| Chưa xác minh / chưa có dữ liệu | Nhãn trung tính, không diễn giải thành an toàn |

## Tương tác và định dạng

1. Nhân viên đăng nhập bằng tài khoản và mật khẩu. Hộp mật khẩu đội rủi ro có
   đường dẫn chuyển sang đăng nhập nhân viên, giải thích rõ mục đích của mỗi cách.
2. Tìm kiếm chung đưa mã vào bộ lọc hàng đợi; các nút điều hướng mở đúng màn hiện có.
3. Nguồn bằng chứng hiển thị các trường có nhãn, không đổ JSON. Giữ mã bản ghi,
   thời điểm dữ liệu và giới hạn để đối chiếu.
4. Số tiền: `5.000.000 ₫`; số lượng: `200.000`; thời gian Việt Nam 24 giờ;
   giá trị thiếu: `—` hoặc “Chưa có dữ liệu”. Không biến null thành số 0.
5. Màn hình hẹp: menu mở bằng nút, các cột xếp dọc, bảng cuộn trong khung, các
   thao tác chính vẫn truy cập được. Không cho toàn trang tràn ngang.
6. Bàn phím: focus nhìn rõ, menu hỗ trợ phím mũi tên, dialog có tiêu đề và nút
   đóng; hỗ trợ giảm chuyển động. Nhãn form không chỉ dựa vào placeholder.

## Tổ chức triển khai và nghiệm thu

`web/styles/` chia token, nền tảng, bố cục, thành phần và từng màn; `web/js/ui/`
giữ định dạng và tương tác vỏ ứng dụng. Các module nghiệp vụ tiếp tục ở thư mục
hiện tại. `web/vi/styles/` giữ bố cục và thành phần riêng của ví, dùng chung token
và bộ định dạng. Icon SVG đặt tại `web/assets/icons.svg`, không thêm thư viện giao diện.

Kiểm tra trên Edge ở desktop và mobile: điều hướng, đăng nhập hai cách, mở bằng
chứng, lưu review, tìm hồ sơ, trạng thái trống và cuộn bảng. Dùng dữ liệu local;
các phép kiểm tra giao diện không gọi DeepSeek hoặc tạo giao dịch thật.

## Chuẩn hóa mã giao diện

Không thêm bước build Node. Các công cụ định dạng cũng chạy bằng uv; cấu hình
thụt dòng trong `.editorconfig`, cấu hình HTML trong `pyproject.toml`.

```powershell
uv tool run djlint web/index.html web/vi/index.html --reformat
uv tool run --from cssbeautifier css-beautify -r -s 2 -n web/styles/components.css
uv tool run --from jsbeautifier js-beautify -r -s 2 -n web/js/ui/shell.js
```

## Cache khi triển khai

Docker tự gắn `?v=<hash nội dung>` vào URL CSS/JS/SVG và các CSS import khi build.
HTML mới vì vậy không dùng nhầm file giao diện cũ đang được Cloudflare hoặc trình
duyệt giữ cache. Một thay đổi ở CSS con cũng cập nhật phiên bản URL trên HTML.
Không cần bật bỏ qua cache cho API hoặc thay đổi cấu hình đăng nhập.

Nếu triển khai bằng uv trực tiếp, có thể chạy `uv run python -m app.backend.web.assets`
trong bản sao triển khai trước khi khởi động app. Không cần chạy lệnh này khi sửa
giao diện local hoặc build Docker; không commit các URL đã gắn hash từ bản deploy.
