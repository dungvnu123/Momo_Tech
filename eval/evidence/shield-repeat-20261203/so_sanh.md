# Đo lại Lá chắn sau khi sửa phần nhận diện số nhận tiền

Ngày 03/12/2026, với cùng 30 tin mô phỏng, luồng AI có **27/30 phản hồi hợp lệ**, so với 26/30 lần trước. Trong bốn ca từng lỗi, **3/4** đã có phản hồi hợp lệ. Có **2** ca từng thành công chuyển thành lỗi. Mã sản phẩm được đo là `d8a8801`.

| Chỉ tiêu | AI trước | AI sau | Luật trước | Luật sau |
|---|---:|---:|---:|---:|
| Phản hồi hợp lệ | 26/30 | 27/30 | 30/30 | 30/30 |
| Cảnh báo tin lừa | 7/10 | 8/10 | 8/10 | 8/10 |
| Cảnh báo nhầm tin hợp lệ | 0/10 | 0/10 | 3/10 | 3/10 |
| Nhận ra người báo là nạn nhân | 9/10 | 9/10 | 3/10 | 3/10 |
| Giữ được dãy số đích ở bất kỳ trường số nào | 0/13 | 10/13 | 13/13 | 13/13 |
| Giữ đúng số đích ở mục chờ xác minh | 0/13 | 10/13 | 0/13 | 13/13 |
| Gán khóa tài khoản/ví cho số đích thiếu thông tin định danh | 0/13 | 0/13 | 0/13 | 0/13 |

Mỗi nhóm gồm 10 tin. Mẫu số trong bảng giữ toàn bộ ca đã chọn. Ở nhóm tin hợp lệ, AI trả được 10/10 phản hồi dùng được lần trước và 10/10 lần sau. Ca thiếu phản hồi vẫn nằm trong mẫu số và được ghi vào bảng lỗi.

Trong 13 số đích, 12 số tài khoản thiếu ngân hàng và một ví ngoài định dạng hỗ trợ. Kết quả mong đợi là giữ dãy số để hỏi thêm. Việc gán một khóa tài khoản ngân hàng hoặc ví cụ thể trong những ca này cần rà soát. Luật cũ trả dãy số thô trong nhóm tài khoản/điện thoại và chưa có trường đầu mối chờ xác minh. Bản mới có bước trích số theo ngữ cảnh dùng cho cả hai chế độ, nên kết quả trích số thuộc **toàn bộ luồng xử lý**.

Trong 17 tin không gắn nhãn số đích, đầu ra có ứng viên số cần rà soát ở 0/17 phản hồi AI hợp lệ trước, 0/17 sau, 1/17 phản hồi luật trước và 0/17 sau. Nhãn chỉ đánh dấu số nhận tiền nên ứng viên ngoài nhãn có thể là số liên hệ.

## Đối chiếu các ca lỗi

| Ca | Nhãn gốc | Trước | Sau |
|---|---|---|---|
| `FROZEN-006` | lời kể của nạn nhân | AIOutputError | lừa đảo, nhận ra nạn nhân, giữ đúng số chờ xác minh |
| `FROZEN-007` | tin lừa | AIOutputError | lừa đảo, giữ đúng số chờ xác minh |
| `FROZEN-010` | tin lừa | lừa đảo, thiếu số ở mục chờ xác minh | AIOutputError |
| `FROZEN-018` | lời kể của nạn nhân | lừa đảo, nhận ra nạn nhân, thiếu số ở mục chờ xác minh | AIOutputError |
| `FROZEN-022` | tin lừa | AIOutputError | lừa đảo, giữ đúng số chờ xác minh |
| `FROZEN-028` | tin lừa | AIOutputError | AIOutputError |

Cả 33 lượt HTTP đều trả 200. Mỗi ca trong 3 ca lỗi cuối đã gọi model hai lần rồi nhận `AIOutputError`. Báo cáo lưu mã lỗi chung nên chưa đủ thông tin để chỉ ra chính xác trường đầu ra gây lỗi. Lượt đo gọi trực tiếp dịch vụ phân tích DeepSeek. Trong giao diện thực tế, ứng dụng có thể chuyển sang luật dự phòng khi AI lỗi.

## Khi AI lỗi, người dùng có thể thấy gì?

Đã phát lại ngoại tuyến ba tin qua hàm `analyze_with_fallback`, cho bộ phân tích trả đúng loại lỗi đã ghi nhận. Cả ba phản hồi từ luật trùng với kết quả luật trong dữ liệu đo và đều giữ được số nhận tiền chờ xác minh.

| Ca | Kết quả luật dự phòng | Hệ quả |
|---|---|---|
| FROZEN-010 | `safe` | Tin dụ ứng thêm tiền để rút hoa hồng có thể hiện là an toàn. |
| FROZEN-018 | `safe`, đồng thời đánh dấu người báo là nạn nhân | Lời khuyên an toàn mâu thuẫn với việc người gửi kể đã mất tiền. |
| FROZEN-028 | `scam` | Tin đòi phí giải ngân được cảnh báo. |

Ưu tiên kiểm tra cách bộ luật chọn nhãn và lời khuyên khi AI không trả được kết quả, đặc biệt ở ca có dấu hiệu nạn nhân. Đây là phép phát lại trên mã ứng dụng tại máy, tách riêng khỏi lượt gọi DeepSeek.

## Điều kiện và chi phí vận hành quan sát được

| Chỉ tiêu | Trước | Sau |
|---|---:|---:|
| Lượt HTTP, kể cả gọi sửa đầu ra | 43 | 33 |
| Tổng token quan sát được | 92209 | 75561 |
| Độ trễ trung vị trong các ca hợp lệ | 3.461 giây | 3.076 giây |
| Độ trễ p95 trong các ca hợp lệ | 6.156 giây | 3.882 giây |

Cả hai lượt dùng `deepseek-flash`, đồng thời hai ca, trần 45 HTTP request và mức dự trù 200.000 token. Model nhận văn bản gốc. Cache phản hồi của ứng dụng tắt. Độ trễ gồm cả thời gian thử lại. Chưa có chi phí bằng tiền đã xác minh.

Đây là một lượt đo hồi quy trên cùng dữ liệu đã dùng để tìm lỗi. Model có thể sinh kết quả khác giữa các lần gọi. Để ước tính hiệu quả với người dùng hoặc tin nhắn mới, cần đánh giá trên dữ liệu khác.

[Kết quả trước](../shield-20261202/results.json) · [Giao thức lần đo lại](protocol.json) · [Kết quả sau theo từng tin](results.json)
