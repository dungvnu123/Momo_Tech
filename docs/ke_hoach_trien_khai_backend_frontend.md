# Kế hoạch triển khai tiếp backend và frontend Thiên La

Ngày rà soát: **28/11/2026**. Mốc code: `4c86b5e`.

Đây là kế hoạch theo mốc code lịch sử, trước khi chuyển sang DeepSeek. Các quan sát về Gemini dưới đây mô tả bản cũ; cấu hình vận hành hiện tại xem [README](../README.md).

**Cập nhật triển khai:** đợt 1 đã có trong `484ca6e`. Luồng nhân viên xác minh kết
quả Agent, lịch sử phiên bản và tool đọc review được bổ sung tiếp, xem
[hướng dẫn xác minh](xac_minh_ket_qua_agent.md). Đây là một phần BE-05/FE-05;
chưa bao gồm phân công/đóng vụ việc, SSO, kho chỉ báo liên cảnh báo hoặc run điều
tra bền vững/reconnect của BE-04.

Tài liệu này ghi những việc cần triển khai tiếp từ code hiện có. Các API, bảng
và folder ghi **đề xuất mới** là thiết kế cho bước tiếp theo, chưa phải chức năng
đã chạy. Phạm vi đợt này là lập kế hoạch; chưa thay đổi logic ứng dụng.

## 1. Cần làm gì tiếp theo?

Nền tảng AI đã đủ để tiếp tục hoàn thiện sản phẩm: có Agent điều tra, LangGraph,
tool đọc bằng chứng, tổng hợp dòng tiền, phân tích tin báo, kiểm tra giao dịch,
graph và worker xử lý sự kiện mới. Backend và hai giao diện demo cũng đã nối với AI.

Việc tiếp theo là làm cho luồng xử lý **đúng dữ liệu, ổn định khi người dùng thao tác,
có người xác minh và có lịch sử truy vết**. Thứ tự đề nghị:

1. Sửa các điểm có thể trả sai thông tin hoặc tạo nghiệp vụ trùng: định danh người
   nhận, gửi lặp vay/chuyển tiền, chuyển cảnh báo khi đang điều tra, trạng thái AI.
2. Hoàn thiện phiên điều tra và màn theo dõi công việc AI.
3. Bổ sung người xử lý, xác minh vụ việc và phản hồi có bằng chứng.
4. Xây màn quản lý kho chỉ báo; đưa kết quả đã được xác minh vào lần tra cứu sau.
5. Chuẩn bị nhận dữ liệu từ backend đối tác và triển khai có kiểm soát ngoài máy local.

Giữ một InvestigationAgent cùng bộ tool hiện tại. Chưa có nhu cầu bắt buộc thêm
Agent hoặc thay graph bằng một kiến trúc GraphRAG khác để làm các việc trên.

## 2. Những gì đã có trong code

| Phần | Đã triển khai | Phần cần nối tiếp |
|---|---|---|
| Ví khách | Đăng nhập, xem ví/khoản vay, inbox, báo tin, vay và chuyển tiền demo, xác nhận cảnh báo, lịch sử | Chống HTTP gửi lặp, trạng thái đang xử lý, phân trang; tích hợp nguồn thật ở giai đoạn sau |
| Màn đội rủi ro | Tổng quan, Lá chắn, kiểm tra giao dịch, hàng đợi có bộ lọc, graph và timeline | Phân trang đầy đủ, trạng thái công việc AI, phân công và xác minh vụ việc |
| Điều tra | SSE, Agent gọi tool, case đã lưu, đánh giá cụm/vai trò riêng, mở nguồn bằng chứng | Phiên chạy bền vững, chống chạy trùng, reconnect và lịch sử các lần điều tra |
| Luồng trực tiếp | Ghi nghiệp vụ và outbox cùng transaction; project graph; triage; Agent; lưu case | Màn vận hành, quota dùng chung và quyền sở hữu job khi chạy nhiều worker |
| Kho thông tin | Tin báo, canonical indicators, graph MENTIONS, liên kết người nhận với case AI chưa xác minh | Vòng đời xác minh, tìm kiếm chỉ báo, lịch sử nguồn, thu hồi/hết hiệu lực |
| Bảo mật | Cookie khách/đội rủi ro, API key, rate limit, che định danh, request ID | Tài khoản nhân viên riêng, vai trò và audit theo người; cấu hình triển khai thật |
| Kiểm thử | Unittest, API smoke, kiểm tra schema, bằng chứng, cutoff, retry, rollback và phân biệt ngân hàng | Browser E2E, cạnh tranh HTTP, reconnect điều tra, review và CI |

Nguồn chính: [cấu trúc dự án](project_structure.md), [luồng AI trực tiếp](ai_realtime.md),
[đánh giá cụm và vai trò](cluster_assessments.md).

### Ranh giới nghiệp vụ phải giữ rõ

- **Agent điều tra** tạo nhận định và đề xuất, chưa thực hiện giữ tiền trên hệ thống đối tác.
- **Ví demo hiện tại** thực thi kết quả kiểm tra hợp nhất Gemini với luật để ghi
  `held` hoặc `done`. Không phải mọi quyết định hold hiện tại đều chỉ do luật.
  Luật có thể nâng mức cảnh báo; khi AI lỗi/chưa cấu hình có nhánh luật thay thế.
- `held` trong demo không có nghĩa đã tích hợp cơ chế phong tỏa tài chính thật.
  Hiện chưa có reservation, giải tỏa và đối soát hoàn chỉnh.
- Cụm đáng điều tra không chứng minh mọi hồ sơ là đồng phạm. Vai trò chưa xác minh
  phải tiếp tục được trình bày đúng như màn case hiện tại.
- Lưu thêm dữ liệu giúp hệ thống có thêm nguồn để truy xuất; việc đó không tự huấn
  luyện lại model. Phản hồi đã xác minh cần được dùng để đánh giá và cải tiến có phiên bản.

Code liên quan: [quyết định ví](../app/backend/wallet/decisions.py),
[ghi nghiệp vụ](../app/backend/wallet/persistence.py),
[schema kết quả Agent](../app/agents/investigation/schemas.py).

## 3. Luồng sản phẩm cần hoàn thiện

```mermaid
flowchart TD
    A[Backend nhận và kiểm tra dữ liệu nguồn] --> B[Ghi nghiệp vụ và outbox]
    B --> C[Cập nhật graph và tổng hợp có nguồn]
    C --> D[AI sàng lọc và Agent điều tra]
    D --> E[Lưu phiên chạy và nhận định chưa xác minh]
    E --> F[Frontend hiển thị bằng chứng và thông tin thiếu]
    F --> G[Người xử lý ghi kết quả xác minh]
    G --> H[Lưu review, lịch sử và chỉ báo có trạng thái]
    H --> I[Lần sau truy xuất đúng nguồn và phạm vi]
    I --> C
```

Ví dụ: có hai hồ sơ cùng chuyển tiền về một người nhận sau giải ngân. Backend
chuẩn hóa đúng người nhận, tính số liệu và cung cấp mã giao dịch/tin báo. Agent
đánh giá tổ hợp dấu hiệu. Nhân viên mở nguồn, xác minh và ghi kết quả. Lần tra cứu
sau cho biết thông tin đến từ tin báo chưa xác minh hay nguồn đã được kiểm tra.

Chuyển 500 triệu hay chuyển ngay sau giải ngân, đứng riêng, không đủ kết luận lừa
đảo. Các ca trả tiền nhà, học phí và chuyển về tài khoản chính chủ phải có trong bộ thử.

## 4. Thứ tự triển khai

| Đợt | Kết quả cần đạt | Công việc |
|---|---|---|
| 1 — ổn định nền tảng | Cấu hình/trạng thái đúng, không gộp nhầm người nhận, không tạo nghiệp vụ trùng, không hiển thị chéo cảnh báo | BE-01, BE-02, BE-03; FE-01, FE-02, FE-04; khóa dependency Docker trong OPS-01 |
| 2 — vận hành điều tra | Có run ID, kết nối lại được, xem đủ hàng đợi và lỗi công việc | BE-04; FE-02, FE-03; mở rộng contract phân trang |
| 3 — khép vòng xác minh | Có người xử lý, review, kho chỉ báo và lịch sử phản hồi | BE-05, BE-06; FE-05, FE-06, FE-07 |
| 4 — chuẩn bị dùng ngoài local | Nguồn dữ liệu đã xác thực, phân quyền, migration, worker/load test, CI và khôi phục dữ liệu | BE-07, BE-08, OPS-01; browser E2E và nghiệm thu tích hợp |

Các yêu cầu ở đợt 4 là điều kiện trước khi mở rộng sang dữ liệu thật hoặc nhiều
người dùng, không phải việc có thể bỏ qua khi triển khai thật. Migration có phiên
bản ở BE-01 cần được thiết lập trước khi thêm các bảng review/run/chỉ báo.

## 5. Backend cần triển khai

### BE-01. Trạng thái hệ thống và khởi tạo database an toàn

**Hiện tại:** `/health` trả trạng thái tiến trình; `create_app()` chỉ mount backend
khi schema đã tồn tại. `/api/overview` trả `ai_mode="gemini"` cố định. Migration
bổ sung cho outbox đã có, nhưng chưa có sổ phiên bản migration. `build.py` là lệnh
reset demo, có `DROP SCHEMA public`, không dùng để nâng cấp môi trường có dữ liệu.

**Cần làm:**

- Giữ `/health` cho kiểm tra tiến trình; thêm readiness cho kết nối DB và schema
  bắt buộc. Backend thiếu schema phải báo rõ chưa sẵn sàng.
- Trả riêng trạng thái cấu hình AI, trạng thái worker và nguồn của từng kết quả:
  Gemini, luật, đường nhanh, kênh xác thực, lỗi provider, kết quả demo đã lưu.
- Có `last_success_at` nếu đã ghi nhận lượt gọi thành công. Có key không đồng nghĩa
  provider vừa hoạt động thành công; không gọi model chỉ để vẽ trạng thái đầu trang.
- Thêm migration SQL có phiên bản, thứ tự và transaction; tách lệnh migrate, seed
  dữ liệu demo và reset. Không tự reset khi restart/deploy.
- Có hướng dẫn bootstrap kiểm tra `.env`, cổng, DB và bộ seed đầy đủ trước khi nạp.

**Sửa tại:** [app factory](../app/main.py), [mount backend](../app/backend/routes.py),
[migration bổ sung hiện có](../app/backend/events/schema.py), [DB](../app/db/).

**Nghiệm thu:** DB trống/DB mất kết nối không hiện “đã sẵn sàng”; thiếu key hoặc AI
lỗi không hiện như kết quả Gemini thành công; chạy migration hai lần không mất dữ liệu.

### BE-02. Chuẩn hóa định danh người nhận xuyên suốt

**Hiện tại:** tin báo mới và AI case links đã dùng canonical key. Một số lookup
SIMO, ring, danh bạ và lịch sử vẫn dùng `to_id`/dãy số đơn lẻ.

**Cần làm:**

- Dùng thống nhất `recipient_key = account(to_type, to_bank, to_id)` từ hàm normalize
  đang có cho các truy vấn và index có liên quan.
- Bổ sung schema/backfill an toàn cho dữ liệu cũ. Thiếu ngân hàng hoặc loại người
  nhận thì ghi chưa xác định phạm vi, không tự chọn một ngân hàng.
- Giữ tách biệt nguồn SIMO, chỉ mục ring demo, tin báo và nhận định AI chưa xác minh.
  Định danh đúng không tự nâng nguồn demo thành nguồn đã được xác thực.

**Sửa tại:** [chuyển tiền](../app/backend/wallet/transfers.py),
[tra cứu người nhận](../app/backend/wallet/recipients.py),
[lookup tri thức hiện có](../app/backend/knowledge/recipients.py),
[normalize](../app/graph/normalize.py).

**Nghiệm thu:** cùng số ở ACB và VCB không bị coi là cùng tài khoản, cùng lịch sử
người quen hoặc cùng cảnh báo đã xác định; tin báo chưa rõ ngân hàng vẫn hiện giới hạn.

### BE-03. Chống gửi lặp khoản vay và giao dịch

**Hiện tại:** nghiệp vụ và outbox đã cùng transaction. Debit `done` đã dùng
`UPDATE ... balance >= amount RETURNING`, bảo vệ số dư tại thời điểm ghi. Báo lại
cùng tin inbox đã có row lock và `report_id`. Tuy nhiên, hai HTTP request vay/chuyển
tiền có thể tạo hai mã nghiệp vụ khác nhau; event ID chống trùng không giải quyết việc này.

**Cần làm:**

- Nhận `Idempotency-Key`, scope theo tài khoản và loại thao tác; lưu hash request,
  kết quả và unique constraint cùng transaction ghi nghiệp vụ.
- Cùng key/cùng payload trả lại kết quả; cùng key/khác payload trả `409`.
- Chốt bước `warn → confirm`: phản hồi warn trả `intent_id` và token xác nhận,
  gắn với tài khoản, số tiền, người nhận canonical, nội dung và hạn xác nhận.
  Bước confirm dùng **key riêng**, tham chiếu intent gốc; retry của cùng bước giữ
  nguyên key. Như vậy thay `confirm=false` thành `true` không va quy tắc hash/409.
  Sửa nội dung phải tạo intent mới và đánh giá lại; intent đã thực thi không được
  thực thi lần thứ hai dù nhận thêm key confirm khác.
- Giữ conditional debit hiện có. FE khóa nút chỉ hỗ trợ UX, không thay ràng buộc DB.

**Sửa tại:** [persistence](../app/backend/wallet/persistence.py),
[schemas](../app/backend/wallet/schemas.py),
[loans](../app/backend/wallet/loans.py), [transfers](../app/backend/wallet/transfers.py).

**Nghiệm thu:** double click, hai request đồng thời và timeout rồi gửi lại chỉ ghi
một nghiệp vụ; số dư và số outbox event đúng; hai debit đồng thời không làm số dư âm.

### BE-04. Phiên điều tra bền vững và phân trang

**Hiện tại:** `GET /api/alerts/{aid}/investigate` vừa khởi chạy AI vừa stream;
`cases` lưu bản cuối theo cảnh báo. Chưa có resource riêng cho lần điều tra tay.

**Cần làm:**

- Tạo run bằng POST, trả `run_id`; GET trạng thái và SSE chỉ đọc run đã tạo.
- Lưu trạng thái, thời điểm, mã lỗi an toàn, trace, snapshot/cutoff, model và phiên
  bản prompt/rule. Giữ lịch sử các run, `cases` có thể tiếp tục là bản kết quả mới nhất.
- Chống hai người hoặc một lần reconnect tạo hai run trùng; quy định rõ lúc nào
  được “chạy lại”. Reload trình duyệt vẫn mở được run đang chạy hoặc kết quả đã lưu.
- SSE có thứ tự event và cơ chế tiếp tục bằng cursor/Last-Event-ID hoặc đọc snapshot
  run khi kết nối lại. Ngắt xem stream không mặc nhiên hủy job.
- Thêm phân trang có thứ tự ổn định cho alerts, ai_events và lịch sử ví. Dùng cursor
  và khóa phụ ID để tránh trùng/mất bản ghi khi có dữ liệu mới; whitelist sort hiện có được giữ.

**Sửa tại:** [API alerts](../app/backend/http/alerts.py),
[adapter điều tra](../app/backend/integration/investigation.py),
[lưu case](../app/backend/cases/repository.py),
[API realtime](../app/controller/ai/realtime.py).

**Nghiệm thu:** reconnect không gọi lại model cho cùng run; xem lại được hai lần
điều tra cùng cảnh báo; xem được cảnh báo thứ 151; case lỗi không ghi đè kết quả tốt trước đó.

### BE-05. Người xử lý, xác minh và audit vụ việc

**Hiện tại:** có nhãn `unverified`, nhưng chưa có quy trình review và tài khoản
nhân viên riêng. Mật khẩu đội rủi ro đang dùng chung; case AI có thể được chạy lại.

**Cần làm:**

- Nhận diện từng nhân viên và phân quyền tối thiểu: người xem, người điều tra,
  người duyệt, quản trị. Chọn tài khoản nội bộ hoặc kết nối định danh của đối tác.
- Có phân công và trạng thái nghiệp vụ đề xuất: `open`, `in_review`, `needs_information`,
  `closed`. Trạng thái này độc lập với verdict và tình trạng run AI.
- Review lưu người, thời điểm, lý do, bản run được xem và mã bằng chứng. Cho phép
  ghi nhận cảnh báo sai, cần thêm dữ liệu hoặc rủi ro đã được xác minh theo quy trình.
- Lưu lịch sử review và audit; dùng version/điều kiện cập nhật để hai người không
  âm thầm ghi đè nhau. Chạy AI lại không sửa/xóa review đã ghi.
- Phê duyệt hành động tài chính, nếu có sau này, phải có policy và quyền riêng;
  đóng vụ việc không đồng nghĩa đã giải tỏa hoặc chuyển tiền.

**Mở rộng tại:** [cases](../app/backend/cases/), [HTTP](../app/backend/http/),
[security](../app/security/), [middleware](../app/middleware/).

**Nghiệm thu:** người chỉ xem không duyệt được; lịch sử xác định ai đã làm gì;
review luôn gắn đúng phiên và bằng chứng; kết quả AI mới không xóa kết luận người xử lý.

### BE-06. Tiếp nhận báo tin, kho chỉ báo và phản hồi

**Hiện tại:** báo tin từ inbox đã lưu `reports` + outbox; có canonical indicators,
graph và liên kết case. Lá chắn nhập tự do chỉ phân tích rồi trả response, không
tự lưu thành báo tin. Chưa có màn/API quản lý vòng đời chỉ báo đã xác minh.

**Cần làm:**

- Tách rõ “phân tích thử” và “gửi báo tin”. Chỉ khi người dùng thực sự gửi báo tin
  mới lưu nguồn, thời gian, người gửi và phát outbox; chống gửi trùng.
- Cho tra cứu tài khoản/ví, số điện thoại và URL theo định danh chuẩn, kèm nguồn,
  số báo tin, lần thấy đầu/cuối, thời điểm xác minh và phạm vi hiệu lực.
- Quản lý trạng thái đề xuất `unverified`, `verified`, `rejected`, `expired`; có
  lịch sử thay đổi. Chỉ báo được rút lại phải ngừng tác động tới lần tra cứu sau.
- Giữ nguồn tin báo, suy luận AI và xác minh của người thành các lớp riêng. Không
  lấy “nhiều người báo” hoặc case suspicious làm bằng chứng tự động đã xác minh.
- Nếu thêm tool tra cứu chỉ báo đã kiểm tra, đăng ký vào bộ tool hiện tại và trả
  cả nguồn/trạng thái/cutoff; không cần thêm một Agent riêng cho việc tra cứu.
- Lưu phản hồi đã xác minh thành tập đánh giá có phiên bản. Đo riêng báo nhầm,
  bỏ sót, vai trò nạn nhân và độ phủ bằng chứng trước/sau khi sửa prompt hoặc luật.

**Mở rộng tại:** [knowledge](../app/backend/knowledge/),
[inbox](../app/backend/wallet/inbox.py), [shield HTTP](../app/backend/http/shield.py),
[graph ingestion](../app/graph/ingestion/), [đánh giá AI](../app/ai/evaluation/).

**Nghiệm thu:** cùng tài khoản đúng ngân hàng truy được nguồn; chỉ báo chưa xác minh
hiện đúng nhãn; thu hồi chỉ báo được phản ánh; bấm phân tích thử không tự ghi danh sách nghi vấn.

### BE-07. Vận hành worker và tải đồng thời

**Giữ lại:** outbox, SKIP LOCKED, lease 5 phút, retry tối đa 3 lần, rollback,
receipt chống phát lại graph và `waiting_for_model` đều đã có.

**Cần làm trước khi chạy nhiều worker/người dùng:**

- Bổ sung claim token/version và heartbeat khi cần. Worker đã mất lease không
  được ghi đè kết quả hoặc side effect của worker nhận sau; kiểm tra ownership
  phải bao phủ lưu case/cập nhật kết quả, không chỉ lệnh `finish()`.
- Quota hiện theo process; nếu thêm replica phải có ngân sách AI dùng chung và
  quan sát được retry/backoff. Tách entry point worker khi cần, giữ PostgreSQL outbox.
- Theo dõi pending/running/failed/waiting, tuổi job cũ nhất, số lần thử, latency
  và mã lỗi; cho retry có quyền bằng API hiện có.
- Load test rồi bổ sung connection pool/tách SQL blocking ở điểm nghẽn; giữ
  transaction ngắn, không giữ DB lock trong lúc chờ model.

**Sửa tại:** [jobs](../app/ai/realtime/jobs.py), [service](../app/ai/realtime/service.py),
[DB connection](../app/db/connection.py), [backend store](../app/backend/store.py).

**Nghiệm thu:** worker A hết lease, B nhận lại thì A không ghi đè B; quota không
nhân lên theo số replica; API vẫn đáp ứng khi điều tra chạy và backlog được nhìn thấy.

### BE-08. Nhận dữ liệu từ hệ thống nghiệp vụ thật

- Chốt hợp đồng với backend đối tác: hồ sơ/eKYC, giải ngân, giao dịch, tin báo và
  nguồn cảnh báo. Mỗi bản ghi có `source_system`, `source_id`, thời gian xảy ra,
  thời gian nhận, phiên bản và khóa chống gửi lặp.
- Xác thực nguồn gửi; không tin cờ SIMO, chủ tài khoản hay kết quả eKYC chỉ vì
  frontend gửi lên. Tên trùng/khác không thay kiểm tra sở hữu tài khoản từ đối tác.
- Chốt event nào kích hoạt AI; giữ cutoff/sequence và xử lý sự kiện đến muộn có
  chính sách rõ. Chưa mặc nhiên đánh lại mọi hồ sơ lịch sử khi có dữ liệu mới.
- Bổ sung từng nguồn vào bản tổng hợp: realtime hiện để thiếu eKYC/DPD trong một
  số đặc trưng, không coi giá trị chưa biết là 0/an toàn.
- Xác định backend nào có thẩm quyền giao dịch. Nếu ví demo tiếp tục mô phỏng thì
  chỉ nối callback/trạng thái từ đối tác; không xây thêm core banking trong dự án này.
- Nếu sau này tự thực thi giữ/giải tỏa, cần ledger/reservation, chuyển trạng thái
  idempotent, callback/settlement, đối soát và kiểm tra quyền trước khi bật.

**Nghiệm thu:** phát lại cùng source không tạo trùng; truy ngược được nguồn từng
bằng chứng; một hành vi chuyển hợp lệ không bị kết luận gian lận chỉ vì số tiền lớn.

## 6. Frontend cần triển khai

| Mã | Chức năng và việc cần làm | File/folder hiện tại | Phụ thuộc |
|---|---|---|---|
| FE-01 | API client có timeout/AbortController, chuẩn hóa lỗi 401/403/409/422/429/5xx, request ID để tra lỗi; màn tải lỗi có retry, không giữ cờ loaded thành công khi lần tải đầu thất bại; hiển thị mode thực tế | [core](../web/js/core.js), [navigation](../web/js/navigation.js), [wallet core](../web/vi/js/core.js) | BE-01 và hợp đồng lỗi |
| FE-02 | Quản lý request/stream theo `alert_id` + `run_id`; response cũ không được cập nhật màn mới; có chạy/đã xong/lỗi/kết nối lại; giữ hoặc đóng stream khi rời màn theo quy tắc rõ | [state](../web/js/investigation/state.js), [runner](../web/js/investigation/runner.js), [graph](../web/js/investigation/graph.js) | Guard chuyển màn làm ngay; run/reconnect cần BE-04 |
| FE-03 | Phân trang queue, giữ filter/sort, xem đủ bản ghi; màn công việc AI có trạng thái, attempts, mã lỗi, thời điểm và retry có quyền; polling không nuốt lỗi, không chỉ theo 20 event mới nhất | [queue](../web/js/investigation/queue.js); đề xuất thêm `activity.js` cùng folder | BE-04, BE-07; API events/process/retry đã có |
| FE-04 | Khóa nút vay/chuyển/xác nhận khi pending; giữ key của cùng bước khi retry, bước confirm có key riêng gắn intent gốc; nội dung sửa thì kiểm tra lại; sau thành công đọc số dư/lịch sử mới; không tự retry POST tài chính nếu chưa có key | [loans](../web/vi/js/loans.js), [transfers](../web/vi/js/transfers.js), [history](../web/vi/js/history.js) | BE-03 |
| FE-05 | Màn xử lý vụ việc: phân công, trạng thái, xem các run, ghi review, yêu cầu bổ sung thông tin và lịch sử thay đổi; phân biệt AI đề nghị với người đã xác minh | [case](../web/js/investigation/case.js), [evidence](../web/js/investigation/evidence.js); đề xuất `review.js` | BE-04, BE-05 |
| FE-06 | Màn kho chỉ báo: tìm tài khoản/ngân hàng/URL/SĐT, xem nguồn và lịch sử, trạng thái xác minh, thao tác duyệt/thu hồi theo quyền; Lá chắn có hành động gửi báo tin riêng | Đề xuất `web/js/knowledge/`; nối [shield](../web/js/shield.js), [wallet inbox](../web/vi/js/inbox.js) | BE-05, BE-06 |
| FE-07 | Dashboard tách số liệu demo/lịch sử với hoạt động mới và kết quả AI thực; sửa các nhãn khẳng định “kẻ gian/kết luận cuối” ở màn cũ; hoàn thiện bàn phím, focus, vùng thông báo và màn nhỏ | [overview](../web/js/overview.js), [shield](../web/js/shield.js), [styles](../web/style.css), [wallet styles](../web/vi/vi.css) | BE-01, thống kê có provenance, review nếu hiển thị kết quả xác minh |

Điểm lỗi cần sửa trước ở FE-02: `runner.js` đang giữ EventSource cục bộ, không
đối chiếu cảnh báo hiện tại trước khi `showCase()`. `openAlert()` cũng chưa loại
response cũ. Vì vậy điều tra A rồi chuyển sang B có thể khiến dữ liệu A xuất hiện ở B.

Giữ các phần đã làm đúng: loading/validation của Lá chắn, case chưa hoàn thành,
đánh giá cụm và vai trò riêng, nhãn chưa xác minh, giới hạn độ phủ và mở nguồn tool.
Không cần thay toàn bộ frontend bằng framework khác để hoàn thiện các luồng này.

## 7. Hợp đồng API cần thống nhất trước khi chia việc BE/FE

### API đã có, tiếp tục sử dụng

| API | Vai trò |
|---|---|
| `GET /api/alerts`, `GET /api/alerts/{aid}`, `GET /api/apps/{app_id}` | Hàng đợi, chi tiết cảnh báo và timeline |
| `GET /api/alerts/{aid}/investigate` | Stream điều tra hiện tại; cần kế hoạch chuyển sang resource run |
| `GET /api/ai/realtime/events` | Danh sách công việc; cần mở rộng filter/cursor |
| `POST /api/ai/realtime/process`, `POST /api/ai/realtime/events/{event_id}/retry` | Xử lý và thử lại công việc |
| `POST /api/khach/loan`, `POST /api/khach/transfer` | Vay và chuyển demo; bổ sung idempotency |
| `POST /api/khach/report/{msg_id}` | Báo tin từ inbox và phát outbox |
| `POST /api/shield/analyze` | Phân tích tự do, hiện không lưu báo tin |

### API đề xuất mới — chưa triển khai

| API đề xuất | Đầu vào/kết quả chính |
|---|---|
| `GET /ready` | Trạng thái sẵn sàng DB/schema, response công khai tối thiểu |
| `GET /api/system/status` | Trạng thái AI/worker và lần thành công gần nhất; giới hạn quyền khi trả chi tiết |
| `POST /api/alerts/{aid}/investigation-runs` | Snapshot/options được cho phép; trả `202`, `run_id`, trạng thái và URL theo dõi |
| `GET /api/investigation-runs/{run_id}` | Trạng thái, kết quả hoặc lỗi an toàn của đúng run |
| `GET /api/investigation-runs/{run_id}/events` | SSE đọc tiến độ đã lưu, hỗ trợ tiếp tục kết nối |
| `GET /api/cases/{alert_id}/reviews` | Lịch sử review cho case hiện gắn với `alert_id` |
| `POST /api/cases/{alert_id}/reviews` | Run tham chiếu, nhận định người xử lý, lý do, mã bằng chứng và version kỳ vọng |
| `PATCH /api/cases/{alert_id}/workflow` | Phân công/trạng thái nghiệp vụ, độc lập với verdict AI |
| `POST /api/reports` | Gửi báo tin chủ động, nguồn/thời điểm và khóa chống gửi lặp |
| `GET /api/knowledge/indicators` | Tra cứu có filter/cursor, nguồn và trạng thái xác minh |
| `POST /api/knowledge/indicators/{indicator_id}/reviews` | Duyệt, từ chối hoặc thu hồi theo quyền; luôn lưu lịch sử |

Đây là tên đề xuất để chốt contract, không phải lệnh gọi được ngay. API điều tra
độc lập `POST /api/investigations` hiện có vẫn được giữ; không đổi nghĩa endpoint
này thành API tạo run theo cảnh báo một cách âm thầm.

Quy tắc chung: ID ổn định; timestamp có múi giờ; không gửi key model ra trình duyệt;
nguồn và mode rõ; `409` khi xung đột version/key; pagination có `next_cursor` và
`has_more`. Khi đổi response alerts hiện tại, giữ tương thích hoặc nâng phiên bản
để frontend hiện có không hỏng trong giai đoạn chuyển tiếp.

## 8. Dữ liệu và folder nên bổ sung

### Dữ liệu đề xuất

| Bảng/nhóm bảng mới | Mục đích và ràng buộc |
|---|---|
| `schema_migrations` | Phiên bản migration đã chạy; không dùng script seed làm migration |
| `idempotency_requests` | Unique theo account/operation/key, request hash, trạng thái và response |
| `transfer_intents` | Nội dung chuyển đã kiểm tra, phiên bản/hạn xác nhận, chủ tài khoản và trạng thái; confirm gắn intent, một intent chỉ thực thi một lần |
| `investigation_runs`, `investigation_events` | Lịch sử run và event có sequence; liên kết alert/snapshot và kết quả |
| `case_reviews`, `case_workflow_history` | Review bất biến, actor, run, nguồn, lý do; workflow có version để xử lý cạnh tranh |
| `audit_events` | Ai thực hiện hành động nào, đối tượng, thời gian; tránh ghi key/nội dung nhạy cảm không cần thiết |
| `indicators`, `indicator_sources`, `indicator_reviews` | Chỉ báo canonical, provenance và lịch sử xác minh; đây là mở rộng từ dữ liệu reports/graph đã có |

Nếu dùng định danh nhân viên nội bộ thì bổ sung user/role; nếu dùng hệ thống đối
tác thì lưu định danh actor đã xác thực. Không chép bảng nhân sự mới nếu đã có IdP phù hợp.

`cases` hiện có có thể giữ bản latest để tương thích. Review và chỉ báo đã xác
minh không đặt vào phần `ai_case_recipients` bị xóa/dựng lại mỗi lần lưu case AI.
Backfill và index phải được ghi thành migration, có test trên DB đã có dữ liệu.

### Vị trí code theo cấu trúc hiện tại

| Phần | Vị trí triển khai |
|---|---|
| Migration và kiểm tra schema | Mở rộng `app/db/`, đề xuất `app/db/migrations/` |
| Idempotency và ghi nghiệp vụ | `app/backend/wallet/`; tách helper/repository theo chức năng |
| Phiên điều tra, workflow, review | Mở rộng `app/backend/cases/`; route trong `app/backend/http/` |
| Tra cứu và xác minh chỉ báo | Mở rộng `app/backend/knowledge/`; route trong `app/backend/http/` |
| Nguồn đối tác | Đề xuất `app/backend/ingestion/`, adapter/schema theo từng nguồn |
| Worker, quota, ownership | `app/ai/realtime/`, `app/controller/ai/realtime.py` |
| Quyền và audit | Mở rộng `app/security/`; business permission được kiểm tra ở backend |
| Giao diện review/worker | `web/js/investigation/`, thêm file theo chức năng |
| Giao diện tri thức | Đề xuất `web/js/knowledge/` |
| Kiểm thử | Test API theo module; đề xuất `tests/e2e/` cho trình duyệt và fixture riêng |

Giữ controller mỏng, ghi transaction ở repository/service, LLM trong module AI.
Không chuyển luật nghiệp vụ sang JavaScript hoặc dồn toàn bộ phần mới vào một file.

## 9. OPS-01 — triển khai, CI và dữ liệu bền vững

- **Docker:** [Dockerfile](../Dockerfile) hiện chỉ copy `pyproject.toml` trước khi
  `uv sync`; cần copy cả `uv.lock` và dùng chế độ locked. Giữ user non-root hiện có.
- **CI:** thêm pipeline dùng `uv sync --locked`, PostgreSQL test riêng, unittest,
  kiểm tra contract và browser E2E. Gemini được giả lập ở lượt CI thông thường.
- **Artifact:** pipeline theo lô đang ghi result/trace/source ra filesystem. Compose
  mới có volume DB, chưa lưu bền app artifacts; chọn volume/PG/object store và kiểm
  tra recreate container vẫn đọc được lịch sử cần giữ. Đồng bộ đường dẫn dữ liệu demo/metrics.
- **Go-live:** TLS/reverse proxy, secret theo môi trường, tài khoản/quyền riêng,
  tắt autofill/demo public theo cấu hình và log có correlation ID. Không chạy
  `build.py` hay reset schema trong lệnh deploy.
- **Dữ liệu:** backup PostgreSQL và thử restore; nếu artifact nằm ngoài PG phải
  có chính sách giữ/khôi phục tương ứng. Môi trường staging dùng dữ liệu mô phỏng.
- **Tài liệu:** sửa các đường dẫn cũ trong system design và mô tả dữ liệu; hiện
  câu “mọi dữ liệu trong Postgres” chưa bao quát artifact pipeline trên filesystem.

Thư viện Python tiếp tục quản lý bằng **uv** và commit lockfile. Nếu chọn công cụ
browser test Python, thêm qua nhóm dev của uv; cài browser binary là bước riêng trong CI.

## 10. Bộ nghiệm thu BE + FE

| Ca | Kết quả bắt buộc |
|---|---|
| Database rỗng/mất kết nối | Readiness báo đúng; UI không giả vờ hệ thống đã sẵn sàng |
| Không key, AI timeout, đường nhanh | Mode hiển thị đúng nguồn thực thi; giữ kết quả lỗi riêng với nhận định đã lưu |
| Cùng số, khác ngân hàng | Không gộp người nhận, lịch sử quen, SIMO/ring hay nguồn đã xác định |
| Vay/chuyển double click và retry | Chỉ một nghiệp vụ; same key/different body bị từ chối; số dư/outbox đúng |
| Giao dịch warn rồi confirm | Xác nhận đúng nội dung, không thực thi hai lần; sửa nội dung cần đánh giá lại |
| Điều tra A rồi mở B | Fetch/stream A không đè title, graph, trace hoặc case của B |
| SSE mất mạng/reload | Theo lại đúng run, không tự tạo thêm lượt AI; mở được kết quả đã lưu |
| Queue trên 150 và events trên 20 | Xem được phần còn lại; filter/cursor ổn định khi có sự kiện mới |
| Báo tin → outbox → Agent → case | Mở được nguồn đúng KT/KL/tin báo, cutoff và vai trò đúng hồ sơ |
| Báo lại một inbox | Vẫn chỉ một report/event; giữ kiểm thử đã có |
| Review và chạy lại AI | Review có actor/nguồn/version; AI không ghi đè lịch sử xác minh |
| Chỉ báo chưa rõ/đã thu hồi | Hiện đúng trạng thái và không được dùng như chỉ báo còn hiệu lực đã xác minh |
| Worker hết lease và tranh job | Worker cũ không ghi đè kết quả/side effect của owner mới |
| Chuyển tiền nhà/học phí/tài khoản chính chủ | Không kết luận lừa đảo chỉ do số tiền lớn, khác tên hoặc chuyển nhanh |
| Phân quyền và phiên hết hạn | Khách/người xem không duyệt hoặc retry trái quyền; đăng nhập lại quay về đúng màn |
| Mobile/bàn phím | Dùng được các thao tác chính; focus và trạng thái loading/lỗi rõ ràng |
| Recreate/restore | Dữ liệu nghiệp vụ, review và artifact cần lưu vẫn đọc được |

Repo hiện có 176 phương thức test unittest và API smoke riêng; đây không phải
176 kịch bản browser E2E. Kết quả 176 test đạt là mốc refactor trước đó. Lượt lập
kế hoạch này chỉ đọc code, chưa chạy lại test hay gọi Gemini. Khi triển khai,
giữ các test hiện có và thêm các ca còn thiếu trong bảng trên.

## 11. Bắt đầu chia việc ngay

- [ ] BE: chốt contract status, canonical recipient và idempotency; thiết lập migration.
- [ ] FE: xử lý guard khi đổi cảnh báo, trạng thái pending và lỗi API theo contract.
- [ ] BE + FE: làm run điều tra bền vững và pagination; dùng lại API job đã có cho màn vận hành.
- [ ] BE + FE: làm tài khoản/quyền, review vụ việc và lịch sử trước khi thêm thao tác xác minh trên UI.
- [ ] BE + FE: tiếp nhận báo tin chủ động và quản lý kho chỉ báo có nguồn/trạng thái.
- [ ] QA/triển khai: thêm E2E theo các luồng trên, CI dùng DB test, kiểm tra build và restore.

Mốc hoàn thành bản nội bộ: người dùng báo tin/chuyển tiền demo → công việc AI được
theo dõi → nhân viên mở đúng bằng chứng và xác minh → kết quả có lịch sử → lần
tra cứu sau sử dụng đúng nguồn và trạng thái. Kết nối tài chính thật là mốc riêng
với hợp đồng dữ liệu và quyền thực thi do backend có thẩm quyền quyết định.
