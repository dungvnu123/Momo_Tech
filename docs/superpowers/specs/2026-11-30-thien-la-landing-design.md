# Thiết kế Landing Page Thiên La (`web/gioi-thieu.html`)

## 1. Mục tiêu và phạm vi
Chuyển thể nguyên vẹn cấu trúc, nhịp cuộn, hiệu ứng đồ họa (WebGL 3D, terrain/beams, Scroll Story ghim màn hình, Bento động, preview màn hình thu nhỏ, khu tương tác 3 lớp, FAQ deck) từ mẫu `index.html` sang trang giới thiệu chính thức của Thiên La tại `web/gioi-thieu.html`.

- Giữ nguyên Bàn điều hành đội rủi ro ở `/` (`web/index.html`) và gắn thêm liên kết `Giới thiệu Thiên La` trong nhóm `TÀI NGUYÊN` ở thanh menu trái.
- Áp dụng bộ màu **MoMo TechDay 2026 (T2 — Light Pink & Wine Accent)** thay thế hoàn toàn nền đen/vàng của mẫu gốc.
- Đảm bảo 100% tương thích chính sách bảo mật `CSP` của Thiên La (`app/security/config.py`: `script-src 'self'`, `img-src 'self' data:`) và hệ thống tự gắn hash `?v=...` (`app/backend/web/assets.py`).

## 2. Hệ thống màu MoMo TechDay 2026 (T2)
Ánh xạ trực tiếp lên các biến giao diện của trang giới thiệu:
- **Nền sáng & bề mặt chính:**
  - Hero & dải sáng nhấn: `--pink-100: #fee5f6`, `--pink-50: #fef1f9`, glow `--pink-200: #fecced`
  - Nền thân trang & card: `#ffffff`, `--ink-50: #faf9fa`, viền `--rule-pink: rgba(165, 0, 100, 0.2)` / `--ink-200: #e7e4e6`
  - Chữ chính / phụ: `--ink-900: #1c171a`, `--ink-700: #443b41`, `--color-muted: #6b5d66`
- **Thương hiệu & khối sân khấu nhấn (thay thế khối đen `#000`/`#0C0C0F` và vàng `#C9A227`):**
  - Hồng thương hiệu: `--momo-pink: #a50064`, `--pink-600: #d42a87`, `--pink-900: #8b104e`
  - Gradient rượu vang TechDay cho khối tương phản / Scroll Story / Card lối vào Demo: `--kv-plum: #1b0c13`, `--kv-wine: #471027`, `--kv-magenta: #881a47`, `--kv-pink: #fa74a9`, `--kv-blush: #ffe4f0`
- **Màu trạng thái nghiệp vụ:** kế thừa `web/styles/tokens.css` (`#14785d`, `#a76307`, `#c6354b`, `#4864b8`).
- **Kiểu chữ:** `Be Vietnam Pro` (đã có trong `CSP` `fonts.googleapis.com` / `fonts.gstatic.com`).

## 3. Kiến trúc tệp & Tương thích CSP
- `web/gioi-thieu.html`: tài liệu HTML chính (không chứa `<script>` inline, không dùng `cdn.*` ngoài, không dùng ảnh `supabase.co`).
- `web/styles/landing.css`: CSS tách từ mẫu `index.html`, chuẩn hóa biến màu sang TechDay T2 và font `Be Vietnam Pro`.
- `web/vendor/`: lưu bản local của `lenis.css`, `lenis.min.js`, `gsap.min.js`, `ScrollTrigger.min.js`, `three.min.js` / `three.module.js` để qua `script-src 'self'`.
- `web/js/landing/init.js`: xử lý trạng thái intro/reduced-motion trước render (thay Script 0 & 1).
- `web/js/landing/engine.js`: engine điều phối WebGL 3D, terrain/beams, Scroll Story, Bento SVG, IDE/stack showcase, calculator/metrics, FAQ deck (thay Script 2, đổi các mã màu `#000`/`#C9A227` bên trong canvas/Three.js sang hệ màu TechDay).
- `web/js/landing/widgets.js`: chuyển thể các widget tương tác (`modern-toggle`, preview thành phần) không dùng `iframe srcdoc` (tránh bị `CSP` chặn script trong `srcdoc`), render trực tiếp qua DOM/Canvas local.
- `web/index.html`: thêm liên kết `Giới thiệu Thiên La` (`gioi-thieu.html`) trong `.resource-links`.

## 4. Bản đồ chuyển thể 14 section sang Thiên La
1. **Intro + Floating Notch Masthead + Drawer:** logo `assets/brand/thien-la-logo-cf4276e4a5.png`, menu *Cơ chế · Màn hình · Kiến trúc · Kết quả · FAQ*, nút *Mở Bàn điều hành →* (`./`).
2. **Hero (`#hero`):** *"Một người bị lừa báo tin, cả đường dây lộ diện."* + 2 CTA: `Mở Bàn điều hành` (`./`) và `Thử Ví F1 Vay` (`vi/`), nền hồng phấn `#fee5f6` với terrain/beam hồng-tím và 3D WebGL.
3. **Scroll Story (`#transform`):** 4 nhịp (*1 tin báo → Bóc chỉ báo AI → Đồ thị lộ cụm → Cảnh báo trước giải ngân*) ghép 9 thẻ màn hình/chỉ báo trên khối tương phản TechDay Wine (`#1b0c13` → `#471027`).
4. **Bento (`#problem`):** 4 card kèm sơ đồ SVG động (*Lá chắn tin báo*, *Đồ thị bằng chứng*, *Cảnh báo chuyển tiền*, *Agent kiểm chứng 12 tool call*).
5. **Live UI Previews (`#ships`):** 6 card xem trước màn hình thật (*Tổng quan*, *Lá chắn*, *Giám sát giao dịch*, *Điều tra & xác minh*, *Kho chỉ báo*, *Ví F1 Vay*) bấm mở thẳng sang ứng dụng.
6. **Kiến trúc & Dữ liệu (`#formats`, `#stack`):** 4 đầu ra từ một nguồn sự kiện + trình tương tác IDE/3 lớp (*Luật Realtime · Đồ thị · DeepSeek Agent*).
7. **Thành phần & Hệ thống (`#components`, `#system`, `#craft`):** Bảng token, chuyển trạng thái cảnh báo tương tác, 3 trụ cột (*Lưới bằng chứng · Thời gian thực · Độ sâu truy vết*).
8. **Tác động & Kết quả đo (`#worth`, `#proof`):** Số liệu thật đã đo trên tập mô phỏng `200.000` hồ sơ (`77/86` cảnh báo trước giải ngân — `960 triệu đ`, `0,0165%` báo nhầm, `58/58` kẻ gian, `12/12` tin lừa mới) và 3 tình huống tiêu biểu (bỏ ảnh `supabase.co`, dùng huy hiệu/SVG local).
9. **Lối vào Demo (`#pricing` -> `#access`), FAQ (`#faq`) & Close (`#close`):** 2 card truy cập nhanh (*Bàn điều hành `./`* và *Ví F1 Vay + Feature Flow `vi/`, `flows/`, `huong-dan.html`*) dùng gradient TechDay Wine, FAQ deck 5 câu hỏi nghiệp vụ, footer liên kết nhanh.

## 5. Kiểm thử & Nghiệm thu
- Chạy `uv run python -m unittest discover -s tests` (xác nhận `test_web_assets.py` và `test_web_security.py` đều xanh).
- Kiểm tra `app.backend.web.assets.version_assets` trên bản sao `web/` để chắc chắn mọi URL trong `gioi-thieu.html` và `landing.css` được gắn `?v=` đúng chuẩn.
- Mở `http://127.0.0.1:4420/gioi-thieu.html` bằng trình duyệt kiểm tra desktop & mobile: 0 lỗi console, 0 lỗi CSP, các nút dẫn đúng vào `./`, `vi/`, `flows/`, `huong-dan.html`.
