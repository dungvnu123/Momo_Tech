# Logo Thiên La

Logo do chủ dự án cung cấp, được chuẩn hóa bằng công cụ `imagegen` tích hợp.
PNG có nền trong suốt, giữ hình khiên và các dải đan màu hồng; đã bỏ biểu tượng
Gemini ở góc ảnh cùng nền ảnh gốc. Không đưa ảnh gốc lên frontend.

`thien-la-logo-cf4276e4a5.png` dùng chung cho bàn điều hành, app ví, trợ lý AI,
hướng dẫn và favicon. Phần cuối tên file là 10 ký tự đầu SHA-256 của ảnh để
trình duyệt tải đúng bản khi thay logo. CSS dùng chung nằm tại
`web/styles/brand.css`; mỗi vị trí đặt kích thước qua `--logo-size`.

Prompt chuẩn hóa đã sử dụng:

```text
Use case: background-extraction and precise-object-edit.
Asset type: Thiên La website project logo, transparent PNG.
Input image: the attached/local PNG is the edit target, not a style reference.
Primary request: isolate and normalize the existing pink interwoven lattice shield logo; remove the small white Gemini sparkle icon in the bottom-right corner completely.
Keep the shield's exact silhouette, interwoven ribbon arrangement, proportions, magenta/pink colors, and polished dimensional material. Do not redesign, add letters, simplify the lattice, or invent any ornament.
Remove the entire gray photographic background, ground texture, ambient shadows, and reflections outside the shield. Every opening between the ribbons must be actually transparent too. Preserve clean antialiased ribbon edges and the shield's own highlights and shading.
Composition: square canvas, shield centered and upright, fully visible with a small even transparent margin (about 5%) around its bounding box. No clipping. Deliver a real RGBA transparent background, not a checkerboard pattern.
Avoid: Gemini star/sparkle, watermark, text, gray background, added shadows, extra symbols.
```
