# Kịch bản video demo Thiên La (≤ 3 phút) + cách nộp

<!-- path: docs/kich_ban_video_demo.md -->

## Chuẩn bị trước khi quay (5 phút)

1. `uv run python -X utf8 build.py` — đặt lại dữ liệu demo sạch (số dư, hộp tin, cảnh báo `LV…` về ban đầu).
2. `.env`: `DEMO_AUTOFILL=1` (màn đội rủi ro tự đăng nhập), có `LLM_API_KEY` để huy hiệu hiện **DeepSeek** thay vì
   "theo luật". Khởi động server, mở sẵn 3 tab Chrome:
   - `/gioi-thieu.html` · `/vi/` (đã đăng nhập Khách 1) · `/` (đội rủi ro, tab Điều tra & xác minh).
3. Chrome zoom 110–125%, ẩn bookmark bar, tắt thông báo. Màn 1920×1080.
4. Quay: OBS hoặc Win+Alt+R (Xbox Game Bar), xuất **MP4**. Thu tiếng riêng nếu mic laptop rè.
5. Bấm thử trọn kịch bản 1 lần, rồi `build.py` lại trước khi quay thật.

## Kịch bản (≈ 2:50)

| Thời gian | Màn hình | Làm gì | Nói gì (gợi ý) |
|---|---|---|---|
| 0:00–0:20 | `/gioi-thieu.html` | Cuộn chậm qua hero và phần "AI là đôi mắt" | "Lừa đảo vay tiêu dùng đi hai đường: lừa người vay và lừa bên cho vay, nhưng dùng chung tài khoản, hotline. Thiên La nối tin báo của nạn nhân với hồ sơ vay để cảnh báo **trước khi tiền rời ví**." |
| 0:20–0:35 | App ví `/vi/` | Mở **Hộp tin** → tin từ số lạ "Hồ sơ đang bị treo… vay 13.000.000đ rồi chuyển toàn bộ vào STK … ACB để xác minh" | "Khách nhận tin: hồ sơ bị treo, phải vay rồi chuyển toàn bộ để xác minh." |
| 0:35–1:05 | App ví | **Vay nhanh** 13.000.000 → mở lại tin → **Làm theo hướng dẫn** → **Chuyển** → màn **Rủi ro cao — nên huỷ** (98/100): dòng đỏ **"⚠ 4 tin báo lừa đảo trùng dãy số này (chưa rõ ngân hàng)"** + 3 lý do hành vi + thẻ "Bạn nên biết" + câu hỏi "có ai đang hướng dẫn bạn chuyển không?" | "Số tài khoản đã nằm trong 4 tin báo. Nhưng Thiên La không chỉ đếm tin báo: nó nhận ra cả kịch bản — vừa vay xong đã chuyển gần hết cho người lạ, nội dung 'xác minh'." |
| 1:05–1:15 | App ví | **Huỷ giao dịch** → Hộp tin → tin giả **Phòng thu hồi nợ** (1.500.000đ, VCB) → Làm theo hướng dẫn → Chuyển → **Rủi ro cao** (86/100), **không có dòng đỏ** vì chưa ai báo | "Tài khoản này chưa ai báo, vẫn bị chặn: trả nợ mà người nhận là tài khoản cá nhân." |
| 1:15–1:30 | App ví | **Huỷ** → mở lại tin "hồ sơ bị treo" → **⚑ Báo lừa đảo** → Lá chắn trả *Lừa đảo* + "Hệ thống đã biết số này" | "Khách báo lừa. AI đọc hiểu tin nhắn và đồ thị nhớ ra số này đã xuất hiện trước đó." |
| 1:30–2:05 | Đội rủi ro `/` → Điều tra & xác minh | Cảnh báo `LV…` mới nhảy lên đầu hàng đợi → bấm vào → đồ thị quan hệ (hồ sơ, nơi nhận chung, tin báo màu xanh) → **⤢ Vừa khung** | "Ngay lập tức đội rủi ro thấy cảnh báo. Đồ thị nối tin báo với các hồ sơ vay chuyển tiền về cùng tài khoản — một tin báo làm lộ cả đường dây. Hàng đợi xếp theo số tiền **còn chặn kịp**." |
| 2:05–2:25 | Cùng màn | **Chạy điều tra AI** (hoặc mở tab **Nhận định AI** đã có sẵn) | "Thám tử AI đọc bằng chứng, tách vai trò từng hồ sơ, dẫn nguồn từng nhận định. Nạn nhân được bảo vệ, không bị gán là kẻ gian." |
| 2:25–2:45 | Tổng quan | Lướt các con số | "Trên 200.000 hồ sơ mô phỏng: bắt 58/58 kẻ gian, không nhầm nạn nhân nào, 77/86 hồ sơ gian lận được cảnh báo trước giải ngân — 960 triệu đồng; báo nhầm 0,0165%." |
| 2:45–2:55 | `/gioi-thieu.html` (cuối trang) | Dừng ở câu chốt | "Thiên La — một người bị lừa báo tin, cả đường dây lộ diện." |

## Lời thoại đọc nguyên văn (~530 chữ ≈ 2:35 ở nhịp 3,5 chữ/giây — đọc chậm hơn là quá 3 phút)

> Ngoặc vuông là thao tác trên màn hình, không đọc. Dấu `/` là chỗ ngắt hơi.

**[0:00 — Trang giới thiệu, cuộn chậm]**
Xin chào, chúng tôi là đội Thiên La. / Năm 2025, người Việt mất hơn tám nghìn tỷ đồng vì lừa đảo trực tuyến. / Với vay
tiêu dùng trên ví điện tử, kẻ gian đi hai đường: / dụ người dân vay rồi chuyển tiền đi, / hoặc dùng SIM rác, ví thuê để
vay rồi biến mất. / Hai đường này dùng chung tài khoản, chung hotline, / nhưng tin báo của nạn nhân và hồ sơ vay lại
nằm ở hai nơi. / Thiên La nối chúng lại.

**[0:20 — App ví, mở Hộp tin]**
Đây là một khách hàng vừa nhận tin nhắn từ số lạ: / "Hồ sơ của quý khách đang bị treo. / Để xác minh, hãy vay mười ba
triệu / rồi chuyển toàn bộ vào số tài khoản này." / Như rất nhiều người, khách tin và làm theo.

**[0:35 — Vay nhanh → Làm theo hướng dẫn → Chuyển]**
Khách vay nhanh, tiền về ví, / rồi chuyển đúng số tài khoản trong tin nhắn. / Ngay lúc bấm chuyển, Thiên La báo rủi ro
cao. / Dòng đầu tiên: số tài khoản này đã nằm trong bốn tin báo lừa đảo. / Nhưng Thiên La không dừng ở việc đếm tin báo.
/ Nó nhận ra cả kịch bản: / vừa vay xong đã chuyển gần hết cho người lạ, / nội dung lại là "xác minh hồ sơ". / Và hỏi
khách: "Có ai đang hướng dẫn bạn chuyển tiền không?"

**[1:05 — Huỷ → tin giả thu hồi nợ → Chuyển]**
Còn đây là tài khoản chưa ai báo: / tin giả bên thu hồi nợ, đòi nộp phí phạt. / Danh sách đen sẽ bỏ lọt, / nhưng Thiên
La vẫn chặn: / trả nợ mà người nhận là tài khoản cá nhân. / Thiên La không giữ tiền của ai, / quyết định vẫn là của
khách, / nhưng khách được cảnh báo đúng lúc.

**[1:15 — Báo lừa đảo]**
Khách bấm báo lừa đảo. / AI đọc hiểu tin nhắn, kể cả viết không dấu, viết tắt hay ảnh chụp, / và đồ thị nhận ra: số này
hệ thống đã biết. / AI là đôi mắt, / đồ thị là trí nhớ.

**[1:30 — Màn đội rủi ro, cảnh báo mới lên đầu hàng đợi, mở đồ thị]**
Cùng lúc đó, đội rủi ro nhận cảnh báo. / Đồ thị nối tin báo vừa rồi với những hồ sơ vay khác cùng chuyển tiền về một
tài khoản. / Một người bị lừa báo tin, / cả đường dây lộ diện. / Hàng đợi được xếp theo số tiền còn chặn kịp, / nên vụ
lớn nhất luôn được xem trước.

**[2:05 — Chạy điều tra AI / tab Nhận định AI]**
Thám tử AI tự đọc bằng chứng / và tách vai trò từng hồ sơ: ai nghi tham gia, ai có dấu hiệu bị hại. / Mỗi nhận định đều
dẫn tới đúng mã giao dịch, đúng tin báo. / Người tự báo bị lừa được bảo vệ, / hệ thống không cho phép gán họ là kẻ gian.

**[2:25 — Tổng quan, lướt các con số]**
Trên hai trăm nghìn hồ sơ mô phỏng, / Thiên La phát hiện năm mươi tám trên năm mươi tám kẻ gian, / không xếp nhầm nạn
nhân nào. / Bảy mươi bảy trên tám mươi sáu hồ sơ gian lận được cảnh báo trước khi giải ngân, / gần một tỷ đồng chưa kịp
rời ví, / trong khi chỉ báo nhầm chưa tới hai phần vạn hồ sơ bình thường.

**[2:45 — Quay lại trang giới thiệu, cuối trang]**
Thiên La. / Một người bị lừa báo tin, / cả đường dây lộ diện. / Cảm ơn ban giám khảo.

**Lưu ý số liệu trên màn ví** (đo trên dữ liệu `build.py` sạch, chế độ theo luật, 02/12/2026): tin "hồ sơ bị treo" →
STK ACB có **0** tin báo khớp đúng ngân hàng nhưng **4** tin báo trùng dãy số (người báo không ghi ngân hàng), nên dòng đỏ
ghi "4 tin báo … (chưa rõ ngân hàng)" — **đừng đọc "4 người báo tài khoản này"**. Tin thu hồi nợ → 0 tin báo, vẫn rủi ro
cao. Bật DeepSeek thì câu lý do do AI viết có thể khác chữ; dòng đỏ số tin báo luôn giữ nguyên. Đọc đúng số trên màn hình.

**Mẹo:** nếu AI chạy chậm (> 20 giây), quay trước rồi cắt ghép, hoặc mở cảnh báo đã điều tra sẵn. Không đọc
mật khẩu/PIN trên video; không để lộ file `.env` hay terminal có key.

**Phương án dự phòng 2:05–2:25:** tab Điều tra → **Phòng mô phỏng** → **▶ Bật mô phỏng** (nhịp 1 giây) — các ô
"Lừa bị chặn" / "Bình thường bị làm phiền" nhảy số trực tiếp, rất hợp để kết.

## Nộp bài

**Mã nguồn (.zip ≤ 100 MB, có README):** chỉ lấy file đã commit — tự loại `.env`, `.venv`, dữ liệu sinh ra:

```bash
git archive --format=zip -o Thien_La_source.zip HEAD
```

(~5,5 MB). Mở zip kiểm tra: có `README.md`, **không** có `.env`, PDF HDSD chứa tài khoản.

**Video:** MP4 ≤ 3 phút → tải lên Google Drive của đội → chuột phải tệp → **Chia sẻ** → "Bất kỳ ai có đường liên
kết" – **Người xem** → **Sao chép đường liên kết của TỆP** (dạng `drive.google.com/file/d/…`, không phải
`…/folders/…`). Mở link trong cửa sổ ẩn danh để chắc người ngoài xem được.
