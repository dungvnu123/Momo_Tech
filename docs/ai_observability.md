# Theo dõi AI và token theo ca

Các bổ sung này chỉ ghi metadata và đọc thống kê. Không thêm lần gọi model, thay prompt,
luật, kết luận AI, cơ chế retry hay schema database. Bộ đánh giá chất lượng AI giữ nguyên.

## Xem trên giao diện

Trong màn **Điều tra & xác minh**, mở thẻ **Công việc AI → Mức sử dụng AI**. Có thể xem:

- Token đầu vào, đầu ra, tổng và cache; số lần thiếu usage được ghi rõ.
- Số lượt gọi HTTP, retry, lỗi, thời gian p50/p95 của từng lượt HTTP.
- Thống kê theo ca điều tra, sự kiện nền, hội thoại hoặc request; lọc theo thời gian,
  chức năng và ID chính xác. Mở một nhóm để xem từng lượt gọi, có phân trang.
- Hàng đợi hiện tại: chờ, đang chạy, retry, thất bại, lease hết hạn và tuổi việc chờ.

Làm mới, lọc và mở chi tiết chỉ gọi API **GET**, không gọi model và không tiêu token AI.
Nút retry công việc cũ vẫn là thao tác riêng. Giao diện chỉ đọc số liệu khi mở thẻ hoặc
bấm làm mới, không tự gọi AI để tạo thống kê. Trong chế độ bảo vệ bằng mật khẩu,
usage chỉ dành cho tài khoản nhân viên đang đăng nhập, kể cả vai trò chỉ xem;
phiên chat khách hàng hoặc mật khẩu dùng chung không đủ quyền xem metadata này.

Hai endpoint mới là `GET /api/ai/observability/usage` và
`GET /api/ai/observability/calls`. Phân trang cố định cửa sổ thời gian và biên dữ liệu;
nếu lịch sử đã bị loại khỏi bộ nhớ, tải lại từ đầu để lấy thống kê hiện tại.

## Lưu lịch sử có giới hạn

Ứng dụng giữ tối đa **10.000 lượt gọi gần nhất trong RAM**. Khi chạy trực tiếp,
`AI_USAGE_LOG_PATH` để trống thì lịch sử mất sau khi khởi động lại. Muốn giữ lịch sử,
đặt biến này thành đường dẫn JSONL mà user chạy ứng dụng có quyền ghi.

Docker Compose đã đặt đường dẫn `/app/observability-data/llm-usage.jsonl` trên volume
riêng `ai_usage`. File xoay ở **5 MiB**, giữ **3 bản cũ** ngoài file hiện tại
(tối đa khoảng **20 MiB**). Khởi động lại sẽ nạp tối đa 10.000 bản ghi gần nhất còn
trong các file này. Mỗi tiến trình ứng dụng phải có đường dẫn riêng; cấu hình Compose
hiện tại chạy một tiến trình. Không cho nhiều worker cùng ghi vào một file.

Writer chạy nền với queue có giới hạn, không chờ ghi đĩa trong luồng gọi AI. Nếu
queue đầy hoặc đĩa lỗi, ứng dụng vẫn giữ bản ghi trong RAM và hiển thị tình trạng
lưu trữ suy giảm cùng số bản ghi chưa lưu được. Tắt đột ngột có thể mất phần đang
chờ ghi; đây là thống kê vận hành, không phải sổ đối soát hóa đơn.

Màn hình chỉ tính trên dữ liệu **đã thu thập và còn lưu** trong khoảng thời gian
đã chọn, không tự nhập log stdout cũ hay truy vấn lịch sử từ nhà cung cấp. Thiếu
usage được đánh dấu chưa biết, không biến thành 0. Chưa có bản ghi thì hiện trạng
thái trống; không gọi AI để tạo dữ liệu mẫu. Nội dung lưu chỉ gồm metadata cho phép,
không có prompt, chat, ảnh, tham số tool hoặc API key.

## Liên kết log

Mỗi dòng `llm_usage` có thời điểm UTC, model, chức năng, số token, cache, mã HTTP,
số lần thử và thời gian của một HTTP attempt. Các ID được thêm theo phạm vi đang xử lý:

| ID | Ý nghĩa |
|---|---|
| `request_id` | Yêu cầu HTTP; khớp header `X-Request-ID` và access log |
| `run_id`, `alert_id` | Phiên điều tra do nhân viên khởi chạy và cảnh báo tương ứng |
| `event_id` | Công việc được realtime worker nhận từ `ai_events` |
| `conversation_id`, `chat_request_id` | Hội thoại và lượt gửi tin của khách |

Các ID nằm trong context riêng của từng tác vụ, không được gửi vào prompt. Log không
ghi nội dung tin, ảnh, tham số tool, mật khẩu hay API key. Lỗi ở bộ ghi log không làm
thay đổi kết quả model hoặc kích hoạt thêm retry. Log cũ thiếu ID vẫn đọc được, nhưng
không thể tự phục dựng liên kết với một ca.

## Đọc thống kê token

CLI chỉ đọc file/stdin, không kết nối AI hoặc database:

```powershell
python -m app.observability --logs app.log --group-by run_id
```

Đọc log từ container đang chạy, giới hạn 5.000 dòng:

```powershell
docker compose logs --no-color --tail 5000 app | docker compose exec -T app python -m app.observability --logs stdin
```

Mặc định nhóm theo ID có sẵn, ưu tiên `run_id`, `event_id`, `conversation_id`, rồi
`request_id`, `alert_id`, `chat_request_id`. Dùng `--group-by` để gộp theo đúng ID cần
xem. Ví dụ `--group-by event_id` cho việc nền hoặc `--group-by chat_request_id` cho một
lượt chat. Những dòng không có ID phù hợp nằm trong nhóm không xác định.

Kết quả có tổng số HTTP attempts, retry, lỗi, các bộ đếm theo model/chức năng và token.
Các trường cache là token cache do nhà cung cấp báo, không phải số lần dùng cache nội bộ.
Mỗi trường token gồm `known_sum` (phần đã biết), `unknown_attempts` (số lần thiếu usage)
và `total`. Nếu còn usage chưa biết, `total=null`; không coi lỗi 503/timeout là 0 token.
Thời gian thống kê là thời gian từng HTTP attempt, gồm cả lỗi và retry, không phải thời
gian hoàn thành toàn bộ vụ việc. Báo cáo không tự quy đổi ra tiền.

Phạm vi báo cáo phụ thuộc file hoặc đoạn log đầu vào. Log bị xoay/xóa sẽ làm thiếu mẫu;
đưa cùng một dòng vào hai lần sẽ bị đếm hai lần. Không dùng số liệu này thay hóa đơn
nhà cung cấp hoặc số đo độ chính xác AI.

## Theo dõi hàng đợi

`GET /api/ai/realtime/summary` giữ nguyên cơ chế đăng nhập và hai trường cũ `counts`,
`oldest_pending_seconds`; bổ sung:

- `running_count`: việc đang chạy.
- `expired_lease_count`: việc đang chạy nhưng lease đã hết hạn.
- `retrying_count`, `failed_count`: việc đang chờ retry hoặc đã thất bại.
- `error_counts`: số việc hiện có theo mã lỗi được lưu.

Đây là trạng thái hiện tại của hàng đợi, không phải tổng lịch sử mọi lần retry. Tuổi việc
chờ tính từ `created_at` của sự kiện, không phải thời điểm lần retry bắt đầu. Endpoint
chỉ thực hiện SELECT; không nhận việc, gia hạn lease, retry hay gọi model.
