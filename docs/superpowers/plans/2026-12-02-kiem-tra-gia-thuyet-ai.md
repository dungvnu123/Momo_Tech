# Kiểm tra giả thuyết — phần AI

<!-- path: docs/superpowers/plans/2026-12-02-kiem-tra-gia-thuyet-ai.md -->

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Phạm vi đã chốt sau review (02/12/2026):** chỉ làm một luồng hoàn chỉnh **"Bỏ thử IP → xem kết quả → AI giải thích"**.
> Tự phản biện cho mọi lượt điều tra thường + luật chặn trong `validate_case` → **để sau** (mục cuối).
> Phần backend + giao diện **đã xong** — xem `2026-12-02-kiem-tra-gia-thuyet-backend.md`.

**Goal:** Sau khi nhân viên bỏ thử một dấu hiệu, bấm **"Để AI giải thích"** → Thám tử AI phân tích lại **chỉ bằng bằng chứng còn hiệu
lực** và trả lời: nhận định trước/sau, bằng chứng độc lập nào còn đứng (dẫn mã bản ghi), ai cần đánh giá lại, cần bổ sung gì.

**Architecture:** Đầu vào chính là kết quả backend đã tính sẵn `robustness.what_if(...)` (tín hiệu sau khi bỏ, nhóm còn lại,
hồ sơ bị tách, câu hỏi xác minh). Agent chạy với `BackendAgentTools` ở **chế độ bản sao**: không chỉ che trường IP mà **thay luôn
mọi thứ suy ra từ IP** bằng bản tính lại. Lượt chạy đi qua hạ tầng `investigation-runs`, lưu riêng, gắn đúng phiên bản gốc đang so sánh.

**Tech Stack:** DeepSeek qua adapter hiện có, BaseAgent, Pydantic, unittest với phản hồi giả lập (không gọi API thật trong test).

**Mốc Thám tử AI hiện tại** (system_design 8b, 43 ca): 25/58 kẻ gian, báo nhầm 20 vô hại, 7 nạn nhân bị coi là gian.

---

### Task 1: Chế độ bản sao cho công cụ của agent — tính lại, không chỉ che

**Files:** Modify `app/backend/agent_tools.py`; Test `tests/test_agent_tools_whatif.py`

- [ ] `BackendAgentTools(store, alert, *, whatif=None)` — `whatif` là dict trả từ `robustness.what_if` (backend gọi sẵn).
- [ ] Khi có `whatif`, **thay** (không chỉ ẩn):
  - Tín hiệu cụm trong `read_case_snapshot` / ngữ cảnh cụm → `whatif["after"]["signals"]`.
  - Lý do sàng lọc / tiêu đề / `reason` của cảnh báo (vd "Tổ hợp tín hiệu: ekyc, ip_block") → `whatif["after"]["reason"]`
    (lý do này được tính từ IP nên không được lọt vào agent).
  - `tech_profile` / `get_application`: ẩn `ip`, `ip_type` và cờ `ip_block`, `home_ip_burst` (họ lấy từ `robustness.FAMILIES[family]`).
  - `related_applications`: liên kết thuộc họ bị bỏ → rỗng + `note: "Đã bỏ dấu hiệu này trong bản thử"`.
  - Kết luận cũ (phiên bản gốc) chỉ đưa vào **đầu vào so sánh**, gắn nhãn rõ "nhận định gốc — có dùng dấu hiệu đã bỏ";
    không đưa như bằng chứng.
- [ ] Không đụng dữ liệu gốc: chỉ biến đổi ở lớp trả kết quả tool.
- [ ] Test: với `drop=ip`, không tool nào trả chuỗi IP, `ip_block`, `home_ip_burst` (quét toàn bộ JSON trả về); `money_flow`,
  `reports_mentioning`, `timeline` trả y như không có `whatif`.

### Task 2: Lượt chạy "phân tích thử" lưu riêng, gắn phiên bản gốc

**Files:** Modify `app/backend/http/alerts.py` (`POST /api/alerts/{aid}/what-if-runs` body `{"drop":"ip"}`),
`app/backend/cases/runs.py`; Test `tests/test_whatif_runs.py`

- [ ] Backend gọi `alert_links` + `robustness.what_if` (đã có) → truyền vào agent.
- [ ] Run lưu `kind="what_if"`, `drop`, **`base_version_id`** (phiên bản kết quả gốc mới nhất tại lúc bấm). Không tạo `case_versions`,
  không đổi `alerts`, `cases`. Test đếm trước/sau.
- [ ] Quyền như điều tra (`investigator`), rate-limit 12/phút. Thiếu `LLM_API_KEY` → Task 4.
- [ ] Giao diện (phần mình làm khi API xong): nút **"Để AI giải thích"** trong khối `#whatif` sau khi chọn chip, stream tiến trình như nút
  Điều tra, hiện kết quả ngay dưới bảng Trước/Sau.

### Task 3: Prompt lượt thử

**Files:** Create `app/agents/investigation/prompts/what_if.md` (tiếng Việt; Python chỉ ghép biến)

- [ ] Yêu cầu agent:
  1. Nhận định gốc dựa vào những gì (đầu vào so sánh).
  2. Giả sử `<dấu hiệu>` chỉ là trùng hợp (`<giải thích vô hại>` từ catalog) — tìm bằng chứng **độc lập** còn lại (thiết bị, dòng tiền,
     tin báo, thời gian…), mỗi ý dẫn mã bản ghi.
  3. Kết luận sau: giữ / hạ xuống "chưa đủ thông tin" / tăng nếu thấy bằng chứng mới.
  4. Hồ sơ cần đánh giá lại (bắt đầu từ `whatif["detached"]`) + thông tin cần bổ sung (câu hỏi catalog, được thêm câu riêng).
- [ ] Tin báo: không coi là tự động đúng — nêu rõ tin báo nào, đã đối chiếu chưa.
- [ ] Schema kết quả lượt thử: `before_role`/`after_role` theo hồ sơ, `independent_evidence: list[str]` (mã đã đọc; mã bịa bị lọc
  bằng cơ chế hiện có), `missing_information`.

### Task 4: Bản luật dự phòng (không có key)

**Files:** Create `app/backend/mock_ai/whatif.py`; Test `tests/test_mock_whatif.py`

- [ ] Sinh lời giải thích từ `whatif`: "Khi bỏ <nhãn>: <còn/không còn> căn cứ; bằng chứng độc lập: …; cần đánh giá lại: …; nên hỏi: …".
  `mode="rule"`. Demo không chết khi DeepSeek lỗi.

### Task 5: Kiểm tra hai tình huống (bắt buộc)

- [ ] **Bỏ IP → thiếu căn cứ:** C00008 (và C00010, C00011, C00017, C00021 — đều vô hại). AI phải kết luận "chưa đủ thông tin", nêu HS90207
  cần đánh giá lại, không bịa bằng chứng IP.
- [ ] **Bỏ IP → vẫn còn căn cứ độc lập:** C00013 (trại SIM + VPN). AI giữ nhận định, dẫn lô SIM / máy giả lập / eKYC / quá hạn kỳ đầu.
- [ ] Ghi số lần đúng, token và thời gian mỗi lượt vào `docs/system_design.md` 8e (chung với số backend).
- [ ] Toàn bộ test (mốc **469 passed**): `unset VIRTUAL_ENV; LLM_API_KEY= THIENLA_PASSWORD= THIENLA_SECRET= DEMO_PIN= DEMO_AUTOFILL= THIENLA_BEHIND_PROXY= uv run --with pytest python -m pytest -q`

---

## Để sau (đã thống nhất không làm trước)

- Tự phản biện trong **mọi** lượt điều tra thường (`alternative_explanations` trong schema + luật chặn trong `validate_case`).
  Nếu làm: phải đo lại trên đúng 43 ca 8b; giảm số kẻ gian bắt được thì không bật (bài học 8d: 25 → 9/58).
- Hỏi AI cho nhóm dấu hiệu khác ngoài IP (backend đã hỗ trợ đủ 10 nhóm, chỉ cần mở trên giao diện).
