# Kiểm tra lời khuyên khi Lá chắn phải dùng luật dự phòng

Ngày 03/12/2026, đội phát lại ngoại tuyến 30 tin mô phỏng đã dùng để sửa sản phẩm. Tệp [đầu ra DeepSeek đã lưu](results.json) ghi nhận 27 phản hồi AI hợp lệ và ba lỗi `AIOutputError` ở phiên bản `d8a8801`. Lần kiểm tra này dùng chính văn bản và nhãn của lượt đó. Số lượt gọi model mới bằng 0.

## Ba tin từng gặp lỗi AI

| Tin | Luật cũ | Luật sau sửa | Lời khuyên sau sửa |
|---|---|---|---|
| FROZEN-010 | an toàn | đáng ngờ | Dừng nạp thêm. Nếu đã trả tiền, hãy giữ biên lai và liên hệ ngân hàng hoặc ví qua kênh chính thức. |
| FROZEN-018 | an toàn | đáng ngờ | Dừng gửi thêm tiền. Giữ biên lai và tin nhắn, liên hệ ngân hàng hoặc ví điện tử qua kênh chính thức để báo sự việc và yêu cầu hỗ trợ tra soát giao dịch. |
| FROZEN-028 | lừa đảo | lừa đảo | Không chuyển tiền. Thanh toán chỉ trong ứng dụng F1 Vay. Nếu đã chuyển, liên hệ ngân hàng để yêu cầu hỗ trợ tra soát. |

## Đối chiếu đủ 30 ca

Ở hai cột luật, giả lập `AIOutputError` ở tất cả 30 tin để kiểm tra nhánh `analyze_with_fallback`. Mốc cũ dùng kết quả luật lưu trong tệp gốc. Ở hai cột phối hợp, giữ nguyên 27 phản hồi AI và dùng kết quả luật tương ứng cho ba tin từng gặp lỗi. Phép kiểm tra dừng ở bước trả kết quả phân tích, trước khi bổ sung lịch sử tin báo theo dữ liệu của từng hệ thống.

| Chỉ tiêu | Luật cũ | Luật sau sửa | Phối hợp với luật cũ | Phối hợp với luật sau sửa |
|---|---:|---:|---:|---:|
| Tin lừa được cảnh báo | 8/10 | 9/10 | 9/10 | 10/10 |
| Tin hợp lệ bị cảnh báo nhầm | 3/10 | 3/10 | 0/10 | 0/10 |
| Lời kể được nhận diện là của nạn nhân | 3/10 | 4/10 | 10/10 | 10/10 |
| Lời kể nạn nhân nhận mã `safe` | 5/10 | 2/10 | 1/10 | 0/10 |
| Đầu ra vừa đánh dấu nạn nhân vừa trả mã `safe` | 2/30 | 0/30 | 1/30 | 0/30 |
| Giữ đúng số ở mục chờ xác minh | 13/13 | 13/13 | 13/13 | 13/13 |

Khi chỉ dùng luật, 4 tin (FROZEN-009, FROZEN-010, FROZEN-015, FROZEN-018) đổi nhãn sau sửa. Nhóm tin hợp lệ có 3 tin (FROZEN-005, FROZEN-011, FROZEN-026) bị cảnh báo nhầm trước sửa và 3 tin (FROZEN-005, FROZEN-011, FROZEN-026) sau sửa. Trong nhóm tin lừa và lời kể nạn nhân, còn 3 tin (FROZEN-001, FROZEN-006, FROZEN-027) nhận mã `safe` khi chỉ dùng luật. Trên giao diện mới, kết quả dự phòng `safe` có độ tin cậy dưới 0,5 hoặc thiếu độ tin cậy được hiển thị là “Chưa thấy dấu hiệu rõ”.

Tỷ lệ phản hồi AI của lần gọi thật vẫn là 27/30. Các con số phối hợp mô tả việc dùng lại kết quả đã biết trên bộ mô phỏng này. Chúng chưa đo được độ ổn định của DeepSeek ở lần gọi tiếp theo, độ chính xác trên tin mới hay tác động thực tế đến người dùng.

Sau khi cài các thư viện của dự án, chạy `python -m unittest tests.test_shield_fallback_advice` từ thư mục gốc để kiểm tra lại ba ca AI lỗi, lời khuyên ở ví khách và các mẫu đối chứng. Lệnh này chạy ngoại tuyến.
