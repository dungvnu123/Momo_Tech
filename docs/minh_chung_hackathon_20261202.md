# Minh chứng hackathon — 02/12/2026

Thiên La là trợ lý cho nhân viên rủi ro: đọc tin báo, nối quan hệ có nguồn, thử giả thuyết và đề xuất xác minh. Điểm trình diễn là một quy trình có thể kiểm tra lại; chưa có căn cứ để tuyên bố vượt hệ thống của MoMo.

## Lượt đo mới đã thực hiện

Đã gọi DeepSeek thật trên 30 tin mô phỏng mới: 10 tin lừa, 10 tin hợp lệ, 10 lời kể ngôi thứ nhất của nạn nhân. Một agent riêng soạn tin trước khi chạy, không đọc prompt, luật hoặc kết quả cũ. Nhãn được rà và bốn câu được làm rõ **trước** khi chốt bộ dữ liệu. Đây vẫn là dữ liệu AI soạn, không phải đánh giá độc lập bằng người hoặc tin báo thật.

- Bộ tin: [shield_frozen_20261202.json](../eval/corpora/shield_frozen_20261202.json).
- Biên bản chốt trước khi chạy: [protocol.json](../eval/evidence/shield-20261202/protocol.json), thời điểm UTC `2026-12-02T16:28:54.470819+00:00`.
- SHA-256 bộ tin: `98f6cd993fdfd74ad3dc8ef042235dac4e49a204b6b3eb61f27209ab3fa9b5c0`.
- Kết quả nguyên bản: [results.json](../eval/evidence/shield-20261202/results.json); [báo cáo từng ca](../eval/evidence/shield-20261202/shield-report.md); [số liệu máy đọc](../eval/evidence/shield-20261202/shield-summary.json).

Chỉ nội dung tin được gửi cho model, không gửi nhãn hay đáp án. Prompt, luật và cơ chế sửa đầu ra giữ nguyên trong lượt đo. Không dùng cache phản hồi của ứng dụng; provider có ghi nhận cache token đầu vào. Biên bản lưu hash byte của các nguồn trong môi trường Windows lúc chạy thay vì chỉ dựa vào tên commit; Git có thể đổi CRLF/LF khi xuất mã nguồn. Các JSON minh chứng và corpus được giữ nguyên byte bằng `.gitattributes`.

## Kết quả ngày 02/12/2026 trước khi bổ sung đầu mối chưa rõ ngân hàng

| Chỉ tiêu | Luật | AI | Cách đọc |
|---|---:|---:|---|
| Phản hồi dùng được | 30/30 | 26/30 | Bốn ca AI lỗi vẫn được giữ |
| Tin lừa được cảnh báo | 8/10 | 7/10 | `scam` hoặc `suspicious` |
| Cảnh báo nhầm tin hợp lệ | 3/10 | 0/10 | Cả 10 tin hợp lệ đều có phản hồi AI |
| Nhận ra người báo là nạn nhân | 3/10 | 9/10 | Đo trường `reporter_is_victim` |
| Tìm đúng số nhận tiền đã gắn nhãn | 13/13 | 0/13 | Có giới hạn hợp đồng chỉ báo bên dưới |

Trong bộ này, AI giảm cảnh báo nhầm và nhận diện lời kể của nạn nhân tốt hơn luật. AI chưa tốt hơn tổng thể: độ phủ phản hồi thấp hơn và số tin lừa được cảnh báo thấp hơn khi tính cả lỗi. Không loại bốn ca lỗi để quảng cáo tỷ lệ 100%.

Bốn ca `FROZEN-006`, `FROZEN-007`, `FROZEN-022`, `FROZEN-028` kết thúc bằng `AIOutputError`. HTTP đều trả 200; lỗi ở bước chấp nhận đầu ra của ứng dụng, không phải hết tiền hay mất kết nối. Không lưu nguyên văn mọi đầu ra model trước khi sửa, nên chưa thể khẳng định nguyên nhân chính xác của từng ca.

Trong phiên bản được đo, 12 số tài khoản thiếu tên ngân hàng và một số ví nằm ngoài định dạng được hỗ trợ. Cả chín phản hồi hợp lệ trong nhóm này đều có danh sách chỉ báo rỗng. Kết quả **0/13** phản ánh đầu ra cuối cùng của phiên bản đó.

Sau lượt đo, Lá chắn đã bổ sung mục **Số nhận tiền cần xác minh**. Tin báo có thể giữ nguyên dãy số người báo nêu và yêu cầu đối chiếu ngân hàng hoặc ví trên biên lai. Muốn đánh giá chất lượng bản sửa cần một bộ tin mới có nhãn chốt trước. [Chẩn đoán và thay đổi sau lượt đo](shield_contract_diagnosis_20261202.md).

Độ trễ cả 30 ca, gồm retry: trung vị **3,595 giây**, p95 **6,953 giây**; riêng 26 ca hợp lệ là **3,461 / 6,156 giây**. Đây là một lượt chạy đồng thời hai ca, chưa phải kiểm thử tải. Có **43 HTTP attempt** trong trần 45; **92.209 token** quan sát được. Chưa có bảng giá được xác minh trong báo cáo nên chi phí tiền tệ để **chưa xác định**.

## Chạy lại và kiểm tra

Đọc lại kết quả đã lưu không cần API key, PostgreSQL hoặc lượt gọi model:

```bash
uv run python -m eval.summarize_shield --input eval/evidence/shield-20261202/results.json --manifest eval/evidence/shield-20261202/protocol.json --output-dir output/evaluation/recomputed
uv run python -m unittest tests.test_eval_budget tests.test_shield_evaluation tests.test_shield_report tests.test_shield_contract_diagnosis -v
```

Chạy một thí nghiệm mới sẽ tốn API và có thể cho kết quả khác. Giữ nguyên bản kết quả đã nộp, tạo thư mục và biên bản mới. CLI mặc định chỉ kiểm tra trước, phải có `--run` mới gọi model:

```bash
uv run python eval/eval_shield_novel.py output/evaluation/new-run/results.json --cases eval/corpora/shield_frozen_20261202.json --limit 30 --concurrency 2 --max-requests 45 --max-tokens 200000
# Chỉ thêm --run khi chủ động muốn dùng API đã cấu hình trong .env.
```

Bộ 30 tin này đã được quan sát kết quả. Sau khi sửa sản phẩm, cần bộ tin mới được chốt trước khi chạy để kiểm chứng; đo lại trên bộ này chỉ là kiểm tra hồi quy.

## Kịch bản thuyết trình gắn với video

1. **Vấn đề:** tin báo có thể là lời dụ chuyển tiền hoặc lời kể của người đã bị lừa; chỉ bắt từ khóa dễ cảnh báo nhầm.
2. **Lá chắn:** nhập một tin và gọi model thật, chỉ rõ nhãn chế độ đang hiển thị. Ví dụ trong video khác với 30 tin đã đo.
3. **Điều tra:** mở quan hệ và nguồn của cụm, nói rõ các kết luận dựng sẵn bằng luật là dữ liệu demo.
4. **Kiểm tra giả thuyết IP:** bỏ quan hệ chung IP, xem độ nhạy của cụm; phần AI giải thích kết quả thử. Chưa phải mô hình nhân quả hoặc đánh giá độc lập từng nhóm sau tách.
5. **Con người quyết định:** nhân viên xem bằng chứng trước khi xác minh; video dừng trước thao tác xác minh hoặc chuyển tiền.
6. **Minh chứng:** trình bày cả cải thiện 3→0 cảnh báo nhầm, 3→9 nhận diện nạn nhân lẫn bốn lỗi và giới hạn chỉ báo. Không quy đổi dữ liệu mô phỏng thành tiền thật đã cứu.

Các tác động như thời gian xử lý tin báo, tỷ lệ người dùng dừng chuyển tiền hay tiền thiệt hại giảm vẫn là giả thuyết cần thử nghiệm với người dùng. Lượt đo này không chứng minh chất lượng của agent điều tra, không so sánh trực tiếp với sản phẩm MoMo đang vận hành và không bảo đảm điểm thi.
