# Chatbot chống lừa đảo trong app

## Trải nghiệm

Đăng nhập ví tại `/vi/`, chọn **Chat với trợ lý AI** ngay dưới các thao tác chính hoặc **Hỏi trợ lý về tin
nhắn này** trong Hộp tin. Người dùng gửi câu hỏi, dán tin nhắn, đính kèm ảnh
PNG/JPEG/WebP tối đa 2 MB, rồi hỏi tiếp theo ngữ cảnh. Hội thoại gần đây được
lưu riêng cho tài khoản; chọn **Mới** để bắt đầu tình huống khác.

Trả lời gồm nhận định, căn cứ, bước nên kiểm tra, giới hạn, câu hỏi làm rõ và
nguồn thực sự đã truy xuất. Ba nhãn: cần thận trọng, chưa xác minh được, chưa
thấy dấu hiệu rõ. Không có nhãn bảo đảm an toàn và không tự gán phần trăm.

## Luồng xử lý

```text
App → phiên khách hàng → API chat → lịch sử do server quản lý → ChatAgent
  ├─ plan_chat → phân loại câu hỏi trước khi tạo câu trả lời
  ├─ analyze_message → dịch vụ Lá chắn hiện tại
  ├─ lookup_indicator → số tin báo + trạng thái xác minh trong kho chỉ báo
  ├─ search_public_web → DeepSeek web search → đoạn trả lời có citation hợp lệ
  └─ submit_answer → kiểm tra source_ids → lưu kết quả → giao diện chat
```

`ChatAgent` kế thừa `BaseAgent`, dùng cùng DeepSeek client với các chức năng AI khác.
Luồng kiểm tra tin nhắn lấy bằng chứng trước rồi mới sinh câu trả lời. Không cho
model né bước dẫn nguồn bằng cách đổi nhãn thành “chưa xác minh được”. Lời chào
và câu hỏi hướng dẫn chung không cần phân tích như một tin báo.
Đây là endpoint khách hàng riêng; không đăng ký Agent vào API nội bộ để bỏ qua
phân quyền. Chatbot chỉ đọc kho chỉ báo và không thực thi giao dịch, chặn ví,
ghi tin báo hay tự nâng trạng thái xác minh. Muốn báo cáo dùng luồng Báo lừa đảo.

## Tổ chức code

| Folder | Chức năng |
|---|---|
| `app/agents/chat/` | Agent, prompt và schema câu trả lời |
| `app/agents/chat/prompts/` | File `.md` riêng cho hội thoại, phân luồng, đọc ảnh và tra web; không nhúng system prompt trong Python |
| `app/backend/chat/` | API, lưu hội thoại, tool, kiểm tra ảnh và URL |
| `app/services/deepseek_chat.py` | Đọc chữ trong ảnh và tra cứu web có trích dẫn bằng DeepSeek Flash |
| `web/vi/js/chat/` | Trạng thái, hiển thị, chọn hội thoại và gửi tin |
| `web/vi/styles/chat.css` | Giao diện chat |

## API

Các endpoint dùng cookie phiên khách hàng đã có, không nhận lịch sử, system prompt
hay danh tính tài khoản từ request.

| Phương thức | Đường dẫn | Nội dung |
|---|---|---|
| GET | `/api/khach/chat/conversations` | Tối đa 20 hội thoại của chính tài khoản |
| POST | `/api/khach/chat/conversations` | Tạo hội thoại |
| GET | `/api/khach/chat/conversations/{id}` | 20 lượt hỏi gần nhất và trạng thái |
| POST | `/api/khach/chat/conversations/{id}/messages` | Gửi `request_id` UUID, `message`, `image` tùy chọn |

`image` là data URL base64, không nhận URL ảnh từ xa. Chỉ lưu chữ đọc được; không
lưu file ảnh/base64. OCR có thể sai, giao diện cho mở phần chữ để người dùng đối
chiếu. Nội dung chữ và câu trả lời được lưu trong database theo chủ hội thoại.

Một hội thoại chỉ xử lý một lượt cùng lúc. Gửi lại cùng UUID và nội dung trả đúng
kết quả đã lưu, không gọi model lần nữa. Lượt lỗi có thể thử lại cùng UUID; mã
attempt ngăn tác vụ cũ ghi đè lượt thử mới. Phiên đang chạy có thể xem tiếp khi
tải lại; lease hết hạn chuyển thành lỗi để không kẹt hội thoại.

## Cấu hình và giới hạn

- Quản lý thư viện bằng `uv`; sử dụng dependencies hiện có, không thêm framework.
- `LLM_API_KEY`, `LLM_MODEL_NAME`, `LLM_BASE_URL`: dùng cùng cấu hình DeepSeek;
  model mặc định `deepseek-flash`, endpoint mặc định `https://api.deepseek.com`.
- `CHAT_WEB_SEARCH_ENABLED=1`: cho phép tra cứu công khai; đặt `0` để tắt.
- Đọc ảnh/tra cứu web hỗ trợ DeepSeek Flash; Pro dùng cho chữ và gọi công cụ.
  Model không hỗ trợ hoặc thiếu nguồn thì
  trả giới hạn rõ ràng; không giả lập thành đã tra Internet.
- Tra cứu trả 429 thì hiển thị chưa xác minh và không gọi lại tool trong lượt đó;
  nhận định nội dung không được biến thành xác nhận thông báo thật/giả. Cần còn
  hạn mức API DeepSeek để sử dụng kiểm chứng Internet.
- Search ưu tiên nguồn chính thức. Có chương trình thật chưa xác thực người gửi;
  thời điểm đối chiếu không phải ngày đăng bài. Chỉ đưa URL HTTPS từ metadata
  nguồn gắn với đoạn nội dung được trích dẫn; không tự mở đường link trong tin nhắn.
- Tool có giới hạn, tổng lượt chat tối đa 90 giây; toàn request gồm OCR tối đa
  125 giây. Ngữ cảnh model dùng tối đa 6 lượt hoàn thành gần nhất, có giới hạn độ
  dài. Mỗi hội thoại tối đa 100 lượt; dữ liệu hội thoại không tự huấn luyện model.
- Không tìm thấy chỉ báo không chứng minh an toàn. Tin báo và chỉ báo chưa xác
  minh không trở thành kết luận của nhân viên. Không trả nội dung tin báo hoặc
  hồ sơ của người khác cho khách.

Migration 008 chỉ thêm bảng chat, chạy trong cơ chế migration hiện tại. Cập nhật
Docker bằng `docker compose --profile app up -d --build app`; không cần reset DB.

## Kiểm tra

`tests/test_chat.py`: biên ảnh/URL/truy vấn và kế hoạch kiểm tra tin nhắn.
`tests/test_deepseek.py`, `tests/test_deepseek_chat.py`: adapter, đọc ảnh và trích dẫn web với phản hồi giả lập.
`tests/realtime/test_chat.py`: API, lịch sử, chủ sở hữu, nguồn, gửi lặp, retry và lease.
`tests/browser_chat.py`: luồng chat trong app bằng Edge và model giả lập.

Chạy trên database kiểm thử riêng với `TEST_DATABASE_URL`; không dùng database demo
để chạy tests. Các bài kiểm tra này không gọi API DeepSeek thật.

Tài liệu API đối chiếu khi triển khai:
[DeepSeek Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/),
[tra cứu web](https://api-docs.deepseek.com/guides/web_tools/),
[đọc ảnh](https://api-docs.deepseek.com/guides/vision/).
