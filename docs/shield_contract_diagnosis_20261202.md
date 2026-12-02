# Chẩn đoán hợp đồng chỉ báo — lượt đo đóng băng 02/12/2026

Đây là kiểm tra ngoại tuyến sau lượt đo, không sửa prompt, luật, corpus hoặc kết quả gốc và không gọi thêm API model.
Corpus gồm 30 tin tổng hợp do agent khác tạo, rà nhãn trước khi chạy; không phải dữ liệu khách thật hay xác minh độc lập bởi con người.
SHA-256 corpus đã khóa: `98f6cd993fdfd74ad3dc8ef042235dac4e49a204b6b3eb61f27209ab3fa9b5c0`.

## Quan sát từ kết quả gốc

- [results.json](../eval/evidence/shield-20261202/results.json): AI có 26/30 phản hồi hợp lệ, bốn ca `AIOutputError`: 006, 007, 022, 028.
- Trích tài khoản đích: AI 0/13, luật 13/13. Cả 13 ca có tài khoản đích đều cần hai lượt gọi model; tổng lượt đo là 43 HTTP attempts.
- Trong chín ca có tài khoản đích và hoàn thành, cả `ai.analysis.indicators` (đầu ra có kiểu) lẫn danh sách đã chuyển đổi đều rỗng.
  Bốn ca lỗi có `ai=null`, không có đầu ra có kiểu để kiểm tra.

## Không phải lỗi làm mất số khi ghi kết quả

`app/backend/knowledge/reports.py:4` chuyển từng chỉ báo đã được chấp nhận sang nhóm tài khoản/điện thoại/URL;
đồng thời giữ nguyên `result.model_dump()` trong `analysis`. Hàm không lọc bỏ một chỉ báo hợp lệ.
`eval/shield_common.py` đọc các nhóm số đó để chấm và giữ đủ 13 ca trong mẫu số, kể cả bốn ca lỗi.
Kiểm tra ngoại tuyến tái tạo `ReportAnalysis` từ phần `analysis` đã lưu cho ra đúng các danh sách rỗng hiện có.

## Khoảng trống trong phiên bản được đo ngày 02/12/2026

12 đích trong corpus là số tài khoản không nêu ngân hàng; một đích là số ví Đom Đóm hư cấu, gồm 12 chữ số.
Chúng có ý nghĩa là đích nhận tiền trong câu. Tại thời điểm đo, các loại chỉ báo sau đòi hỏi thêm thông tin.

1. `bank` được khai báo tùy chọn trong `app/ai/shield/schemas.py:8`, nhưng khi chuẩn hóa `bank_account`,
   `app/graph/normalize.py:24` lại yêu cầu ngân hàng không rỗng.
2. Nếu tự điền ngân hàng, `app/ai/shield/indicators.py:58` còn yêu cầu tên/mã đó xuất hiện trong tin nguồn.
   Không được bịa ngân hàng để làm đầu ra hợp lệ.
3. Loại `phone` và `wallet` dùng số điện thoại Việt Nam 10 chữ số bắt đầu bằng 0;
   `wallet` hiện được chuẩn hóa thành ví MoMo (`app/graph/normalize.py:6`, `:15`). Những số đích 12 chữ số không phù hợp.
4. `ReportAnalysis.indicators` được phép rỗng (`app/ai/shield/schemas.py:27`), và `validate_report` chỉ kiểm các phần tử đã có.
   Vì vậy sau một lần sửa đầu ra, danh sách rỗng vẫn có thể được chấp nhận.

Kiểm thử ngoại tuyến cả 13 số theo ba cách `bank_account` không ngân hàng, `wallet`, `phone` đều bị từ chối.
Điền ACB khi nguồn không nhắc ACB cũng bị từ chối. Một ví dụ đối chứng riêng trong bộ nhớ có cùng số và nêu rõ ACB thì được chấp nhận;
`report_view` giữ nguyên số đó. Mã kiểm thử tại thời điểm chẩn đoán nằm trong `tests/test_shield_contract_diagnosis.py` ở commit `666918e`.

## Điều chưa thể kết luận

Chuỗi hai lượt gọi rồi danh sách rỗng phù hợp với khả năng model đã trích số nhưng bị hợp đồng từ chối rồi bỏ chỉ báo khi sửa.
Đây là suy luận từ code và dấu vết lượt gọi, **không phải quan sát được các đối số model thô**.
Lượt đo chỉ lưu phản hồi cuối đã qua kiểm tra cùng metadata sử dụng; không lưu raw tool arguments hoặc lỗi kiểm chứng chi tiết của từng lượt.
`AIOutputError` có thể xuất phát từ định dạng, schema hoặc grounding; chưa thể quy chính xác nguyên nhân của từng ca lỗi.

Kết quả 0/13 mô tả đầu ra cuối cùng của **phiên bản được đo**. Khả năng đọc chữ số của riêng model vẫn chưa được xác định.
13/13 của luật chỉ chứng minh tìm được dãy số đích trong bộ này, không chứng minh ngân hàng/chủ tài khoản đã được xác minh.
Giữ nguyên số đo; không loại 13 ca sau khi đã thấy kết quả để tăng điểm.

## Thay đổi sau lượt đo

Lá chắn giữ số có ngữ cảnh nhận tiền trong trường `unresolved_receivers` khi chưa xác định được ngân hàng hoặc ví. Mỗi đầu mối gắn với tin báo đã nêu dãy số đó. Giao diện hiển thị số gốc và đề nghị đối chiếu với biên lai. Việc nối một tin báo với tài khoản nhận cụ thể cần thông tin xác định ngân hàng hoặc ví.

Bộ 30 tin ban đầu dùng được cho kiểm tra hồi quy. Đánh giá bản cập nhật cần một bộ tin mới được chốt nhãn trước khi gọi model. Bốn lỗi đầu ra của lượt đo gốc vẫn cần được kiểm chứng riêng.
