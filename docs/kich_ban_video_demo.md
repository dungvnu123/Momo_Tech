# Kịch bản video demo Thiên La

Bản quay ngày 02/12/2026 dài **2 phút 11,52 giây**, MP4 1440×900, có phụ đề tiếng Việt, không có tiếng. Ghi thao tác thật trên `https://thienlamomo.click`. Dữ liệu hồ sơ và dòng tiền đều mô phỏng.

## Nội dung bản quay

| Thời gian xấp xỉ | Màn hình | Điểm cần nói |
|---|---|---|
| 0:00–0:15 | Giới thiệu | Thiên La hỗ trợ đội rủi ro nối tin báo với hồ sơ và quan hệ có nguồn |
| 0:15–0:34 | Lá chắn | Một tin mẫu được phân tích trực tiếp bằng DeepSeek; đây là ca demo, không phải bộ kiểm thử độc lập |
| 0:34–0:51 | C00013, đồ thị và hồ sơ | Cảnh báo có sẵn bằng luật; mở hồ sơ và nguồn giao dịch, chưa gọi điều tra AI mới |
| 0:51–1:06 | C00008, kiểm tra giả thuyết | Chọn Chung IP, so sánh trước/sau; kết quả mong manh chưa có nghĩa là vô hại |
| 1:06–1:33 | Gọi AI đánh giá lại khi bỏ IP | Giữ nguyên thời gian chờ thật; phần thử dùng một phiên riêng |
| 1:33–2:11 | Kết quả AI và nguồn | Xem vai trò trước/sau và bằng chứng còn lại; nhân viên cần đối chiếu trước khi xử lý |

Video có đúng một lần phân tích Lá chắn và một phiên đánh giá lại bằng AI, đều hoàn tất bằng DeepSeek. Không gửi báo lừa đảo, lưu xác minh hoặc chuyển tiền. Không tua nhanh hay cắt đoạn giữa; cuối video giữ khung thêm 12 giây để đọc. Metadata ghi riêng các thời điểm và kết quả quan sát.

## Cách trình bày kết quả đo

Dùng [lượt đo ngày 03/12](../eval/evidence/shield-rules-ai-20261203/ket_qua.md) khi thuyết trình: trên 169 tin mô phỏng (có bộ do thành viên khác viết độc lập), DeepSeek cảnh báo **61/62 tin lừa** (cùng luật dự phòng 62/62), nhận ra **42/43 nạn nhân** (cờ nạn nhân đúng 42/47) và **báo nhầm 0/64** tin hợp lệ; phản hồi hợp lệ 168/169, khoảng 2.500 token và 3 giây mỗi tin. Trên bộ độc lập, lần chấm đầu: AI 10/10 tin lừa, luật cũ 1/10. Luật dự phòng chỉ là lưới an toàn: với cách gõ chưa gặp còn khoảng 80% tin lừa, 60–70% nạn nhân. Không gọi các tỷ lệ này là độ chính xác trên người dùng thật. Số cũ của lượt 02/12 xem [bộ minh chứng](minh_chung_hackathon_20261202.md).

Phần bỏ IP là kiểm tra độ nhạy khi loại một loại quan hệ, AI giải thích các bằng chứng còn lại. Chưa có phép đo riêng về chất lượng phần này, chưa phải suy luận nhân quả hoặc điều tra lại đầy đủ từng nhóm sau tách.

## Quay lại khi cần

Recorder ở [tests/record_hackathon_demo.py](../tests/record_hackathon_demo.py). Cần Playwright, Edge và ffmpeg. Tài khoản được đọc lúc chạy từ HDSD riêng; không đưa mật khẩu vào lệnh hoặc commit tài liệu đã điền tài khoản.

```bash
uv run python tests/record_hackathon_demo.py --credentials-html <HDSD-rieng.html> --ffmpeg <ffmpeg.exe> --record
```

Lệnh `--record` gọi dịch vụ AI và tạo một phiên thử; chạy lại có thể có kết quả và thời lượng khác. Mặc định không có `--record` chỉ đăng nhập và đọc trạng thái. Không cần chạy `build.py` trên website để quay; lệnh đó xóa và dựng lại dữ liệu.

## Gói nộp

- Slide: PDF không quá 10 trang; bộ minh chứng hiện tại có 7 trang.
- Video: MP4 không quá 3 phút. Nếu dùng Drive, chia sẻ tệp cho người có liên kết và kiểm tra bằng cửa sổ ẩn danh.
- HDSD: một trang A4, dưới 1 MB theo giới hạn tải lên; chứa tài khoản thử nên để riêng khỏi source.
- Mã nguồn: ZIP từ commit đã kiểm tra, có README và kết quả đánh giá; không chứa `.env`, dữ liệu vận hành hoặc thông tin đăng nhập.

```bash
git archive --format=zip -o Thien_La_source.zip HEAD
```
