# Cải tiến AI và bộ đánh giá

Ngày: **29/11/2026**. Bổ sung ba phần trên nền code hiện tại: dữ liệu eKYC/DPD
tại cutoff, đánh giá tiếp các hồ sơ chưa được xem riêng và bộ chấm giao dịch rộng hơn.
Giữ một InvestigationAgent kế thừa BaseAgent và workflow LangGraph đang có.

## 1. Tổng hợp eKYC và DPD theo thời điểm

Code: `app/backend/evidence/credit.py`, `app/ai/realtime/features.py`.

- eKYC lấy từ `ekyc_sessions` có `ts` không sau cutoff; không lấy số lần thử/liveness
  tổng hợp hiện tại trên hồ sơ để mô tả quá khứ. Xem quan sát cuối, số lần thử đã thấy,
  trạng thái PASS/FAIL, liveness và cờ hook/root. Đây là tín hiệu, không phải xác định kẻ gian.
- DPD tính từ lịch kỳ trả và **tổng tiền thực trả từng phần** tới cutoff. Khoản trả
  sau cảnh báo bị loại; có một lần trả nhưng chưa đủ tiền vẫn có thể quá hạn.
- DPD là số ngày của kỳ nợ chưa trả đủ lâu nhất tại cutoff, xét theo ngày Việt Nam;
  ngày đến hạn chưa được tính là một ngày quá hạn. Số tiền được cộng bằng Decimal.
- Lịch trả chỉ có `app_id` hiện nay áp dụng khoản gốc của hồ sơ. Khi tool đang đọc
  một khoản vay mới KL mà chưa có lịch gắn loan_id, DPD giữ **unknown**, không dùng
  lịch cũ để gán quá hạn cho khoản mới.
- Thiếu feed/lịch, dữ liệu số tiền sai, timestamp/term sai hoặc payment ID trùng
  không được biến thành DPD=0. eKYC thiếu dữ liệu cũng không tự là an toàn.
- Timestamp không có múi giờ được hiểu theo Asia/Ho_Chi_Minh trong phép tính này.

`ClusterSummary` có thêm `credit_coverage`: tổng hồ sơ, số hồ sơ có eKYC dùng được
và số có DPD tính được. Tỷ lệ/median chỉ tính phần có dữ liệu, không thay phần thiếu
bằng 0. DPD đơn lẻ không tự mở kết luận gian lận.

Tool backend mới **`credit_profile(app_ids=...)`** trả dữ liệu đã tối thiểu hóa:
app_id, loan_record_id, số lần eKYC quan sát được, cờ nghi vấn, DPD, giới hạn và
nguồn `ekyc_sessions:<app>:<attempt>`, `schedule:<app>:<term>`, `repayments:<id>`.
Không trả tên, SĐT, CCCD hoặc địa chỉ. `credit_snapshot:<app>` chỉ được dẫn làm
bằng chứng riêng cho đúng app đó; giao diện mở nguồn từ ToolStep đã lưu.

## 2. Agent đánh giá tiếp hồ sơ trong cụm

Code: `app/agents/investigation/coverage.py`, `agent.py` và adapter backend/pipeline.

Một lượt vẫn giới hạn **12 tool call**, kể cả submit_case. Backend, API điều tra
độc lập và pipeline hiện cho phép tối đa **3 lượt**, dùng chung ngân sách thời gian
180 giây của một phiên Agent. Có thể dừng sớm; đây không phải 180 giây cho mỗi lượt.
Constructor cho phép cấu hình 1–13 lượt; mặc định lớp giữ 1 lượt cho caller cũ.

Luồng:

1. Chụp phạm vi; mỗi lượt ưu tiên tối đa 8 hồ sơ chưa được đánh giá riêng.
2. Agent vẫn phải đọc tổng hợp toàn cụm và dẫn bằng chứng riêng của từng hồ sơ.
3. Lượt sau tập trung hồ sơ còn thiếu, dùng bộ tool backend cùng snapshot và cùng
   phản hồi nhân viên đã chụp khi bắt đầu. Không đọc lại review mới giữa chừng.
4. Server gộp các assessment đã qua schema, nguồn và kiểm tra attribution.
   Tool call ID của lượt bổ sung được phân biệt để không dẫn nhầm nguồn lượt trước.
5. Dừng khi đủ phạm vi, hết lượt/thời gian, không có thêm đánh giá hợp lệ hoặc lỗi.

Không tạo thêm Agent. Không tự suy ra vai trò cho người chưa được đánh giá, không
tăng confidence hoặc dùng nhãn đáp án để ép kết luận. Phần chưa xem riêng tiếp tục
`not_assessed/undetermined`. `assessed/undetermined` là đã xem nhưng chưa xác định vai trò.

Nhận định cụm/verdict đầu được giữ làm mốc; các lượt sau bổ sung vai trò riêng,
không âm thầm đổi verdict, members/victims hoặc assessment đã ghi. Nếu các lượt
không thống nhất về mức nghi vấn cụm, phần bổ sung không được gộp và coverage báo
`conflicting_cluster_assessment`. Nếu gộp vi phạm kiểm tra nguồn, phiên bị đánh dấu
failed; backend không ghi đè case tốt trước đó. Một lượt bổ sung lỗi provider có
thể giữ kết quả hợp lệ trước đó, nhưng phải hiện rõ phần chưa được đánh giá.

Kết quả có **`assessment_coverage`**:

- Phạm vi, số đã đánh giá, danh sách chưa đánh giá; cờ phạm vi cụm bị giới hạn.
- Lượt đã thử/hoàn thành, tổng tool call, trần mỗi lượt, thời gian và lý do dừng.
- Danh sách run con và hồ sơ được ưu tiên để kiểm tra chi phí/trace.

Một phiên có một run_id công khai; các event tiến độ và kết quả cùng dùng ID đó.
Giao diện hiển thị độ phủ và lý do dừng bằng tiếng Việt. `complete` chỉ nói về
phạm vi được đọc, không chứng minh đã bao phủ mọi hồ sơ trong toàn hệ thống.
Ba lượt không bảo đảm đánh giá đủ cụm 100 người; giới hạn vẫn phải được công bố.

Backend giữ cutoff/sequence hiện có; pipeline dùng graph riêng theo snapshot nguồn.
API GraphTools độc lập vẫn đọc database graph đang phục vụ. Việc dùng chung bộ tool
không tự tạo snapshot MVCC bất biến nếu có tiến trình khác sửa graph trong lúc chạy.

## 3. Bộ đánh giá chuyển tiền mở rộng

Code theo chức năng trong `app/ai/evaluation/`:

| File | Trách nhiệm |
|---|---|
| `transfer_cases.py` | 18 tình huống và nhãn chấm phiên bản transfer-scenarios-v2 |
| `transfer.py` | Gọi service bằng input, thu kết quả/lỗi và latency từng tình huống |
| `transfer_metrics.py` | Confusion matrix, độ phủ phản hồi, báo nhầm/bỏ sót và thống kê theo nhóm |
| `manifest.py` | Thời điểm chấm và hash bộ ca, prompt, schema đầu ra |
| `runner.py` | Tích hợp vào lượt đánh giá AI tổng thể hiện có |

Các nhóm gồm trả tiền nhà cho người quen, học phí/merchant, chuyển số tiền lớn
về tài khoản chính chủ, người thân, khoản nhỏ; chuyển nhanh cho người lạ, lưu danh
bạ mới, chia nhỏ dòng tiền, tên thiếu, liên kết AI chưa xác minh, tin báo chưa rõ
ngân hàng, phí xác minh, khách bị hướng dẫn, SIMO và nguồn cảnh báo nơi nhận.

`expected`, `category`, `case_id` chỉ dùng để chấm; **không gửi vào model**.
Lỗi provider/schema được ghi riêng và làm giảm độ phủ. Không phản hồi không được
tính như một ca an toàn. Tỷ lệ báo nhầm/bỏ sót theo response phải đọc cùng độ phủ.
Mọi lỗi vẫn được tính sai trong accuracy theo nhóm.

Trong các chỉ số này, “bỏ sót cảnh báo đã ghi nhận” là trả allow cho nhóm có
cảnh báo nguồn; trả warn thay hold là **under-escalation**, thể hiện riêng và cũng
bị tính sai khi chấm đúng mức allow/warn/hold. Đây là chấm mức xử lý theo chính sách
trong prompt, không phải đo người chuyển có phạm tội hay không.

Chạy riêng bộ giao dịch, không cần dựng graph hoặc đọc dữ liệu khách hàng:

```powershell
uv run python -m app.ai evaluate-transfers --no-cache --output data/ai-quality/transfers.json
```

Lệnh hiện dùng cấu hình DeepSeek trong `.env`. `--no-cache` không đọc/ghi cache, dùng phản
hồi mới; chạy lại sẽ gọi provider lại. Báo cáo có latency, lượt gọi logic, cache
hits và manifest. Lệnh đánh giá đầy đủ `evaluate` cũng trả thêm các chỉ số này.

## 4. Kết quả Gemini thật đã đo

Đây là kết quả lịch sử trước khi dự án chuyển sang DeepSeek, giữ nguyên model và số đo gốc.

Model cấu hình: `gemini-3.5-flash-lite`. Lượt thử chỉ gửi 18 tình huống mô phỏng,
không gửi hồ sơ, số tài khoản hay tin nhắn của khách. Không chỉnh prompt hoặc
nhãn dự kiến theo kết quả của lượt thử.

| Hạng mục | Kết quả |
|---|---|
| Phản hồi hợp lệ | 18/18; 0 lỗi provider/schema |
| Khớp mức xử lý dự kiến | 17/18 |
| Nhóm giao dịch hợp lệ | 6/6 allow; 0 trường hợp bị warn/hold trong nhóm mẫu |
| Nhóm tín hiệu hành vi | 5/5 khớp warn |
| Nhóm thông tin chưa xác minh | 2/2 khớp warn |
| Nhóm có cảnh báo nguồn | 4/5 hold, 1/5 warn, không có allow |
| Lượt gọi / cache | 18 / 0 |
| Latency median / lớn nhất mỗi ca | Khoảng 3,98 / 4,46 giây |

Ca lệch là `recipient_report`: đầu vào có hai tin báo người nhận; nhãn dự kiến
theo prompt hiện tại là hold nhưng model trả warn. Giữ nguyên ca này trong báo
cáo. Cần làm rõ độ xác thực của nguồn tin báo trong chính sách sản phẩm trước
khi dùng kết quả để thực thi tài chính; không ép model trả hold chỉ để đạt điểm.

Đây là bộ tình huống nhỏ do dự án thiết kế, không phải holdout độc lập thực tế,
không phải tỷ lệ phát hiện lừa đảo trên 200.000 hồ sơ và chưa chứng minh cải thiện
so với model/prompt cũ. Việc thêm phép đo giúp nhìn thấy lỗi cụ thể để xử lý tiếp.
Artifact local không commit: `data/ai-quality-20261129/transfers.json`.

## 5. Kiểm thử chức năng

- Credit snapshot: trả từng phần, trả sau cutoff, eKYC tương lai, timezone, dữ
  liệu thiếu/sai và payment trùng; không trộn lịch khoản cũ với KL mới.
- Continuation: phủ 20 hồ sơ bằng 3 lượt, giới hạn lượt, nguồn không trùng,
  không tiến triển, lỗi lượt bổ sung, mâu thuẫn cụm và một run_id xuyên suốt.
- Evaluation: input không chứa nhãn chấm, tính độ phủ khi tất cả lỗi và tách
  báo nhầm/bỏ sót khỏi lỗi provider.
- Giữ các test review nhân viên, cutoff, bảo vệ nạn nhân và kiểm tra nguồn trước đó.

```powershell
uv run python -m unittest discover -s tests -q
```

Kiểm thử tự động dùng model giả lập và PostgreSQL test riêng; lượt Gemini thật ở
mục 4 là phép đo riêng. Backend/frontend tiếp tục quản lý dependency bằng uv.
Mốc kiểm tra: **210 test qua**. Ca phủ 20 hồ sơ kiểm tra cơ chế điều phối bằng
model giả lập; chưa đo độ phủ tương ứng của Gemini trên cụm lớn thực tế.
