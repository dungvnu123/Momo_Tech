## Thiên La — "Một người bị lừa báo tin, cả đường dây lộ diện"

**Vấn đề.** Năm 2025, thiệt hại từ lừa đảo trực tuyến tại Việt Nam vượt 8.000 tỷ đồng. Với vay tiêu dùng trên ví điện tử,
kẻ gian đi hai đường: **lừa người vay** (giả nhân viên tín dụng, giả công an, giả bên thu nợ — dụ khách vay rồi chuyển
tiền giải ngân đi) và **lừa bên cho vay** (trại SIM, ví thuê, chiếm ví, một người nhiều CCCD — vay xong biến mất). Hai
đường này **dính vào nhau qua cùng một số tài khoản, cùng một hotline** — nhưng tin báo của nạn nhân nằm một nơi, dữ liệu
hồ sơ vay nằm một nơi, không ai nối lại.

**Giải pháp.** Thiên La là trợ lý AI dùng chung cho bên cho vay và ví:

- **AI là đôi mắt** — mô hình ngôn ngữ đọc hiểu tin nhắn lừa ở mọi dạng (có dấu/không dấu, viết tắt, ảnh chụp, tiếng Anh),
  nhận ra ai là nạn nhân, ai là kẻ gian, trích ra số tài khoản, hotline, đường link.
- **Đồ thị là trí nhớ** — các chỉ báo đó được nối với hồ sơ vay qua thiết bị, SĐT tham chiếu, dải IP, lô SIM, dòng tiền sau
  giải ngân. Một tin báo làm lộ ra cả đường dây.
- **Cảnh báo đúng lúc** — khi khách sắp chuyển tiền vào tài khoản thuộc đường dây, hoặc đang bị dẫn dắt, Thiên La cảnh báo
  và hỏi "có ai đang hướng dẫn bạn chuyển không?"; đội rủi ro nhận cảnh báo kèm bằng chứng.

Thiên La **chỉ cảnh báo và đề xuất** — không tự chặn tiền hay kết tội ai; người duyệt xác minh, khách tự quyết.

**Kết quả đo** (dữ liệu mô phỏng 200.000 hồ sơ):

- Bắt **58/58** kẻ gian của 6 kiểu đường dây, **không xếp nhầm nạn nhân nào** là kẻ gian; trại SIM/VPN và chiếm ví được
  cảnh báo **ngay từ hồ sơ đầu tiên**.
- Trên tin nhắn lừa **kiểu mới chưa từng gặp**: AI bắt **12/12** (luật 9/12), **0** báo nhầm tin thật, nhận ra **6/6**
  nạn nhân (luật 2/6).
- **Phòng ngừa:** 77/86 hồ sơ gian lận được cảnh báo **trước khi giải ngân** — 960 triệu đồng chưa rời ví.
- Báo nhầm **0,0165%** hồ sơ vô hại (cận trên 95%: 0,0232%); **0/349** giao dịch bị cảnh báo oan khi chạy mô phỏng liên tục.

**Giới hạn.** Số đo trên dữ liệu mô phỏng. Thử 4 kiểu đường dây chưa từng gặp: kiểu "gom người vay tại một nhà, tiền tản ra
nhiều tài khoản" ban đầu **lọt 0/8** → đã thêm tín hiệu và bắt 8/8; kiểu nộp rải rác nhiều ngày vẫn chỉ bắt 5/8. Đường dây
không để lại dấu vết chung nào thì đồ thị không thấy — cần dữ liệu thật để hiệu chỉnh.

**Khác biệt.** Hệ thống chống lừa thường chỉ truy vết **sau khi** có người báo. Thiên La nối tin báo của nạn nhân với hồ sơ
vay **từ lúc nộp** — phát hiện cả người bị dụ vay lẫn đường dây đứng sau, và cảnh báo trước khi tiền rời ví.
