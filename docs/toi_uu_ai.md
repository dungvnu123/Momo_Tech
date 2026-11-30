# Việc cần tối ưu phần AI (cập nhật 30/11/2026)

Phần luật + đồ thị đã chạm trần trên dữ liệu mô phỏng: 58/58 kẻ gian, báo nhầm 33/199.914, nạn nhân 24/28, chặn kịp
77/86 hồ sơ (960 triệu đồng) trước giải ngân. Chỗ còn yếu là **Thám tử AI**; Lá chắn AI đã tốt hơn luật nhưng chưa đo đủ.
Mọi số dưới đây đo bằng script trong [eval/](../eval/) — chạy lại được, key chỉ truyền qua biến môi trường.

## Cách đo (chạy lại đúng số)

```bash
uv run python -X utf8 build.py                      # DB demo sạch (đo Thám tử sẽ GHI ĐÈ bảng cases → build lại sau khi đo)
LLM_API_KEY=... LLM_MODEL_NAME=deepseek-flash uv run python -X utf8 eval/eval_shield_novel.py        # Lá chắn, 24 tin kiểu mới
LLM_API_KEY=... LLM_MODEL_NAME=deepseek-flash uv run python -X utf8 eval/eval_shield.py out.json     # Lá chắn, 105 tin báo
LLM_API_KEY=... LLM_MODEL_NAME=deepseek-flash uv run python -X utf8 eval/eval_investigator.py ai.jsonl  # Thám tử, song song 4 ca
uv run python -X utf8 eval/score_ai.py ai.jsonl     # chấm Thám tử so với đáp án mô phỏng
```

`eval_investigator.py` chạy tiếp được nếu bị ngắt (bỏ qua ca đã có trong file kết quả). Đo xong nhớ `build.py` lại.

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
