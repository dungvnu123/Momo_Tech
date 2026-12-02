# Kiểm tra giả thuyết — phần Backend

<!-- path: docs/superpowers/plans/2026-12-02-kiem-tra-gia-thuyet-backend.md -->

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Nhân viên chọn một dấu hiệu của cảnh báo (bản tối thiểu: "Chung IP"), bấm "Thử phân tích khi bỏ dấu hiệu này" → hệ thống
phân tích lại **trên bản sao** chỉ với bằng chứng còn lại, trả kết quả trước/sau. Dữ liệu và kết quả gốc **không đổi**. Mọi cảnh báo
cũng được tự chấm **độ vững** (Vững / Mong manh) để nhân viên biết cảnh báo nào cần xác minh trước khi xử lý khách.

**Architecture:** Module thuần `app/backend/evidence/robustness.py` (không I/O, không AI) nhận các hồ sơ của cảnh báo + liên kết +
tín hiệu, bỏ một họ tín hiệu, tính lại nhóm liên kết (union-find) và chạy lại đúng luật sàng lọc `mock_ai.triage_clusters`. Hai API
chỉ đọc trong `app/backend/http/alerts.py`. Phần AI (agent giải thích trên bản sao) nằm ở plan riêng
`2026-12-02-kiem-tra-gia-thuyet-ai.md` và gọi lại module này.

**Tech Stack:** Python 3.12, FastAPI, Postgres (đọc), unittest. Không thêm thư viện.

**Số đo làm mốc nghiệm thu** (đo 02/12/2026 trên DB local sau `build.py`, cảnh báo mới nhất mỗi cụm, 31 cụm):

| Cụm thật sự là | Số cụm | Mong manh (bỏ 1 tín hiệu là hết căn cứ) |
|---|---|---|
| Vô hại | 18 | 17 |
| Có nạn nhân | 4 | 0 |
| Đường dây gian lận | 9 | 3 |

- Bỏ IP: 6 cụm có IP → 5 hết căn cứ (C00008, C00010, C00011, C00017, C00021 — **đều vô hại**); C00013 (trại SIM + VPN, 12 hồ sơ) vẫn đủ căn cứ.
- Đây là mốc ở **mức tín hiệu**. Sau khi Task 3 tính lại nhóm liên kết, số có thể đổi — ghi lại số mới, không ép khớp.

**Nguyên tắc:** chỉ đọc; không sửa `alerts`, `cases`, `case_versions`. Mong manh ≠ vô hại (3/9 đường dây thật cũng mong manh)
→ không tự hạ cảnh báo, chỉ gắn nhãn "cần xác minh thêm".

---

### Task 1: Họ tín hiệu (signal family) — một nơi định nghĩa

**Files:**
- Create: `app/backend/evidence/robustness.py`
- Test: `tests/test_robustness.py`

Một "dấu hiệu" nhân viên chọn = một họ gồm **cờ tín hiệu** (tên trong `alerts.signals`, sinh từ `app/engine/engine.py::evaluate`)
và **loại liên kết** (khoá trong đồ thị cảnh báo `alerts.py::alert_detail`: `dev`, `ref`, `ip`, `sim`, `rcv`, `rpt`).

- [ ] Khai báo hằng `FAMILIES` (tên tiếng Việt hiển thị lấy từ file prompts JSON như các nhãn khác, không viết cứng trong code):

```python
FAMILIES = {
    "ip":        {"signals": {"ip_block", "home_ip_burst"},      "links": {"ip"}},
    "device":    {"signals": {"device_hub"},                      "links": {"dev"}},
    "reference": {"signals": {"ref_hub"},                         "links": {"ref"}},
    "recipient": {"signals": {"shared_recipient", "fast_out_stranger"}, "links": {"rcv"}},
    "sim":       {"signals": {"sim_block"},                       "links": {"sim"}},
    "ekyc":      {"signals": {"ekyc", "emulator"},                "links": set()},
    "simo":      {"signals": {"simo"},                            "links": set()},
}
```

- [ ] Bản tối thiểu cho UI chỉ mở `"ip"`; các họ còn lại dùng cho chấm độ vững (Task 4). Tin báo (`rpt`) **không** cho bỏ:
  tin báo là bằng chứng trực tiếp, không phải trùng hợp.
- [ ] Test: mọi tên tín hiệu mà `engine.evaluate` có thể sinh đều thuộc đúng một họ (đọc danh sách khoá của dict `signals` trong engine).

### Task 2: Ablation mức tín hiệu (khớp số mốc)

**Files:** `app/backend/evidence/robustness.py`, `tests/test_robustness.py`

- [ ] Hàm thuần:

```python
def triage(signals: list[str], n_reports: int) -> dict:
    """Gọi đúng mock_ai.triage_clusters — không chép lại luật."""

def drop_signals(signals, n_reports, family) -> dict:
    """{'before': triage(...), 'after': triage(signals - family), 'removed': [...], 'remaining': [...]}"""

def robustness(signals, n_reports) -> dict:
    """Bỏ lần lượt từng họ có mặt. label='fragile' nếu có họ nào bỏ đi làm decision investigate → skip
    và n_reports == 0; ngược lại 'solid'. Trả critical_families."""
```

- [ ] Test với dữ liệu cố định (không cần DB):
  - `["ekyc","ip_block"], 0` → bỏ `ip` → `skip`; label `fragile`, critical gồm `ip` và `ekyc`.
  - `["ekyc","emulator","fpd_cluster","ip_block","sim_block"], 0` (C00013) → bỏ `ip` vẫn `investigate`; label `solid`.
  - Có `n_reports > 0` → luôn `solid` (tin báo giữ cảnh báo).
- [ ] Script đo `app/ai/evaluation/robustness_eval.py` (theo kiểu các script đo hiện có): đọc cảnh báo mới nhất mỗi `cid`,
  chấm nhãn, đối chiếu `data/ground_truth.json` (chỉ để chấm). In đúng bảng mốc ở trên. **Phải ra 17/18 · 0/4 · 3/9 và 5/6 với IP.**

### Task 3: Bản sao đồ thị — tính lại nhóm khi bỏ liên kết

**Files:**
- Modify: `app/backend/http/alerts.py` — tách phần dựng `keys` trong `alert_detail` ra hàm dùng chung
- Modify: `app/backend/evidence/robustness.py`
- Test: `tests/test_robustness.py`

- [ ] Tách khối dựng `keys` (dòng ~105–131 hiện tại: thiết bị, tham chiếu, dải IP, lô SIM, nơi nhận chung, tin báo) thành
  `link_keys(tools, alert) -> dict[(kind, value), set[app_id]]` trong `app/backend/evidence/`. `alert_detail` gọi lại hàm này —
  **đồ thị hiển thị phải y hệt trước** (test so JSON `graph` trước/sau refactor trên 1 cảnh báo mẫu).
- [ ] `split_groups(app_ids, keys, drop_links) -> list[set[app_id]]`: union-find trên các khoá còn lại (khoá có ≥ 2 hồ sơ).
- [ ] Mở rộng `drop_signals` → `what_if(alert, keys, family)` trả thêm:
  - `groups_after`: các nhóm còn dính nhau và **bằng chứng độc lập nối họ** (loại liên kết còn lại).
  - `detached`: hồ sơ bị tách khỏi cụm (chỉ dính nhờ họ đã bỏ) → "cần đánh giá lại".
  - `missing_information`: câu hỏi xác minh của họ đã bỏ (lấy từ catalog ở Task 5).
- [ ] Test: cụm 3 hồ sơ, A–B nối bằng IP, B–C nối bằng thiết bị → bỏ IP: nhóm `{B,C}`, `detached=[A]`.

### Task 4: API chỉ đọc

**Files:** Modify `app/backend/http/alerts.py`; Test `tests/test_robustness_api.py`

- [ ] `GET /api/alerts/{aid}/robustness` → `{label, critical_families, families:[{family, decision_after}]}`. Rẻ (không AI).
- [ ] `GET /api/alerts/{aid}/what-if?drop=ip` → kết quả `what_if`. `drop` ngoài `FAMILIES` hoặc là `rpt` → 422.
  Cảnh báo `kind='transfer'`/`application` (1 hồ sơ, không có cụm) → 409 "Cảnh báo này không có dấu hiệu nhóm để thử bỏ".
- [ ] Cùng quyền với `GET /api/alerts/{aid}` (cần đăng nhập đội rủi ro); rate-limit mặc định.
- [ ] `GET /api/alerts` thêm trường `robustness` (chỉ mức tín hiệu, tính từ cột `signals` + `n_reports` — không truy vấn thêm) để hàng đợi gắn nhãn.
  Thêm filter `?fragile=true`.
- [ ] Test: 401 khi chưa đăng nhập; C00008 → `fragile`; C00013 → `solid`; gọi 2 lần → bảng `alerts`, `cases` không đổi (đếm/hash trước-sau).

### Task 5: Catalog giải thích vô hại + câu hỏi xác minh

**Files:** Create `app/backend/prompts/benign_explanations.json` (tiếng Việt, đúng quy ước repo: nội dung trong JSON, code chỉ ghép)

- [ ] Mỗi họ: `label` (vd "Chung IP"), `benign` (vd "Nhà trọ, công ty, quán net dùng chung Wi-Fi"), `questions`
  (vd "Các hồ sơ có cùng địa chỉ thường trú/nơi làm việc không?"). Dùng cho cả UI và agent (plan AI).
- [ ] Test: mọi họ trong `FAMILIES` có mục tương ứng.

### Task 6: Rào chắn chống nghi oan khi xác minh

**Files:** Modify `app/backend/cases/reviews.py::add_review`; Test `tests/test_case_reviews.py`

- [ ] Nếu cảnh báo `fragile`, `outcome == "confirmed"` và phiên bản kết quả có hồ sơ vai trò `suspected_participant`
  → yêu cầu `evidence_refs` có ít nhất 1 mã **không thuộc** họ tín hiệu then chốt; thiếu → 409 "Cảnh báo chỉ dựa vào <họ>;
  cần thêm bằng chứng độc lập hoặc chọn 'Cần thêm thông tin'". `needs_information` / `rejected` không bị chặn.
- [ ] Cùng tinh thần với luật hiện có "người tự báo bị lừa không bị gán là kẻ gian" (`agent_tools.validate_case`).

### Task 7: Giao diện tối thiểu (Bàn điều hành)

**Files:** `web/js/investigation/*.js`, `web/styles/investigation.css`, `web/index.html` (ai làm FE nhận task này)

- [ ] Hàng đợi: nhãn "Mong manh" cạnh cảnh báo fragile.
- [ ] Chi tiết cảnh báo: danh sách dấu hiệu (chip). Chọn "Chung IP" → nút **"Thử phân tích khi bỏ dấu hiệu này"** → bảng
  Trước | Sau, bằng chứng độc lập còn lại, hồ sơ bị tách (làm mờ trên đồ thị), câu hỏi xác minh. Ghi rõ "Bản thử — dữ liệu gốc không đổi".
- [ ] Nút "Để AI giải thích" gọi API của plan AI (ẩn khi chưa có).
- [ ] Sửa CSS xong phải khởi động lại server (asset versioning tính lúc khởi động).

### Task 8: Đo, ghi tài liệu, kiểm tra cuối

- [ ] Chạy `robustness_eval.py` sau Task 3 → ghi bảng số vào `docs/system_design.md` mục mới **8e. Kiểm tra giả thuyết** (kèm giới hạn:
  mong manh một phần do luật sàng lọc đếm số tín hiệu; dữ liệu mô phỏng không có IP nhà riêng dùng chung nên ví dụ "nhà trọ" demo bằng dải IP).
- [ ] Toàn bộ test: `unset VIRTUAL_ENV; LLM_API_KEY= THIENLA_PASSWORD= THIENLA_SECRET= DEMO_PIN= DEMO_AUTOFILL= THIENLA_BEHIND_PROXY= uv run --with pytest python -m pytest -q`
  (mốc hiện tại 454 passed — không được giảm).
- [ ] Demo tay: C00008 (mong manh → bỏ IP → hết căn cứ) và C00013 (vững) trên server local.
