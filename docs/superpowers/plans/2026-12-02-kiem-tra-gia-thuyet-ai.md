# Kiểm tra giả thuyết — phần AI

<!-- path: docs/superpowers/plans/2026-12-02-kiem-tra-gia-thuyet-ai.md -->

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Khi nhân viên bỏ thử một dấu hiệu (vd "Chung IP"), Thám tử AI phân tích lại **trên bản sao chỉ còn bằng chứng khác** và
trả lời: nhận định trước/sau, bằng chứng độc lập nào còn đứng, ai cần đánh giá lại, cần bổ sung thông tin gì. Đồng thời agent
khi điều tra bình thường phải **tự phản biện**: không gán `suspected_participant` nếu căn cứ chỉ là một họ tín hiệu có thể giải thích vô hại.

**Architecture:** Dựa trên phần backend (`2026-12-02-kiem-tra-gia-thuyet-backend.md`, cần xong Task 1–5 trước): `robustness.py`
(họ tín hiệu, `what_if`, `link_keys`) và `prompts/benign_explanations.json`. Phần AI thêm (1) chế độ **bản sao** cho
`BackendAgentTools` — ẩn bằng chứng thuộc họ bị bỏ; (2) một lượt chạy agent kiểu `challenge` đi qua hạ tầng
`investigation-runs` sẵn có; (3) trường kết quả + luật kiểm tra trong schema; (4) bản luật dự phòng khi không có key.

**Tech Stack:** DeepSeek qua adapter hiện có, LangGraph/BaseAgent, Pydantic schema, unittest với phản hồi giả lập (không gọi API thật trong test).

**Mốc đo hiện tại của Thám tử AI** (system_design 8b, 43 ca): bắt 25/58 kẻ gian, báo nhầm 20 vô hại, **7 nạn nhân bị coi là gian**,
nhận ra 2/28 nạn nhân. Mục tiêu tính năng: **giảm báo nhầm + nạn nhân bị coi là gian, không giảm số kẻ gian bắt được.**

**Nguyên tắc:** lượt thử không ghi đè kết luận gốc (lưu thành run riêng, không tạo `case_versions` mới cho cảnh báo); AI vẫn chỉ
gợi ý + giải thích, không phán quyết; mỗi nhận định dẫn mã bản ghi như hiện nay.

---

### Task 1: Chế độ bản sao cho công cụ của agent

**Files:**
- Modify: `app/backend/agent_tools.py` (`BackendAgentTools.__init__`, `call`)
- Test: `tests/test_agent_tools_whatif.py`

- [ ] Thêm tham số `exclude_family: str | None`. Khi có:
  - `tech_profile` / `get_application`: che trường thuộc họ (vd họ `ip` → ẩn `ip`, `ip_type`, cờ `ip_block`, `home_ip_burst`).
  - `related_applications(relation=...)`: relation thuộc họ bị bỏ → trả rỗng kèm `note: "Đã bỏ dấu hiệu này trong bản thử"`.
  - `read_case_snapshot` / tín hiệu cụm: lọc bỏ cờ của họ.
- [ ] Không đụng dữ liệu gốc: chỉ lọc ở lớp trả kết quả tool.
- [ ] Test: với họ `ip`, không tool nào trả về giá trị IP của hồ sơ; các tool khác (money_flow, reports_mentioning, timeline) trả y như cũ.

### Task 2: Lượt chạy "challenge" (phân tích thử)

**Files:**
- Modify: `app/backend/http/alerts.py` — `POST /api/alerts/{aid}/what-if-runs` body `{"drop": "ip"}`
- Modify: `app/backend/cases/runs.py` (thêm `kind="challenge"` + `drop`)
- Test: `tests/test_whatif_runs.py`

- [ ] Tái dùng hàng đợi/stream của `investigation-runs` (theo dõi tiến trình như nút Điều tra hiện có).
- [ ] Đầu vào cho agent: kết luận gốc (phiên bản mới nhất), kết quả `what_if` của backend (nhóm còn lại, hồ sơ bị tách,
  câu hỏi xác minh), mô tả giải thích vô hại của họ bị bỏ, và tools ở chế độ bản sao (Task 1).
- [ ] Kết quả lưu vào run, **không** tạo `case_versions` mới, không đổi `alerts`. Test: đếm `case_versions` trước/sau = nhau.
- [ ] Rate-limit như điều tra (12/phút); thiếu `LLM_API_KEY` → dùng bản luật (Task 5), ghi `mode`.

### Task 3: Prompt cho lượt thử + tự phản biện khi điều tra thường

**Files:**
- Create: `app/agents/investigation/prompts/challenge.md`
- Modify: `app/agents/investigation/prompt.md` (đoạn "Thử giải thích vô hại trước…", dòng ~26)
- Modify: `app/agents/investigation/prompts/messages.json` nếu cần chuỗi mới

- [ ] `challenge.md` (tiếng Việt, đúng quy ước: nội dung trong .md, Python chỉ ghép biến). Yêu cầu agent:
  1. Nêu nhận định gốc dựa vào những gì.
  2. Giả sử dấu hiệu `<họ>` chỉ là trùng hợp (`<giải thích vô hại>`), tìm bằng chứng **độc lập** còn lại (thiết bị, dòng tiền, tin báo, thời gian…).
  3. Kết luận sau: giữ / hạ xuống "chưa đủ thông tin" / tăng nếu có bằng chứng mới; mỗi ý dẫn mã bản ghi.
  4. Liệt kê hồ sơ cần đánh giá lại và thông tin cần bổ sung (dùng câu hỏi trong catalog, được thêm câu riêng).
- [ ] `prompt.md`: biến câu "Thử giải thích vô hại trước" thành bước bắt buộc có cấu trúc — trước khi gán `suspected_participant`,
  với mỗi họ tín hiệu đang dùng làm căn cứ, ghi một mục `alternative_explanations` (Task 4).

### Task 4: Schema kết quả + luật kiểm tra

**Files:** Modify `app/agents/investigation/schemas.py`, `app/backend/agent_tools.py::validate_case`; Test `tests/test_investigation_schema.py`

- [ ] Thêm vào kết quả:

```python
class AlternativeExplanation(BaseModel):
    family: Literal["ip", "device", "reference", "recipient", "sim", "ekyc", "simo"]
    benign_story: str                 # vd "5 người ở chung nhà trọ, dùng chung Wi-Fi"
    ruled_out_by: list[str] = []      # mã bản ghi loại trừ khả năng vô hại; rỗng = chưa loại trừ
    missing_information: list[str] = []
```

  Kết quả lượt thử thêm `before_role` / `after_role` theo hồ sơ và `independent_evidence: list[str]` (mã bản ghi).
- [ ] Luật trong `validate_case` (cùng kiểu luật bảo vệ nạn nhân `protect_victim`):
  hồ sơ gán `suspected_participant` mà **mọi** `alternative_explanations` của nó có `ruled_out_by` rỗng, và cảnh báo là
  `fragile` (backend `robustness`) → `ValueError` → vòng sửa schema sẵn có yêu cầu agent bổ sung bằng chứng hoặc đổi vai trò thành
  `undetermined` kèm `missing_information`.
- [ ] `ruled_out_by` chỉ nhận mã có trong bằng chứng đã đọc (dùng lại cơ chế lọc mã tự đặt hiện có).
- [ ] Test: ca fragile + suspected không có `ruled_out_by` → lỗi; có mã hợp lệ → qua; mã bịa → bị lọc rồi lỗi.

### Task 5: Bản luật dự phòng (không có key)

**Files:** Modify `app/backend/mock_ai/` (file mới `whatif.py`); Test `tests/test_mock_whatif.py`

- [ ] Từ kết quả `what_if` của backend, sinh lời giải thích theo mẫu: "Khi bỏ <họ>: <còn/không còn> căn cứ; bằng chứng độc lập
  còn lại: …; cần đánh giá lại: …; nên hỏi: …". `mode="rule"`. Demo vẫn chạy khi DeepSeek lỗi/hết hạn.

### Task 6: Đo hiệu quả (bắt buộc trước khi nói con số với giám khảo)

**Files:** script trong `app/ai/evaluation/` (theo kiểu các script đo 8b)

- [ ] Chạy lại Thám tử AI trên **đúng 43 ca** của 8b, bản có tự phản biện (Task 3–4) vs bản cũ: kẻ gian bắt được, báo nhầm vô hại,
  nạn nhân bị coi là gian, số ca hết 12 lượt tool, token/ca.
- [ ] Chạy lượt thử bỏ IP trên 6 cụm có IP: AI có hạ đúng 5 cụm vô hại về "chưa đủ thông tin" và giữ C00013 không?
- [ ] Nếu tự phản biện làm **giảm kẻ gian bắt được** → không bật mặc định (như lần thử "giả thuyết của luật" ở 8d: 25 → 9/58, đã bỏ);
  chỉ giữ lượt thử theo nút bấm.
- [ ] Ghi kết quả + chi phí vào `docs/system_design.md` mục 8e (chung với số backend).

### Task 7: Kiểm tra cuối

- [ ] Test adapter dùng phản hồi giả lập: `uv run python -m unittest discover -s tests -p test_deepseek.py -v`.
- [ ] Toàn bộ test (mốc 454 passed) — lệnh trong plan backend Task 8.
- [ ] Demo tay có key: C00008 → bấm "Để AI giải thích" sau khi bỏ IP → AI nêu "chỉ còn eKYC bất thường, chưa đủ căn cứ; hỏi cùng nơi
  làm việc?"; C00013 → AI giữ nhận định nhờ máy giả lập + lô SIM.
