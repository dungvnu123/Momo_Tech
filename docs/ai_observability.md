# Theo dõi AI và token theo ca

Các bổ sung này chỉ ghi metadata và đọc thống kê. Không thêm lần gọi model, thay prompt,
luật, kết luận AI, cơ chế retry hay schema database. Bộ đánh giá chất lượng AI giữ nguyên.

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
