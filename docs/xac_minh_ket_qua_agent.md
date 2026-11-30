# Xác minh kết quả Agent

Luồng này được bổ sung từ mốc `484ca6e`: Agent tự điều tra trước; nhân viên có thể
đối chiếu nguồn và xác minh sau. Không bắt buộc nhập thông tin nhân viên để Agent chạy.

## Ba lớp thông tin riêng

| Lớp | Nguồn và cách dùng |
|---|---|
| Nghiệp vụ | Giao dịch, khoản vay, tin báo và graph. Tool đọc theo cutoff của cảnh báo như trước |
| Nhận định Agent | Kết quả có `run_id`, bằng chứng, giới hạn và vai trò chưa xác minh; mỗi kết quả được lưu một phiên bản riêng |
| Xác minh nhân viên | Tài khoản nhân viên, phiên bản đang được kiểm tra, kết quả đồng ý/bác bỏ/cần kiểm tra thêm, lý do và mã nguồn đã đối chiếu |

`confirmed` chỉ nghĩa là nhân viên đồng ý với nhận định của **phiên bản được chọn**.
Không phải xác nhận tội phạm, không áp dụng mặc nhiên cho mọi hồ sơ hoặc phiên bản
mới hơn và không đổi số dư/giữ tiền. `rejected` bác bỏ nhận định; `needs_information`
ghi rõ cần kiểm tra thêm, cũng là cách bổ sung/cập nhật ý kiến trước đó.

## Khởi tạo và sử dụng

Migration số 5 chạy cùng hệ thống migration hiện tại khi backend khởi động.
Giữ nguyên dữ liệu demo; không chạy lại `build.py` để nâng cấp.

Tạo tài khoản riêng cho từng nhân viên từ PowerShell tại thư mục dự án:

```powershell
uv run python -m app.backend.staff dung --name "Dung" --role reviewer
```

Lệnh hỏi mật khẩu hai lần, không in mật khẩu hoặc nhận mật khẩu trên command line.
Mật khẩu cần 12–200 ký tự. Vai trò `viewer` chỉ xem lịch sử; `reviewer` và `admin`
được ghi xác minh. Username dùng 3–64 ký tự chữ thường/số/dấu `_.-`.

Nếu uv chưa có trong PATH, thay `uv` bằng `.\.tools\bin\uv.exe`.
Tài khoản được cấp qua CLI local; chưa thêm màn đăng ký tài khoản công khai.

### Tài khoản kiểm thử khi chạy Docker

Để thử giao diện trên server có dữ liệu hiện tại, thêm hoặc sửa ba biến trong
`.env` của server (thay mật khẩu mẫu bằng mật khẩu bạn chọn):

```dotenv
STAFF_TEST_ENABLED=1
STAFF_TEST_USERNAME=reviewer_test
STAFF_TEST_PASSWORD=mat-khau-test-it-nhat-12-ky-tu
```

Sau đó chạy tại thư mục dự án:

```bash
git pull --ff-only origin main
docker compose --profile app up -d --build app
docker compose --profile app logs --tail=50 app
```

Container tự chạy migration hiện tại rồi tạo tài khoản `reviewer_test` với quyền
`reviewer`. Mở trang chủ, bấm **Nhân viên xác minh** và dùng thông tin trên để
đăng nhập; phiên nhân viên cũng cho phép xem phần đội rủi ro. Không cần đổi
`THIENLA_PASSWORD` đang dùng trên server. Không chạy lại `build.py`.

Mặc định tính năng này tắt. Mật khẩu chỉ lấy từ môi trường và được băm khi lưu;
API và giao diện không trả mật khẩu test. `.env` không nằm trong Git hoặc Docker
image. Phải cấu hình `.env` riêng trên server; pull code không sao chép `.env`
trên máy phát triển.

Khởi động lại với cùng cấu hình giữ nguyên tài khoản, hash mật khẩu và phiên đăng
nhập. Nếu username đã được dùng với mật khẩu khác, bị vô hiệu hóa hoặc có quyền
khác reviewer, app báo lỗi cấu hình thay vì sửa tài khoản đó. Dùng username test
mới nếu cần tạo thông tin đăng nhập khác. Đặt `STAFF_TEST_ENABLED=0` chỉ dừng việc
khởi tạo, không tự xóa hoặc vô hiệu hóa tài khoản đã có.

Trên giao diện:

1. Bấm **Nhân viên xác minh** trên đầu trang, đăng nhập bằng tài khoản vừa tạo.
2. Sau đăng nhập, giao diện tự mở **Điều tra & xác minh** và **Khu vực xác minh kết quả AI**,
   hiển thị tên nhân viên, số kết quả Agent hoàn thành và danh sách chờ xác minh.
   Bấm một kết quả để mở đúng cảnh báo và phiên bản. Có thể đổi sang tất cả kết quả
   AI để xem cả những phiên bản hiện tại đã được xử lý.
3. Trong **Xác minh của nhân viên**, chọn đúng phiên bản và mở bằng chứng.
4. Chọn kết quả, nhập căn cứ, chọn các mã nguồn đã kiểm tra rồi lưu.
5. Lịch sử giữ người xử lý, thời gian Việt Nam, phiên bản và thứ tự review.

Nếu chưa có kết quả Agent thật, khu vực này giải thích rõ trạng thái trống và có
nút **Điều tra cảnh báo đang chọn**. Chọn cảnh báo rồi chạy Agent; kết quả DeepSeek
hoàn thành được lưu và tự xuất hiện trong danh sách. Đăng nhập không tự gọi LLM.
Danh sách tính phiên bản hiện tại của mỗi cảnh báo; xác minh phiên bản cũ không
làm mất trạng thái chờ của phiên bản mới. `needs_information` vẫn thuộc danh sách chờ.

Kết quả luật/demo hoặc phiên Agent thất bại không được xác minh như một kết quả
AI hoàn thành. Với `confirmed`/`rejected`, backend yêu cầu ít nhất một mã nguồn
thuộc phiên bản/cảnh báo đang xem. Việc kiểm tra mã nguồn tồn tại không tự chứng
minh diễn giải của người xử lý là đúng.

## Lưu trữ, phân quyền và cạnh tranh

- `staff_users`: mật khẩu băm scrypt, role, cờ active và phiên bản session.
- `case_versions`: kết quả theo alert/run, không ghi đè cùng một run bằng nội dung
  khác; gọi lưu lại cùng run/kết quả không tạo phiên bản trùng.
- `case_reviews`: lịch sử nối thêm. Mỗi bản ghi gắn với version và actor từ cookie
  đã ký; client không được truyền danh tính người duyệt.
- Ghi review khóa hàng cảnh báo, kiểm tra `expected_revision`. Hai người gửi từ
  cùng một revision chỉ một người thành công; người còn lại nhận `409` để tải lại.
- Agent chạy lại tiếp tục cập nhật `cases` latest nhưng không sửa review hoặc
  `case_versions` cũ. Review một phiên bản cũ được lưu đúng phiên bản đó.
- Đăng xuất nhân viên tăng phiên bản session; cookie nhân viên cũ không ghi review
  được nữa. Nút đăng xuất web chung cũng thu hồi phiên nhân viên và xóa cả hai cookie.
  Tài khoản inactive cũng bị từ chối ở backend.

Cookie khách, mật khẩu đội rủi ro dùng chung và service key **không thay thế** tài
khoản nhân viên khi ghi review. Đăng nhập nhân viên cũng cấp phiên xem web hiện có.
Phân vai ở đây áp dụng cho xác minh; chưa triển khai phân quyền đầy đủ cho mọi API
cũ, SSO hoặc màn quản trị tài khoản. Khi đồng thời bật `APP_API_KEY`, dùng cấu hình
đăng nhập web `THIENLA_PASSWORD` theo cơ chế hiện có để truy cập bằng trình duyệt.

## Agent đọc lại như thế nào?

BackendAgentTools có `get_case_reviews(offset, limit)`. `get_cluster` cũng trả
preview và cờ giới hạn; các review có record ID `case_reviews:<id>` để dẫn nguồn.
Nếu snapshot có feedback, backend yêu cầu Agent đọc feedback mới nhất trước khi
chấp nhận kết quả mới. Không thêm Agent riêng hoặc tool ghi/xác minh tự động.

- Phạm vi ban đầu là **đúng cảnh báo hiện tại**. Chưa mở rộng thành chỉ báo người
  nhận đã xác minh dùng chung mọi cảnh báo, chưa cập nhật SIMO/ring hoặc auto-hold.
- Snapshot review được chụp khi tạo bộ tool của phiên điều tra, tối đa 50 bản ghi;
  có tổng số và cờ truncated. Nhân viên gửi review giữa phiên không làm thay đổi
  thông tin mà Agent đang đọc; lần chạy sau mới nhận review đó.
- Review có `recorded_at`, snapshot có `captured_at`; hai thời điểm này độc lập
  với cutoff giao dịch. Phản hồi nhập sau cảnh báo không bị trình bày thành thông
  tin đã tồn tại lúc giao dịch xảy ra.
- `current_for_version` phân biệt ý kiến mới nhất và lịch sử cho mỗi version.
  Feedback của cả case không được dùng như bằng chứng riêng cho một người hoặc
  thay thế nguồn giao dịch để đưa khuyến nghị hold.
- Trạng thái và mã nguồn của review được cung cấp cho Agent. **Lý do tự do mặc
  định không chia sẻ**; nhân viên chủ động tick chia sẻ nếu muốn. Khi chia sẻ,
  backend che định danh biết trong phạm vi hồ sơ và dãy số dài; cơ chế này không
  bảo đảm nhận ra mọi dữ liệu cá nhân mới viết trong câu chữ. Không nhập dữ liệu
  nhạy cảm không cần thiết.
- Nội dung nhân viên là dữ liệu để đối chiếu, không phải lệnh điều khiển prompt.
  Kết quả mới của Agent vẫn `unverified`; lưu review không huấn luyện lại model.

## API

| Method | Path | Chức năng |
|---|---|---|
| POST | `/api/staff/login` | Đăng nhập bằng username/password |
| GET | `/api/staff/me` | Danh tính nhân viên hiện tại, hoặc user=null |
| POST | `/api/staff/logout` | Thu hồi phiên nhân viên, xóa cookie |
| GET | `/api/cases/review-queue?pending_only=true&limit=20&offset=0` | Danh sách kết quả Agent hoàn thành theo cảnh báo, số lượng chờ xác minh và bản mẫu luật; yêu cầu phiên nhân viên |
| GET | `/api/cases/{alert_id}/versions?limit=20&offset=0` | Danh sách phiên bản, có next_offset |
| GET | `/api/cases/{alert_id}/versions/{version_id}` | Kết quả nguyên bản và mã nguồn có thể đối chiếu |
| GET | `/api/cases/{alert_id}/verification?limit=50&offset=0` | Lịch sử review, revision hiện tại và người đang xem |
| POST | `/api/cases/{alert_id}/reviews` | Thêm xác minh theo version và expected_revision |

Body review ví dụ, thay ID bằng phiên bản và nguồn thực tế đã đọc:

```json
{
  "version_id": "version-id-from-api",
  "expected_revision": 0,
  "outcome": "needs_information",
  "reason": "Can doi chieu them muc dich chuyen tien voi khach hang.",
  "evidence_refs": [],
  "share_with_agent": false
}
```

Không có API cập nhật/xóa lịch sử. Muốn thay ý kiến, gửi review mới từ revision
mới nhất và nêu lý do. Danh tính, created_at và revision do backend ghi.

## Code và kiểm thử

- Backend: `app/backend/cases/`, `app/backend/staff/`, các route `http/staff.py`
  và `http/case_reviews.py`; migration bổ sung trong chuỗi migration hiện tại.
- Tool: `app/backend/agent_tools.py`, `cases/context.py`; luật dẫn nguồn ở
  `app/agents/investigation/assessments.py`, hướng dẫn ở `backend/investigation_prompt.md`.
- Giao diện: `web/js/staff/session.js` quản lý đăng nhập và danh tính;
  `web/js/investigation/workspace.js` hiển thị danh sách xác minh;
  `review.js` xử lý từng phiên bản, render nguồn vẫn dùng `evidence.js`.
  `investigation/source/` định dạng nguồn thành các trường có nhãn tiếng Việt,
  số tiền và trạng thái; mở bằng chứng hoặc kết quả tool không hiện JSON thô.
- Tests: `tests/test_case_verification.py` cho auth, conflict, version, privacy,
  review → Agent mới; browser test ở `tests/browser_case_verification.py`.

```powershell
uv run python -m unittest discover -s tests -q
# Browser test cần TEST_DATABASE_URL trỏ PostgreSQL test riêng đã chuẩn bị.
# Windows dùng Edge đã cài; có thể đổi BROWSER_CHANNEL hoặc cài browser phù hợp.
uv run python tests/browser_case_verification.py
```

Browser test dùng fixture/schema riêng, model giả lập; không gọi DeepSeek thật,
không reset DB demo. Playwright thuộc dependency dev, quản lý bằng uv. Các lượt
thử này xác nhận chức năng tích hợp, không đo mức tăng độ chính xác phát hiện lừa đảo.
Kiểm thử bao gồm tự mở khu vực nhân viên sau đăng nhập, chọn phiên bản cũ/mới,
đếm danh sách chờ, trạng thái chưa có AI, lưu review và quyền chỉ xem.
