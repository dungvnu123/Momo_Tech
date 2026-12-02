# Kiểm tra giả thuyết — phần Backend + giao diện

<!-- path: docs/superpowers/plans/2026-12-02-kiem-tra-gia-thuyet-backend.md -->

> **Trạng thái 02/12/2026: ĐÃ LÀM** (nhánh `nghi/ghep`). Tài liệu này ghi lại cái đã có để phần AI
> (`2026-12-02-kiem-tra-gia-thuyet-ai.md`) gọi đúng. Đã sửa theo góp ý review của Dũng — xem mục "Điều chỉnh sau review".

**Goal:** Nhân viên chọn một dấu hiệu của cảnh báo (vd "Chung IP") → phân tích thử **trên bản sao** khi bỏ dấu hiệu đó → thấy
trước/sau, ai bị tách khỏi cụm, căn cứ nào còn lại. Dữ liệu và kết luận gốc **không đổi**.

## Đã có

| Thành phần | File | Ghi chú |
|---|---|---|
| Nhóm dấu hiệu + luật chạy lại | `app/backend/evidence/robustness.py` | Hàm thuần, không I/O, không AI. Gọi đúng `mock_ai.triage_clusters` — không chép luật. |
| Danh mục giải thích vô hại + câu hỏi xác minh | `app/backend/evidence/prompts/benign_explanations.json` | Dùng chung cho giao diện và agent. |
| Nguồn liên kết dùng chung | `app/backend/evidence/links.py::alert_links` | `GET /api/alerts/{aid}` và bản thử dùng **cùng một hàm**. Đã so 209 cảnh báo: đồ thị y hệt trước khi tách (chỉ khác thứ tự cạnh). |
| API độ vững | `GET /api/alerts/{aid}/robustness` | `{label: solid/fragile, critical, families[], n_reports}` |
| API phân tích thử | `GET /api/alerts/{aid}/what-if?drop=ip` | `{before, after, removed_signals, groups_after, detached, benign, questions, n_reports}`. `drop` lạ → 422; cảnh báo giao dịch/hồ sơ lẻ → 409. |
| Nhãn hàng đợi | `GET /api/alerts` → `items[].robustness` | Tính từ cột `signals` có sẵn, không truy vấn thêm. |
| Rào chắn xác minh | `app/backend/cases/reviews.py::fragile_guard` | Kiểm nội dung bản ghi đã đọc trong đúng phiên bản và đúng hồ sơ nghi tham gia. Snapshot tổng hợp, mã nguồn đơn thuần và giao dịch thường không tự thành căn cứ độc lập. "Cần thêm thông tin" / "Bác" không bị chặn. |
| Giao diện | `web/js/investigation/whatif.js`, khối `#whatif` trong `web/index.html`, CSS cuối `investigation.css` | Chip dấu hiệu (viền vàng = then chốt) → bảng Trước/Sau, nhóm còn dính nhờ bằng chứng độc lập, hồ sơ cần đánh giá lại, câu hỏi xác minh; đồ thị làm mờ dấu vết đã bỏ + hồ sơ bị tách. |
| Đo | `app/ai/evaluation/robustness_eval.py` | `uv run python -X utf8 -m app.ai.evaluation.robustness_eval` |
| Test | `tests/test_robustness.py`, `tests/realtime/test_robustness_api.py`, `FragileGuardTests` trong `tests/test_case_verification.py` | Toàn bộ unittest sau tích hợp AI: **501 passed** trên DB test cô lập; thêm browser test cho luồng what-if. |

**Nhóm dấu hiệu** (`FAMILIES`): `ip` (ip_block, home_ip_burst) · `device` · `reference` · `recipient` (shared_recipient) ·
`cashout` (fast_out_stranger) · `sim` · `ekyc` · `emulator` · `repayment` (**fpd_cluster**) · `simo`. Test đọc thẳng dict
`signals` trong `engine.evaluate` và kiểm mọi tín hiệu thuộc đúng 1 nhóm. Tin báo **không** cho bỏ thử.

**Thời điểm:** bản thử dùng `BackendAgentTools(tools, alert)` như đồ thị chi tiết → dữ liệu **as-of thời điểm cảnh báo gốc**.
Đường nối qua tin báo được giữ trong phép chia nhóm; bỏ IP không tự làm mất đường nối qua tài khoản nhận và tin báo còn hiệu lực.
Phần AI đã nối qua lượt chạy riêng (migration 11), nút **Nhờ AI đánh giá lại khi bỏ IP** chỉ xuất hiện sau bản thử IP.

## Số đo (DB local, cảnh báo mới nhất mỗi cụm)

| Cụm thật sự là | Số cụm | Mong manh |
|---|---|---|
| Vô hại | 18 | 18 |
| Nạn nhân (gồm đường dây chiếm ví F) | 6 | 1 |
| Gian lận | 7 | 4 |

- Bỏ thử IP: 6 cụm có IP → **5 hết căn cứ, đều vô hại** (C00008, C00010, C00011, C00017, C00021); **C00013 trại SIM + VPN vẫn đủ căn cứ**.
- ⚠️ 1 trong 18 cụm vô hại là cảnh báo `RT…` sinh khi thử ví hôm nay → đo lại sau `build.py` sạch rồi mới ghi vào `system_design.md` 8e.
- Mong manh **không phải** vô hại: 4/7 đường dây gian lận cũng mong manh → chỉ dùng để ưu tiên xác minh, không tự hạ cảnh báo.

## Điều chỉnh sau review

1. **"Có tin báo" không còn tự thành "Vững".** Độ vững chấm trên dấu hiệu thôi; tin báo trả kèm `n_reports` + câu "tin báo cũng
   cần đối chiếu". (Trước: có tin báo → luôn vững. Vì vậy số mong manh ở nạn nhân/gian lận tăng so với bản plan cũ.)
2. **Đồ thị ↔ logic tạo cảnh báo:** đã dùng chung `alert_links`, thêm liên kết **IP nhà riêng** khi cảnh báo có `home_ip_burst`
   (trước đồ thị không vẽ). Còn khác đã biết, chấp nhận:
   - Engine nối cụm bằng khoá **toàn cục** (đếm khắp 200k hồ sơ), đồ thị chỉ xét **trong cảnh báo** → nhóm sau khi bỏ có thể
     "vẫn dính nhau" qua liên kết dưới ngưỡng tín hiệu (vd C00008: 3 hồ sơ còn chung SĐT tham chiếu + thiết bị nhưng chưa đủ 5
     hồ sơ để thành `ref_hub`/`device_hub`). Giao diện ghi đúng "nối bằng …", kết luận sau vẫn theo luật tín hiệu.
   - Kết luận "sau" chạy lại luật trên **tín hiệu cấp cụm**; chưa tính lại tín hiệu cho từng nhóm con sau khi tách (cần lưu
     tín hiệu từng hồ sơ từ engine — để sau nếu cần).
3. **fpd_cluster** đã có trong nhóm `repayment`.

## Còn lại (không bắt buộc cho demo)

- [ ] Đo lại trên `build.py` sạch, ghi `docs/system_design.md` mục **8e. Kiểm tra giả thuyết** (kèm giới hạn ở trên).
- [ ] Nhãn "Mong manh" trên thẻ hàng đợi (API đã trả `robustness`; chưa vẽ tag trong `queue.js::alertItem` — Dũng đề nghị để sau).
- [x] Rào chắn xác minh: **chốt GIỮ** (02/12) — chỉ chặn cảnh báo mong manh + xác nhận nghi tham gia khi thiếu bằng chứng độc lập;
  các ca khác xác minh bình thường. Tắt khi cần: bỏ 1 dòng `fragile_guard(alert, case, body)` trong `add_review`.
- [x] Chip bỏ thử: **chốt để đủ các nhóm dấu hiệu** cảnh báo đang có (chạy bằng luật, không tốn AI). Nút "Để AI giải thích" (plan AI)
  chỉ làm cho IP trước.

## Demo

1. Điều tra & xác minh → mở cảnh báo cụm **C00008** → khối "Kiểm tra giả thuyết": *Mong manh* → bấm **Chung IP** →
   Trước "Đủ căn cứ" / Sau "Chưa đủ căn cứ — cần xác minh thêm", HS90207 bị tách, câu hỏi "cùng nơi làm việc không?".
2. Mở **C00013** → *Vững* → bỏ IP vẫn đủ căn cứ nhờ lô SIM, máy giả lập, eKYC, cùng quá hạn kỳ đầu.
3. Dữ liệu mô phỏng không có IP nhà riêng dùng chung → ví dụ "nhà trọ" demo bằng **dải IP**; nói rõ như vậy.
