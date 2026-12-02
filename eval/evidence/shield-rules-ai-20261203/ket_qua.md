# Lá chắn: luật dự phòng mới và DeepSeek trên 139 tin (03/12/2026)

<!-- path: eval/evidence/shield-rules-ai-20261203/ket_qua.md -->

Mã đo: `52668b3`. Model `deepseek-flash`, ba ca song song, cache phản hồi tắt. Mọi tin đều là **dữ liệu mô phỏng** do đội viết;
nhãn do người viết gán, chưa có nguồn bên ngoài kiểm chứng.

## 1. Vì sao sửa

Lượt thử của đội với kịch bản đổi liên tục cho thấy: DeepSeek bắt tốt, nhưng khi AI lỗi phải rơi về luật dự phòng thì luật
bắt rất kém (bỏ lọt phần lớn tin lừa, gần như không nhận ra nạn nhân, báo nhầm nhiều). Nguyên nhân: luật cũ bắt theo
**câu chữ cố định** (vài từ khoá như "chuyển", "stk", "xác minh"), đổi cách viết là trượt.

## 2. Luật dự phòng mới (`app/backend/mock_ai/shield_signals.py`)

Đọc theo **ý định** thay vì câu chữ:

- **Tin lừa = lời yêu cầu × cái cớ.** Lời yêu cầu: chuyển tiền (phải có đối tượng là tiền/tài khoản — "nộp bài tập" không
  tính), đưa OTP/mật khẩu/thẻ/mã trên màn hình, bấm/cài link hay app, liên hệ số di động/Zalo/Telegram. Cái cớ: giả danh cơ
  quan/ngân hàng/nhân viên, dọa khóa/phạt/hạn giờ, quà/hoàn tiền/lãi cao/việc nhẹ, đòi phí trước mới cho nhận, người thân
  gặp nạn hoặc "đổi số mới", vay dễ, nhắc nợ, báo giao dịch lạ.
- **Lời kể nạn nhân = mất tiền/làm theo × hậu quả** (bị chặn/block, mất liên lạc, không rút được, không giao hàng, công ty
  đóng cửa, "làm theo hướng dẫn của một người…"). Câu tự phủ nhận ("tôi không bị lừa, chưa mất tiền") không tính.
- **Loại bỏ trước khi xét:** câu phủ định ("không chia sẻ OTP" — dừng ở dấu phẩy để giữ "nếu không phải bạn, hãy gọi 09…"),
  giả định cảnh báo ("nếu có ai yêu cầu…"), lời nhắc cảnh giác/tài liệu học, thông báo giao dịch đã xong.
- **Trang thu tiền duy nhất (giả định):** `thanhtoan.f1vay.vn`, tên miền chính thức `f1vay.vn`. Tin nhắc nợ — kể cả của đơn
  vị thu nợ được thuê — chỉ dẫn về trang này là **an toàn**; kèm tài khoản cá nhân, đòi OTP, hay tên miền nhái
  (`thanhtoan-f1vay.com`, `thanhtoan.f1vay.vn.xacminh.top`) vẫn là **lừa**.
- Nhận thêm đuôi tên miền hay dùng để lừa (`.info`, `.site`, `.online`, `.vip`, `.xyz`…); link lạ + bất kỳ cái cớ nào → nghi lừa.

## 3. Luật dự phòng: kết quả đo

Cách tránh "học tủ": mỗi vòng viết một bộ tin **mới**, **chấm trước khi sửa**; con số lần chấm đầu mới là năng lực thật.

| Bộ (chấm lần đầu, chưa sửa theo bộ đó) | Luật cũ: lừa · nhận ra nạn nhân · báo nhầm | Luật mới (lần đầu) |
|---|---|---|
| Bộ 1 — 40 tin | 9/16 · 1/10 · 7/14 | 16/16 · 8/10 · 1/14 |
| Bộ 2 — 39 tin, cố ý khó | 5/16 · 1/7 · 4/16 | 10/16 · 3/7 · 1/16 |
| Bộ 3 — 30 tin, mù | 5/10 · 1/6 · 6/14 | 8/10 · 4/6 · 0/14 |
| **Cộng 109 tin** | **19/42 · 3/23 · 17/44** | **34/42 · 15/23 · 2/44** |

**Bộ độc lập do Dũng viết (30 tin, kiểu người dùng KỂ LẠI một vụ — "có người tự nhận…, mình mới phát hiện…"),
chấm lần đầu:** luật mới chỉ bắt **0/10 tin lừa**, cảnh báo 3/10 và nhận ra 2/10 nạn nhân (báo nhầm 0/10); luật cũ 1/10 · 0/10.
→ Bằng chứng rõ luật đã **học tủ cách viết** của ba bộ tự viết. Đã bổ sung lớp "lời kể về vụ lừa" (dấu hiệu giả mạo/làm giả +
đòi tiền/mã/giấy tờ; người kể đã trả/mất rồi mới phát hiện; thủ đoạn tự thân như đòi mã thẻ quà tặng, thuê tài khoản hứng tiền).
Sau đó bộ của Dũng cũng thành bộ đã xem đề.

Sau khi vá (đến lượt bộ 100 ca bên dưới): **396/398** tin đúng trên tám bộ (frozen 30, novel 24, 105 tin báo bộ dữ liệu, ba bộ
tự viết, bộ 30 và bộ 100 của Dũng), khóa bằng `tests/test_shield_rule_corpora.py`. **Không dùng số này làm số trình bày** — đó là số sau khi đã xem đề.

**Phép thử độc lập thứ hai — bộ R30 do Dũng viết (30 tin mới, chấm trên `f790bc4`, chỉ luật):** cảnh báo **5/10 tin lừa**
(2 scam, 3 suspicious; 5 còn lại "chưa đủ căn cứ"), báo nhầm **2/10** tin hợp lệ, nhận ra **5/10** nạn nhân. Hai ca điển hình:
R30-17 hứa "nhân đôi tiền" rồi giục chuyển → chưa nhận ra; R30-14 tài liệu tập huấn chỉ *trích dẫn* "gửi mật khẩu cho tôi" →
bị kết luận lừa (luật mới chưa bỏ qua đoạn trong ngoặc kép).

**Phép thử độc lập thứ ba — 100 ca của Dũng (`Thien_La_100_test_case.csv`), chấm mù lần đầu trên `f790bc4`:** cảnh báo
**14/34 tin lừa (41%)**, cảnh báo 19/33 và nhận ra 16/33 nạn nhân (48%), **báo nhầm 5/33 (15%)**. Nguyên nhân chính:
- thiếu từ vựng mã bí mật ("mã đăng nhập ví", "mã khôi phục", "dãy số bảo mật sau thẻ", "mã cấp lại SIM", "ảnh hai mặt thẻ");
- chưa có loại **dụ bấm duyệt lệnh trừ tiền/khoản vay** ("bấm đồng ý trừ tiền thì tiền mới về ví");
- mạo danh nói kiểu khác ("dùng ảnh đại diện", "mượn tên", "xưng là"); lời kể nạn nhân kiểu "đã trao mã/trả tiền → bị chiếm,
  bị xóa tài khoản, có khoản chuyển mình không làm";
- **lỗi gốc: bỏ dấu làm "dùng" và "đừng" cùng thành `dung`** → câu "dùng ảnh…" bị coi là phủ định và xoá mất; tương tự "bất kỳ"
  ↔ "bắt ký", "xin trả lời" ↔ "xin trả".
Sau khi vá (bộ 100 ca thành bộ đã xem đề): lừa 33/34, nạn nhân 32/33, báo nhầm 0/33; hai ca còn sót **cố ý không vá từng câu**
(TL100-093, TL100-097).

### 3b. Đo trên bộ lớn mà luật KHÔNG được sửa theo

**(1) 720 tin sinh bằng script của Dũng** (`eval/run_shield_backend.py --count 720 --seed 20261203 --mode rules`; 3 nhãn × 5
mẫu câu × 12 dịch vụ × 4 câu mở đầu). Chấm theo tiêu chí chặt của Dũng (lừa phải cảnh báo **và** không gắn nạn nhân; hợp lệ
phải ra đúng `safe`):

| Nhãn | Kết quả |
|---|---|
| Tin lừa (240) | 240/240 cảnh báo, không gắn nhầm nạn nhân |
| Lời kể nạn nhân (240) | 240/240 cảnh báo; **nhận ra nạn nhân 192/240 (80%)** — hụt trọn 1 trong 5 mẫu câu |
| Tin hợp lệ (240) | **0 báo nhầm**, nhưng cả 240 ra "**chưa đủ căn cứ**" (luật không đủ tin để khẳng định an toàn) → theo tiêu chí chặt 0/240 |
| Tổng theo tiêu chí của Dũng | **432/720 (60%)** |

Lưu ý: mẫu câu cùng giọng văn với bộ 100 ca vừa dùng để sửa → 240/240 tin lừa có phần dễ.

**(2) Biến thể kiểu gõ chat** (`eval/shield_variants.py`, seed cố định): lấy 293 tin có nhãn (frozen, novel 24, ba bộ tự viết,
bộ 30 + bộ 100 của Dũng), biến thành 3 dạng luật chưa từng gặp — viết tắt chat (ko, dc, t, tk, ck, r…, có khi bỏ dấu/viết
thường), gõ sai (bỏ ký tự ngẫu nhiên, bỏ dấu câu), và cả hai:

| Dạng (293 tin) | Cảnh báo tin lừa | Nhận ra nạn nhân | Báo nhầm tin hợp lệ |
|---|---|---|---|
| Nguyên văn (đã xem đề) | 99% (107/108) | 99% (81/82) | 0% (0/103) |
| Viết tắt chat | 95% (103/108) | **70%** (57/82) | 5% (5/103) |
| Gõ sai | **81%** (87/108) | 93% (76/82) | 2% (2/103) |
| Viết tắt + gõ sai | **78%** (84/108) | **59%** (48/82) | 3% (3/103) |

**Đánh giá trung thực:** các con số 100% đều là trên bộ đã xem đề. Ba phép thử độc lập (lần đầu) cho luật bắt **0/10, 5/10,
14/34** tin lừa; với kiểu gõ khác, luật tụt còn **~80% tin lừa, ~60–70% nạn nhân**. Luật chỉ nên là lưới an toàn khi AI lỗi;
khi không chắc, giao diện báo "Chưa thể kết luận" chứ không báo "An toàn".

## 4. DeepSeek: kết quả đo (cùng mã, sau mọi bản sửa)

Lượt 1 (trước sửa prompt, 139 tin): hợp lệ 137/139, lừa 51/52, nạn nhân 33/33, báo nhầm **3/54**.
Lượt 2 (sau sửa prompt + sửa kiểm tra đầu ra):

| Bộ | Phản hồi hợp lệ | Lừa được cảnh báo | Nạn nhân được cảnh báo | Nhận ra nạn nhân | Báo nhầm | Trễ trung vị / p95 |
|---|---|---|---|---|---|---|
| frozen 30 | 30/30 | 10/10 | 10/10 | 10/10 | 0/10 | 3,5 / 4,5 giây |
| Bộ 1 — 40 | 40/40 | 16/16 | 10/10 | 10/10 | 0/14 | 2,7 / 3,6 giây |
| Bộ 2 — 39 | 38/39 | 15/16 | 7/7 | 7/7 | 0/16 | 3,0 / 3,8 giây |
| Bộ 3 — 30 | 30/30 | 10/10 | 6/6 | 5/6 | 0/14 | 3,2 / 4,3 giây |
| **Bộ của Dũng — 30** | **30/30** | **10/10** | **10/10** | **10/10** | **0/10** | 3,3 / 3,9 giây |
| **Cộng 169** | **168/169** | **61/62** | **43/43** | **42/43** | **0/64** | khoảng 3 giây |

Bộ 1 và Bộ 2 đo trước khi thêm câu prompt về nạn nhân bị chiếm tài khoản/giả chữ ký (frozen, Bộ 3, bộ của Dũng đo sau).
Bộ của Dũng lần đầu với AI (trước câu prompt đó): 30/30 hợp lệ, lừa 10/10, nạn nhân cảnh báo 8/10, nhận ra 7/10, báo nhầm 0/10.
Ca lừa duy nhất trượt (H2-002) là lỗi AI, luật dự phòng trả `scam` → hệ thống phối hợp **62/62**.

**Đọc đúng chỉ số "nhận ra nạn nhân"** (rà chéo cùng Dũng): 42/43 là độ phủ trên nhóm lời kể nạn nhân. AI còn gắn cờ nạn nhân
cho **5 tin thuộc nhóm lừa** (HOLDOUT-002, 004, 010, 023, 029 — đều là lời kể "có người định lừa nhưng mình **chưa trả**":
người bị nhắm tới, chưa phải nạn nhân) → cờ nạn nhân đúng **42/47 (89,4%)**. Con số 0/64 chỉ nói về báo nhầm trên tin hợp lệ.
Cả 5 đo sau khi thêm câu prompt về nạn nhân bị chiếm tài khoản/giả chữ ký → nên bổ sung prompt: "chưa trả/chưa mất gì thì
reporter_is_victim=false".

**Vận hành** (168 phản hồi hợp lệ): 172 lượt HTTP kể cả thử lại, **423.622 token (~2.500 token/tin)**, trễ trung vị **3,08 giây**,
p95 khoảng 4,2–4,3 giây (khác nhau do cách tính phân vị).

## 5. Lỗi của AI tìm được và đã sửa

**a) AIOutputError do bắt khớp y hệt danh sách số chưa xác minh — đã sửa.** 7/7 ca lỗi ở hai lượt đo cũ đều là tin có số
tài khoản thiếu tên ngân hàng; `validate_report` bắt model chép đúng loại/đoạn chữ dù danh sách luôn được tính lại từ văn bản.
Giờ chỉ từ chối khi model **bịa số** (số không phải số nhận tiền nào trong tin, vd lấy mã OTP — giữ test của Dũng).

**b) Mã ngân hàng và tổng đài — đã sửa** (truy bằng cách chạy lại có ghi lỗi kiểm tra):
- HO-003 "…Vietinbank": model ghi `VTB`/`ICB`, bảng chỉ nhận `CTG` → thêm mã/tên còn thiếu (Vietinbank, Agribank, SHB, HDBank,
  OCB, MSB, SeABank, Eximbank, LPBank); model để trống ngân hàng thì lấy theo văn bản; ghi **sai** ngân hàng vẫn bị từ chối.
  Chạy lại thật: 6/6 lần thành công.
- B3-023 tổng đài `1900 6868` bị model ghi là số điện thoại → bỏ chỉ báo đó thay vì hỏng cả lượt. Chạy lại: 3/3.

**c) Lời kể nạn nhân bị model chấm "safe" — đã sửa.** B3-013 (bị hack Facebook, bạn bè chuyển tiền): model chấm `safe` nhưng
đánh dấu nạn nhân → luật cấm "nạn nhân mà an toàn" từ chối, hỏng 3/4 lần. Giờ tự nâng lên `suspicious`. Chạy lại: 4/4.

**d) AI đa nghi với tin bình thường — đã sửa bằng prompt.** Trước: 3/54 báo nhầm (công ty gửi tài khoản công ty kèm hợp đồng,
em nhắc chị gửi lại tiền điện trả hộ, công an xã mời làm việc không đòi tiền). Sau: **0/64**.

**e) Chưa nhận ra nạn nhân bị chiếm tài khoản/giả chữ ký — đã sửa bằng prompt** (bộ của Dũng: nhận ra 7/10 → 10/10).

**Đã loại 1 tin khỏi bộ 2 (H2-022 — bị mượn CCCD rồi bị đòi nợ khoản "không hề vay"):** không xảy ra vì khoản vay bắt buộc
eKYC khuôn mặt chính chủ.

## 6. Kiểm thử

- Toàn bộ test: **549 passed**.
- `tests/test_shield_rule_corpora.py`: khóa 398 tin (gồm 2 bộ của Dũng, 2 ca còn sót ghi rõ) + trang thu tiền chính thức + câu cảnh báo không bị coi là yêu cầu.
- `tests/test_shield_contract_diagnosis.py`: ghi lệch số chưa xác minh, mã Vietinbank, tổng đài 1900, để trống/ghi sai ngân hàng,
  nạn nhân bị chấm safe.

## 7. Việc nên làm tiếp

1. Bộ thử độc lập mới do người khác viết, nhiều giọng văn hơn; script sinh của Dũng nên thêm mẫu câu (mỗi nhãn mới có 5).
2. Lưu nội dung lỗi kiểm tra (`grounding_error`) trong kết quả đo, để lần sau truy lỗi AI không phải chạy lại.

Kết quả từng tin: lượt 1 `ai_*.json` (`ai_heldout2.json` còn dòng H2-022 đã loại); lượt 2 `ai2_*.json` (cột `ai` = DeepSeek, `rules` = luật).
Chạy lại: `uv run python -X utf8 eval/eval_shield_novel.py <out.json> --cases eval/corpora/<bộ>.json --limit <n> --concurrency 3 --max-requests <2n+10> --max-tokens 1200000 --run`.
