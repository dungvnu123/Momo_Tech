# Việc cần tối ưu phần AI (cập nhật 30/11/2026)

Phần luật + đồ thị đã chạm trần trên dữ liệu mô phỏng: 58/58 kẻ gian, báo nhầm 33/199.914, nạn nhân 24/28, chặn kịp
77/86 hồ sơ (960 triệu đồng) trước giải ngân. Chỗ còn yếu là **Thám tử AI**; Lá chắn AI đã tốt hơn luật nhưng chưa đo đủ.
Mọi số dưới đây đo bằng script trong [eval/](../eval/) — chạy lại được, key chỉ truyền qua biến môi trường.

## Trạng thái độ chính xác — chưa nghiệm thu đủ mục tiêu

Phần tối ưu input và các lớp kiểm chứng đã triển khai; **chưa được coi là hoàn thành tối ưu độ chính xác** chỉ vì
kiểm thử phần mềm đạt hoặc một ca model chạy đúng. Các mục tiêu **0 nạn nhân bị gán kẻ gian** và **hoàn thành ≥ 40/43 ca**
vẫn cần đo lại bằng model trên đúng phạm vi, cutoff và tập dữ liệu đối chiếu.

| Yêu cầu | Đã triển khai | Phần chưa xác nhận |
|---|---|---|
| Tránh hết lượt trước khi nộp | Snapshot gộp, dùng lại bằng chứng, dành lượt nộp và sửa kết luận | Tỷ lệ hoàn thành toàn bộ tập ca |
| Không gán nạn nhân là kẻ gian | Bảo vệ người tự báo bị lừa và người chuyển ≥80% khoản vay tới **cùng** nơi nhận SIMO với kỹ thuật bình thường | Số nạn nhân bị gán nhầm và số nạn nhân nhận ra trên toàn bộ tập nhãn |
| Đúng vai trò và nguồn | Đánh giá riêng từng hồ sơ; kiểm tra nguồn và record ID; AI inconclusive không ghi đè kết luận rule | Độ chính xác/độ bao phủ của model trên những ca chưa dùng để chỉnh prompt |
| AI chuyển tiền không hạ mức rule | Dùng chung phép kết hợp cho API kiểm tra và luồng ví; phân biệt tin báo đúng ngân hàng với tin chỉ trùng số | So rule/AI/kết hợp trên cùng tập giao dịch bằng DeepSeek |
| Lá chắn sửa lỗi định dạng | Một lượt sửa và kiểm chứng lại; tách lỗi tài nguyên; evaluator tính p50/p95 | Corpus ≥100 tin thật có nguồn được xác minh và số đo độ trễ trên nhiều mẫu |

Rà soát bổ sung đã sửa ba điểm ảnh hưởng trực tiếp đến kết quả: tên nơi nhận trùng/chưa rõ không được vô hiệu hóa
tín hiệu bảo vệ nạn nhân; API chuyển tiền phải giữ mức rủi ro tối thiểu của rule; và ca `status=completed` nhưng còn
hồ sơ chưa đánh giá không được tính là hoàn thành đầy đủ. `score_ai.py` báo riêng `terminal_completed_alerts`,
`partial_assessment_alerts`, `coverage_unknown_alerts`; `completed_alerts` chỉ gồm ca có độ phủ đầy đủ được ghi rõ.
Ca đánh giá một phần vẫn được tính các gán nhầm đã có, tránh che mất lỗi khi thống kê độ chính xác.
Lỗi provider 500/502/503/504 còn lại sau các lần thử được tách là `provider_unavailable`, không tính như lỗi nhận diện
của model. Số lần HTTP và usage của các lần thử vẫn được ghi vào ngân sách; không coi usage thiếu là bằng 0.
Kiểm tra giao dịch lịch sử chỉ dùng SIMO/tin báo trong nguồn tại cutoff; chưa có lịch sử hiệu lực của `ring_accounts`
nên không gắn trạng thái đường dây hiện tại vào giao dịch quá khứ. Ngưỡng đường dây của luồng ví hiện tại vẫn được giữ.
Thông báo rule nêu rủi ro và đề nghị xác minh, không khẳng định tiền đã bị giữ khi hệ thống chưa thực hiện thao tác đó.

Một thử nghiệm Gemini tạm trên hai hồ sơ mô phỏng đã nộp kết luận đúng nguồn và nhận ra người có dấu hiệu bị hại.
Đó là kiểm tra chức năng nhỏ của bản trước lượt sửa bổ sung này, không thay thế nghiệm thu DeepSeek trên 43 ca.
Bộ 24 tin viết sẵn vẫn được ghi là mô phỏng; chưa có corpus ≥100 tin thật đã xác minh để công bố độ chính xác thực tế.

## Trạng thái triển khai tối ưu input

Đã triển khai các thay đổi sau; những số đo chất lượng ở các mục 1–3 vẫn là kết quả lịch sử, chưa được thay bằng
ước lượng của bản tối ưu:

- **Đọc gộp trước khi suy luận:** Thám tử đọc `read_case_snapshot` để có phạm vi/cutoff, tổng dòng tiền, tin báo,
  eKYC/DPD và tín hiệu bảo vệ nạn nhân trong một lần đọc. Hai căn cứ hỗ trợ nạn nhân được đưa rõ vào dữ liệu và kiểm
  chứng phía server: tự báo bị lừa; hoặc chuyển phần lớn khoản vay tới tài khoản SIMO khi quan sát kỹ thuật bình
  thường và đầy đủ. Đây là căn cứ đề nghị hỗ trợ/xem xét, chưa xác minh danh tính hay ý định.
- **Bộ nhớ model có giới hạn, nhật ký đầy đủ trên server:** kết quả đọc được gom theo nội dung và phiên bản bản ghi
  bằng cách xác định, không nhờ LLM viết lại tóm tắt. Mỗi phiên bản chỉ có một bản trong danh mục ngữ cảnh, giữ các
  `source`/`record_id` hợp lệ. Phạm vi, cutoff, tổng hợp, độ phủ, tín hiệu bảo vệ và thông báo thiếu chi tiết vẫn được
  gửi; phần chi tiết có thể được lược theo ngân sách ký tự. Dữ liệu đầy đủ tiếp tục nằm trong nhật ký đọc của phiên.
- **Mở lại bằng chứng khi cần:** `get_read_evidence` lấy đúng dữ liệu đã đọc trong phiên theo source, hồ sơ, loại bản
  ghi hoặc trang; không truy vấn thêm dữ liệu tương lai. Bản ghi chưa hiện trong ngữ cảnh phải được mở lại trước khi
  dùng ID đó để dẫn chứng. Server giữ kiểm tra phạm vi, nguồn, quan hệ bản ghi–hồ sơ và bảo vệ người có dấu hiệu bị hại.
  Ngân sách chi tiết mặc định là 24.000 ký tự, không phải trần token của toàn bộ request. Metadata bắt buộc được giữ;
  một bản ghi quá lớn được yêu cầu mở riêng cũng được giữ nguyên, kèm `context_budget_exceeded`, để không bị lược mãi.
- **Giảm lặp trong chat và payload:** lịch sử chat dùng lại nguồn theo ID thay vì lặp toàn bộ mô tả nguồn; JSON gửi
  model được nén khoảng trắng mà giữ giá trị dữ liệu. Chỉ dẫn hệ thống được giữ ổn định, trạng thái ngân sách từng
  lượt đặt riêng để hỗ trợ prefix cache. Các bước này không tự chứng minh mức giảm token hay độ chính xác.
- **Có số đo để kiểm soát chi phí:** log `llm_usage` ghi feature, model, response ID, input/cache hit/cache miss/output,
  finish reason và trạng thái từng HTTP attempt. Log không chứa prompt, tham số công cụ, header xác thực hoặc key.
  Metadata usage không có được giữ là chưa biết; không giả định bằng 0.
- **Sửa một lần khi cấu trúc phản hồi lỗi:** runner cho tối đa một lượt sửa khi model trả sai tool/JSON/schema hoặc
  không qua kiểm chứng dữ liệu. Lượt sửa nhận lỗi ngắn và vẫn phải qua validator; lỗi provider, hết tiền hay timeout
  không được đổi thành phản hồi AI hợp lệ. Bộ đánh giá có preflight, ngân sách request/token, resume theo nguồn và
  policy, cùng phân loại lỗi tài nguyên như mô tả bên dưới.

**Kiểm chứng hiện có:** đợt chạy toàn bộ suite offline đạt **355/355 test**, không lỗi và không bỏ qua; sau đó bổ sung
trường hợp tin hợp lệ không làm tăng rủi ro và chạy **17/17 test chuyển tiền/tích hợp** đạt. Đây là các phép kiểm thử
phần mềm có chồng lặp, không phải số ca chất lượng LLM. Các kiểm thử tích hợp chạy trên PostgreSQL test riêng.
Đối chiếu thêm log cũ: dữ liệu của cả 9 kết quả đọc được khôi phục nguyên vẹn từ
danh mục ngữ cảnh sau khi gom trùng, không lược bản ghi trong mẫu này.
Lượt này chưa gọi DeepSeek trả phí để đo lại chất lượng. Chưa xác nhận đạt mục tiêu hoàn thành ≥ 40/43 ca và 0 nạn
nhân bị gán kẻ gian; cũng chưa công bố phần trăm tiết kiệm token. So sánh ký tự/byte offline là số đo payload, không
thay cho usage thực tế hoặc đánh giá chất lượng trên cùng bộ tình huống.

## Cách đo với ngân sách rõ ràng

Các số lịch sử bên dưới giữ nguyên để đối chiếu. Dataset đang có thể khác bản đã đo: preflight in số mẫu thực tế,
không suy từ con số 105/43 trong báo cáo cũ. Bộ tin kiểu mới có 24 ví dụ **tổng hợp**, không phải tin thật đã thu thập.

Mọi evaluator mặc định chỉ **preflight 1 ca, concurrency=1**, chưa gọi API. Thêm `--run` mới cho phép gọi DeepSeek.
`--max-requests` đếm cả HTTP retry; `--max-tokens` dùng dự trù bảo thủ từ byte JSON và trần output, đồng thời ghi
usage thực tế (input/cache hit/cache miss/output). Đây không phải phép tokenize chính xác; lượt thiếu usage vẫn tính
phần dự trù, không ghi thành 0. Hết tiền HTTP 402, lỗi xác thực, giới hạn lượt hoặc hết ngân sách được tách khỏi lỗi
chất lượng AI; dừng gửi request mới và báo rõ độ phủ.

```bash
uv run python -X utf8 eval/eval_shield_novel.py      # preflight, chưa gọi API
uv run python -X utf8 eval/eval_shield.py out.json   # preflight số mẫu đang có
uv run python -X utf8 eval/eval_investigator.py ai.jsonl --limit 1
uv run python -X utf8 eval/eval_transfer.py transfers.json --limit 3
# Chỉ chạy trả phí khi đã chốt tập mẫu và ngân sách:
LLM_API_KEY=... LLM_MODEL_NAME=deepseek-flash uv run python -X utf8 eval/eval_shield_novel.py --run --limit 2 --max-requests 4 --max-tokens 30000
LLM_API_KEY=... LLM_MODEL_NAME=deepseek-flash uv run python -X utf8 eval/eval_investigator.py ai.jsonl --run --limit 1 --max-requests 6 --max-tokens 100000
uv run python -X utf8 eval/score_ai.py ai.jsonl     # chấm Thám tử so với đáp án mô phỏng
```

`eval_investigator.py` chạy tiếp được nếu bị ngắt; ca thiếu tiền/quota/ngân sách được phép chạy lại. Chỉ bỏ qua ca có
cùng model, prompt, workflow, bộ nhớ ngữ cảnh, bộ kiểm chứng và fingerprint nguồn: cutoff/phạm vi cảnh báo, case gốc,
hồ sơ trong phạm vi cùng snapshot có tổng hợp/coverage. Alias người nhận được chuẩn hóa riêng khi hash; thời điểm
đọc review không làm đổi hash, nhưng nội dung/thứ tự review vẫn có. Snapshot đọc lỗi thì không dùng kết quả cũ. Đây
là fingerprint phạm vi đọc có giới hạn, không phải hash toàn bộ database; với thay đổi nguồn ngoài phạm vi đó hoặc
đổi dataset, dùng file output mới. Mặc định không ghi vào bảng
`cases`; chỉ `--persist` mới cho phép ghi kết quả. Không cần `build.py` để chuẩn bị một lượt test nhỏ hoặc để phục hồi
sau một lượt đo mặc định. `build.py` là thao tác reset dữ liệu, không phải bước preflight.

`score_ai.py` báo số ca đã lấy mẫu, số ca chưa chạy, số lỗi tài nguyên và mẫu số thực sự được chấm; lỗi hết tiền không
biến thành một ca AI bỏ sót kẻ gian. Ca dừng hợp lệ nhưng thiếu đánh giá hồ sơ được báo riêng, không cộng vào
`completed_alerts`; log cũ thiếu metadata độ phủ là `coverage_unknown_alerts`. p50/p95 chỉ tính các ca phản hồi
thành công và luôn kèm số mẫu.

Đo Lá chắn với corpus bổ sung: `eval_shield_novel.py --cases corpus.jsonl ...`. Mỗi dòng gồm `case_id`, `text`,
`label` (`scam`, `scam_injection`, `legit`, `victim`), `account` tùy chọn và `source_reference` tùy chọn. Corpus do người
dùng cung cấp được ghi là chưa xác minh độc lập; không tự đổi nhãn thành “tin thật”. Bản ghi nhãn/đáp án không đưa
vào request model.

`eval_transfer.py` so luật, AI và kết quả kết hợp trên **cùng** giao dịch nguồn, chia nhóm nạn nhân/kẻ gian/khách thường
ở tầng chấm điểm. Chỉ dùng tin báo trước thời điểm giao dịch và cờ SIMO/danh bạ tại giao dịch. Không lấy bảng đường dây
hoặc trạng thái xác minh hiện tại làm dữ liệu quá khứ; thiếu lịch sử này được nêu trong output. Kết quả kết hợp chỉ
được nâng mức của bản luật. Annotation tin báo đang được giả định có sẵn tại `reported_at`; dataset chưa ghi lịch sử
thời điểm phân tích/phiên bản annotation. Chưa thể suy độ chính xác trên tiền thật từ bộ mô phỏng này.

## Đo DeepSeek 30/11 (sau bản tối ưu input)

`deepseek-flash`, 1 lần chạy, 34/43 ca (9 ca chưa chạy vì trần token của lượt đo):

| | AI | Luật |
|---|---|---|
| Ca hoàn thành | 33/34 (1 ca dừng do trần token đo, không phải lỗi model) | — |
| Nạn nhân bị gán kẻ gian (từng hồ sơ) | **0** | 0 |
| Nạn nhân nhận ra (`possible_victim`) | **9/10** | 10/10 |
| Kẻ gian được gán `suspected_participant` | **0/43** (đều `undetermined`) | 43/43 (cấp cụm) |
| Cụm báo nhầm của luật AI vẫn để `suspicious` | 32/33 | 33/33 |

→ Mẫu đo này ghi nhận bảo vệ nạn nhân tốt hơn; chưa chứng nhận toàn bộ tập. Chỗ yếu còn lại: AI không chỉ đích danh người nghi tham gia, và không tách được cụm luật báo nhầm.

**`participant_signal` (mới, tính tất định trong `read_case_snapshot`):** ≥ 3 dấu hiệu kỹ thuật xấu, hoặc chuyển
tới cùng nơi nhận với ≥ 3 hồ sơ; không bao giờ bật cho hồ sơ có `possible_victim_signal`. Trên 43 ca: **34/58 kẻ
gian, 1/45 khách thường, 0/35 nạn nhân**. Đã thử thêm prompt "có participant_signal thì gán suspected_participant":
AI chỉ gán 3/58 (1 khách thường bị gán nhầm) và 3 cụm lớn (8–15 hồ sơ) hết 12 lượt tool → **đã bỏ dòng prompt**,
chỉ giữ trường dữ liệu. Đây là kết quả lịch sử của lần thử ép nhãn; hướng điều tra theo luật dưới đây thay thế đề xuất chỉ hiển thị tín hiệu.

### AI dùng luật để điều tra sâu hơn

`read_case_snapshot` bổ sung tối đa 6 `rule_leads`, gồm hồ sơ liên quan, nguồn và `suggested_reads`.
Đầu mối được tạo từ bất thường kỹ thuật, nơi nhận chung, thiết bị hoặc tham chiếu chung;
không đọc nhãn đáp án và không tự gán vai trò. Hồ sơ có tín hiệu nạn nhân không là mục tiêu của đầu mối nghi vấn.

Agent dùng dữ liệu quan hệ đã có trong snapshot; khi còn thiếu, gọi `related_applications` để lần theo
thiết bị/tham chiếu, hoặc `account_senders` để truy ngược nơi nhận. Các quan hệ trả nguồn `apps:...`,
ID hồ sơ và thời điểm giới hạn, không đưa số điện thoại/thiết bị thô vào prompt. Không cần dựng lại graph
hay lưu phỏng đoán của luật thành cạnh sự thật. Dữ liệu nguồn hồ sơ chưa có lịch sử sửa đổi;
cutoff giới hạn thời điểm hồ sơ tồn tại, không phục dựng phiên bản cũ của trường đã bị sửa.

Mỗi lần mở rộng có phân trang và trần 100 hồ sơ được phép đọc; phạm vi người cần đánh giá giữ theo cảnh báo.
Chi tiết quan hệ đi qua cùng bộ nhớ khử trùng lặp và có thể mở lại bằng `get_read_evidence`.
AI đối chiếu giải thích gia đình/công việc, người nhận hợp lệ và khả năng bị chiếm ví trước khi ghi nghi vấn.
`suspected_participant` là vai trò tạm thời chưa xác minh, có thể đi cùng `verdict=inconclusive`, `members=[]`.
Thay đổi công cụ và prompt tự nó chưa chứng minh tăng độ chính xác; cần báo riêng kết quả thử đối chứng nhỏ.

Kiểm tra triển khai: 375 kiểm thử toàn bộ đạt, sau đó 50 kiểm thử liên quan đạt sau khi sửa thêm việc
nối tin báo tới người nhận của hồ sơ mới phát hiện. Ca đối chứng cô lập gồm 5 hồ sơ/6 giao dịch/1 tin báo
đạt preflight trên cả bản trước và sau. Lượt Gemini thật đầu tiên trả HTTP 503, không có usage;
bộ đo giữ dự phòng 53.279 token, chặn lượt sau vì trần chung 100.000 và không retry.
Đây không phải số token được xác nhận đã tiêu thụ và không phải kết quả đo chất lượng AI.
Chưa có số đo trước–sau hợp lệ để công bố mức tăng độ chính xác hoặc tỷ lệ tiết kiệm.

Chấm điểm phân biệt **khoản vay gian lận** và **vai trò chủ ví**: 58 hồ sơ trong các đường dây mô phỏng gồm
6 chủ ví bị chiếm đoạt. Tập nhãn cá nhân có 52 người nghi tham gia và 34 nạn nhân, gồm 28 nạn nhân đã ghi riêng
và 6 chủ ví này. Không coi việc bảo vệ chủ ví bị chiếm đoạt là AI bỏ sót người gian lận; khả năng nhận ra
khoản vay/cụm đáng điều tra được đo riêng. Các số lịch sử phía trên chưa được chấm lại theo định nghĩa này.

## 1. Thám tử AI — ưu tiên cao nhất

**Hiện trạng** (43 ca luật đã điều tra, DeepSeek `deepseek-flash`):

| | Luật | AI (cụm "đáng điều tra") |
|---|---|---|
| Kẻ gian bắt được | 58/58 | 25/58 (đo tuần tự) · 9/58 (đo song song, có giả thuyết luật) |
| Nạn nhân bị coi là kẻ gian | 0 | 7–8 |
| Nạn nhân nhận ra | 24/28 | 2–3/28 |
| Ca hết 12 lượt tool | — | 14–18/43 |

AI bắt tốt trại SIM/VPN và chiếm ví (F 6/6), gần như sót hết đường dây chung tham chiếu (B), ví thuê (A), nhiều danh
tính (C), ví nuôi (G).

**Cần làm:**

1. **Hết lượt tool (max_tool_calls_reached).** 14–18/43 ca dùng hết 12 lượt mà chưa nộp kết luận. Hướng: gộp bước đọc
   (một tool trả tổng hợp cụm + dòng tiền + tin báo), hoặc buộc nộp kết luận ở lượt 10–11 với những gì đã có.
2. **Nhầm nạn nhân là kẻ gian (7–8 ca).** Luật tách được (0 nhầm) nhờ: tự kể bị lừa trong tin báo; hoặc chuyển ≥ 80%
   khoản vay vào tài khoản SIMO mà hồ sơ không có tín hiệu kỹ thuật xấu. Prompt/tool cần đưa đúng 2 phép thử này.
3. **Không nhận ra nạn nhân (2–3/28).** Vai trò `possible_victim` gần như không được gán. Kiểm tra lại
   `assessment_prompt.md` + schema: AI hay chọn `undetermined` (42 lần) cho an toàn.
4. **Đo lại khi có tiền API.** Lần đo "không giả thuyết" ngày 30/11 có 26/43 ca `execution_failed` do **hết tiền
   DeepSeek** → số đó không dùng được. Đã thử đưa giả thuyết của luật làm điểm xuất phát (9/58, 8 nạn nhân bị coi là gian)
   — không tốt hơn nên đã bỏ khỏi code; có thể thử lại khi đo được mốc sạch.
5. **Mục tiêu tối thiểu để dùng được:** không nhầm nạn nhân là kẻ gian (0), hoàn thành ≥ 40/43 ca. Bắt kẻ gian không cần
   vượt luật — vai trò của Thám tử là **giải thích + gợi ý**, kết luận chắc chắn vẫn do luật (AI `inconclusive` không ghi
   đè kết luận của luật — `app/backend/cases/repository.py`).

## 2. Lá chắn (AI đọc tin nhắn)

**Hiện trạng:** trên 24 tin kiểu mới AI bắt 12/12 tin lừa (luật 9/12), 0/6 báo nhầm (luật 2/6), nhận ra 6/6 nạn nhân
(luật 2/6). Trên 105 tin báo mô phỏng: hoà luật (75/75, 0/17, 5/5 tin cài câu lừa AI), nạn nhân AI 12/12 (+1 lỗi định dạng).

**Cần làm:**

1. **Bộ tin kiểu mới quá nhỏ (24 tin)** — mở rộng lên ≥ 100 tin thật/đa dạng (ảnh chụp, tiếng Anh, viết tắt, tin chính
   thức thật của ngân hàng/ví) để số đo có ý nghĩa.
2. **1 lỗi định dạng / 105 tin** — tìm tin đó (`eval_shield.py` ghi `ai: null`), sửa schema hoặc thêm thử lại 1 lần.
3. **Thời gian phản hồi** — đo p50/p95; Lá chắn giờ đã có dự phòng (AI lỗi/quá giờ → luật, `mode=rules_fallback`) nên có
   thể đặt timeout ngắn hơn cho Lá chắn.
4. **Không cần** dùng AI để đọc tin báo khi dựng dữ liệu: `build.py --ai-reports` cho kết quả phát hiện giống hệt luật
   trên dữ liệu mô phỏng.

## 3. Chuyển tiền (khi bật AI)

Bản luật: nạn nhân được cảnh báo 28/28; khách thường bị cảnh báo 499/77.704 giao dịch, bị đánh dấu cao 18. Chưa đo bản
DeepSeek trên cùng bộ giao dịch → cần một script giống phần luật (đếm cảnh báo/đánh dấu cao theo nhóm nạn nhân / kẻ gian
/ khách thường) để so trước khi bật AI cho chuyển tiền thật. Luật chỉ được **nâng** mức, AI không được hạ mức khi tài
khoản thuộc đường dây/SIMO/có tin báo.

## Giới hạn chung

Mọi số trên là dữ liệu mô phỏng, luật được hiệu chỉnh trên chính bộ sinh này. Kết quả AI dao động giữa các lần chạy —
mỗi thay đổi nên đo ít nhất 2 lần.
