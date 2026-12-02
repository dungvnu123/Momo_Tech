# Kiểm tra giả thuyết — phần AI

<!-- path: docs/superpowers/plans/2026-12-02-kiem-tra-gia-thuyet-ai.md -->

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Phạm vi đã chốt sau review (02/12/2026):** chỉ làm một luồng hoàn chỉnh **"Bỏ thử IP → xem kết quả → AI giải thích"**.
> Tự phản biện cho mọi lượt điều tra thường + luật chặn trong `validate_case` → **để sau** (mục cuối).
> Phần backend + giao diện **đã xong** — xem `2026-12-02-kiem-tra-gia-thuyet-backend.md`.

> **Cập nhật triển khai:** đã nối tool snapshot, prompt, phiên chạy riêng, bản luật dự phòng và nút AI.
> Migration **11** thêm metadata phiên thử; server tự nâng cấp khi khởi động trên DB đã có.
> Kết quả thử chỉ nằm trong `investigation_runs`/`investigation_events`, không ghi vào kết luận,
> phiên bản hay xác minh gốc. Phần dưới giữ các ca demo thật để chạy khi có DB/model phù hợp.

**Goal:** Sau khi nhân viên bỏ thử một dấu hiệu, bấm **"Để AI giải thích"** → Thám tử AI phân tích lại **chỉ bằng bằng chứng còn hiệu
lực** và trả lời: nhận định trước/sau, bằng chứng độc lập nào còn đứng (dẫn mã bản ghi), ai cần đánh giá lại, cần bổ sung gì.

**Architecture:** Đầu vào chính là kết quả backend đã tính sẵn `robustness.what_if(...)` (tín hiệu sau khi bỏ, nhóm còn lại,
hồ sơ bị tách, câu hỏi xác minh). Agent chạy với `BackendAgentTools` ở **chế độ bản sao**: không chỉ che trường IP mà **thay luôn
mọi thứ suy ra từ IP** bằng bản tính lại. Lượt chạy đi qua hạ tầng `investigation-runs`, lưu riêng, gắn đúng phiên bản gốc đang so sánh.

**Tech Stack:** DeepSeek qua adapter hiện có, BaseAgent, Pydantic, unittest với phản hồi giả lập (không gọi API thật trong test).

**Mốc lịch sử của Thám tử AI** (system_design 8b, 43 ca): 25/58 kẻ gian, báo nhầm 20 vô hại, 7 nạn nhân bị coi là gian.
Đây không phải kết quả đo lại sau thay đổi này.

---

### Task 1: Chế độ bản sao cho công cụ của agent — tính lại, không chỉ che

**Files:** Modify `app/backend/agent_tools.py`; Test `tests/test_agent_tools_whatif.py`

- [x] `BackendAgentTools(store, alert, *, whatif=None)` — `whatif` là dict trả từ `robustness.what_if` (backend gọi sẵn).
- [x] Khi có `whatif`, **thay** (không chỉ ẩn):
  - Tín hiệu cụm trong `read_case_snapshot` / ngữ cảnh cụm → `whatif["after"]["signals"]`.
  - Lý do sàng lọc / tiêu đề / `reason` của cảnh báo (vd "Tổ hợp tín hiệu: ekyc, ip_block") → `whatif["after"]["reason"]`
    (lý do này được tính từ IP nên không được lọt vào agent).
  - `tech_profile` / `get_application`: ẩn `ip`, `ip_type` và cờ `ip_block`, `home_ip_burst` (họ lấy từ `robustness.FAMILIES[family]`).
  - `related_applications`: liên kết thuộc họ bị bỏ → rỗng + `note: "Đã bỏ dấu hiệu này trong bản thử"`.
  - Kết luận cũ (phiên bản gốc) chỉ đưa vào **đầu vào so sánh**, gắn nhãn rõ "nhận định gốc — có dùng dấu hiệu đã bỏ";
    không đưa như bằng chứng.
- [x] Không đụng dữ liệu gốc: chỉ biến đổi ở lớp trả kết quả tool; lọc đầu vào trước khi tính technical profile, tín hiệu vai trò và summary.
- [x] Test: với `drop=ip`, không tool nào trả chuỗi IP, `ip_block`, `home_ip_burst` (quét toàn bộ JSON trả về); `money_flow`,
  `reports_mentioning`, `timeline` trả y như không có `whatif`.

### Task 2: Lượt chạy "phân tích thử" lưu riêng, gắn phiên bản gốc

**Files:** Modify `app/backend/http/alerts.py` (`POST /api/alerts/{aid}/what-if-runs` body `{"drop":"ip"}`),
`app/backend/cases/runs.py`; Test `tests/test_whatif_runs.py`

- [x] Backend gọi `alert_links` + `robustness.what_if` (giữ cả đường nối qua tin báo) → truyền vào agent.
- [x] Run lưu `kind="what_if"`, `drop`, **`base_version_id`** (phiên bản kết quả gốc mới nhất tại lúc bấm). Không tạo `case_versions`,
  không đổi `alerts`, `cases`. Test đếm trước/sau.
- [x] Quyền như điều tra (`investigator`), rate-limit 12/phút. Thiếu `LLM_API_KEY` → Task 4.
- [x] Giao diện: nút **"Nhờ AI đánh giá lại khi bỏ IP"** trong khối `#whatif` sau khi chọn chip, stream tiến trình như nút
  Điều tra, hiện kết quả ngay dưới bảng Trước/Sau.

### Task 3: Prompt lượt thử

**Files:** Create `app/agents/investigation/prompts/what_if.md` (tiếng Việt; Python chỉ ghép biến)

- [x] Yêu cầu agent (nối vào prompt thực dùng của web, giữ nguyên schema điều tra thường):
  1. Nhận định gốc dựa vào những gì (đầu vào so sánh).
  2. Giả sử `<dấu hiệu>` chỉ là trùng hợp (`<giải thích vô hại>` từ catalog) — tìm bằng chứng **độc lập** còn lại (thiết bị, dòng tiền,
     tin báo, thời gian…), mỗi ý dẫn mã bản ghi.
  3. Kết luận sau: giữ / hạ xuống "chưa đủ thông tin" / tăng nếu thấy bằng chứng mới.
  4. Hồ sơ cần đánh giá lại (bắt đầu từ `whatif["detached"]`) + thông tin cần bổ sung (câu hỏi catalog, được thêm câu riêng).
- [x] Tin báo: không coi là tự động đúng — nêu rõ tin báo nào, đã đối chiếu chưa.
- [x] Schema kết quả riêng tại `app/agents/investigation/whatif.py`: `application_comparisons` chứa
  `before_role`/`after_role`, `independent_evidence: list[Evidence]` chứa `source` + `record_ids` và
  `missing_information`. Bằng chứng được lấy từ kết quả đã qua kiểm tra nguồn, độ phủ và quy thuộc hồ sơ của agent.

### Task 4: Bản luật dự phòng (không có key)

**Files:** Create `app/backend/mock_ai/whatif.py`; Test `tests/test_mock_whatif.py`

- [x] Sinh lời giải thích từ `whatif`: "Khi bỏ <nhãn>: <còn/không còn> căn cứ; cần đánh giá lại: …; nên hỏi: …".
  `mode="rule"`. Khi thiếu key hoặc DeepSeek lỗi, giữ vai trò sau là chưa xác định và không tự tạo mã bằng chứng độc lập.

### Task 5: Kiểm tra hai tình huống (bắt buộc)

- [ ] **Bỏ IP → thiếu căn cứ:** C00008 (và C00010, C00011, C00017, C00021 — đều vô hại). AI phải kết luận "chưa đủ thông tin", nêu HS90207
  cần đánh giá lại, không bịa bằng chứng IP.
- [ ] **Bỏ IP → vẫn còn căn cứ độc lập:** C00013 (trại SIM + VPN). AI giữ nhận định, dẫn lô SIM / máy giả lập / eKYC / quá hạn kỳ đầu.
- [ ] Ghi số lần đúng, token và thời gian mỗi lượt vào `docs/system_design.md` 8e (chung với số backend).
- [x] Toàn bộ unittest: **501 tests passed** trên PostgreSQL kiểm thử cô lập; không gọi API model.
- [x] `tests/browser_whatif.py`: trình duyệt Edge thật kiểm POST/SSE, phiên bản gốc, so vai trò,
  bản luật dự phòng, dữ liệu gốc giữ nguyên và màn hình 390px không tràn.

Kiểm thử mới dùng phản hồi provider giả lập, không gọi API model: `test_agent_tools_whatif.py`,
`test_whatif_integration.py`, `test_mock_whatif.py`, `realtime/test_whatif_runs.py`.
Trên PowerShell có thể dùng `.venv/Scripts/python.exe -m unittest discover -s tests` với các biến
key/mật khẩu demo để rỗng và `TEST_DATABASE_URL` trỏ DB test riêng. Số đo model thật chưa được cập nhật.

---

## Để sau (đã thống nhất không làm trước)

- Tự phản biện trong **mọi** lượt điều tra thường (`alternative_explanations` trong schema + luật chặn trong `validate_case`).
  Nếu làm: phải đo lại trên đúng 43 ca 8b; giảm số kẻ gian bắt được thì không bật (bài học 8d: 25 → 9/58).
- Hỏi AI cho nhóm dấu hiệu khác ngoài IP (backend đã hỗ trợ đủ 10 nhóm, chỉ cần mở trên giao diện).
