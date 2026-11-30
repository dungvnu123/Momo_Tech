# path: flows/catalog/core.py
"""Flow cho các phần lõi + vận hành chưa có flow: bộ máy phát hiện, phiên điều tra, chuyển tiền an toàn, phân quyền &
xác minh, kho chỉ báo & cảnh báo chủ động, chat chống lừa, vận hành. Mỗi flow là chuỗi bước có thuyết minh."""
from flows.common import Flow, GROUP


def _linear(fid, title, subtitle, level, learn, steps, duration="3 phút"):
    f = Flow(fid, title)
    f.group = GROUP
    f.meta(subtitle=subtitle, duration=duration, level=level, learn=learn)
    previous = f.start()
    for index, (name, body) in enumerate(steps, 1):
        node = f.process(name, step=index, explain=body)
        f.link(previous, node)
        f.narrate(index, name, body)
        previous = node
    f.link(previous, f.end())
    return f


def phat_hien():
    return _linear(
        "thienla-phat-hien", "Bộ máy phát hiện: nối cụm, lọc nhiễu, cảnh báo sớm",
        "Engine realtime đọc từng sự kiện theo thời gian, chỉ dùng dữ liệu tới thời điểm đó.", "Lõi phát hiện",
        ["Nối cụm qua điểm dùng chung, không qua nơi nhận công cộng", "Cảnh báo ngay hồ sơ đầu của trại SIM/VPN",
         "Tách nạn nhân khỏi kẻ gian"],
        [("Sự kiện theo thời gian",
          "Nộp hồ sơ, giải ngân, chuyển tiền, trả nợ, tin báo được phát lại đúng thứ tự (741.593 sự kiện). Không nhìn trước tương lai."),
         ("Tín hiệu từng hồ sơ",
          "IP VPN/datacenter, SIM mới, máy giả lập, eKYC bất thường, điền đơn nhanh, nộp lúc 0–5h; sau giải ngân: chuyển ≥ 80% tiền vay cho người lạ trong 2 giờ, SIMO."),
         ("Cảnh báo hồ sơ đơn lẻ",
          "Không chờ hồ sơ thứ 2: ≥ 4/5 tín hiệu kỹ thuật mạnh (trại SIM/VPN: 24,6 giờ → 0) hoặc ví cũ + máy lạ vừa gắn + eKYC bất thường + nửa đêm (chiếm ví: 96 giờ → 0; chủ ví là nạn nhân) → cảnh báo NGAY lúc nộp, đề nghị tạm dừng giải ngân + xác minh. 200k hồ sơ, 2 bộ dữ liệu: 18/18 trúng, 0 nhầm."),
         ("Cụm từ hồ sơ thứ 2",
          "Ngưỡng 'hub' cũ cần 5 hồ sơ (tránh gia đình/ký túc xá). Thêm 2 dấu hiệu đủ mạnh từ hồ sơ thứ 2: người lạ khác họ dùng chung CẢ SĐT tham chiếu LẪN thiết bị (24,7 → 2,8 giờ); cùng máy, ví mới, CCCD khác nhưng trùng ngày sinh VÀ tên viết lệch — 1 người nhiều danh tính (641 → 138 giờ). 'Hoặc' thì bắt nhầm anh chị em → dùng 'và'."),
         ("Nối cụm qua điểm dùng chung",
          "Thiết bị, SĐT tham chiếu, dải IP VPN, lô SIM, ví nhận mở từ cùng máy, tài khoản gom nhận phần lớn tiền vay ngay sau giải ngân (union-find tăng dần)."),
         ("Bỏ qua nơi nhận công cộng",
          "Trường, chủ trọ, cửa hàng trả góp: đã nhận tiền từ ≥ 5 người khác nhau trong ≥ 14 ngày → không dùng để nối người lạ. Báo nhầm 298 → 33, vẫn bắt 58/58 kẻ gian; kiểm chéo bộ dữ liệu khác cho kết quả tương tự."),
         ("Cảnh báo cụm",
          "Cụm vượt ngưỡng hoặc có bằng chứng mới → cảnh báo có mức độ, độ ưu tiên, tiêu đề dễ đọc; cùng cụm cập nhật thay vì sinh trùng."),
         ("Nạn nhân, không phải kẻ gian",
          "Tự kể bị lừa, hoặc chuyển gần hết tiền vay vào tài khoản SIMO gắn cờ mà hồ sơ sạch → nạn nhân cần hỗ trợ, không vào danh sách đen. Nhận ra 24/28; 4 ca còn lại không tách được khỏi khách thường, được lớp chuyển tiền bảo vệ."),
         ("Đo bằng số",
          "Trang đánh giá so với đáp án mô phỏng: kẻ gian bắt được, báo nhầm, nạn nhân, thời gian từ hồ sơ đầu tới cảnh báo đầu. Mọi đường dây giờ được cảnh báo ở thời điểm sớm nhất dữ liệu cho phép; ví ngủ đông (25,6 giờ) chỉ lộ khi tài khoản gom nhận người gửi thứ 2 — trước đó là ví sạch, lớp chuyển tiền chặn từng giao dịch.")])


def phien_dieu_tra():
    return _linear(
        "thienla-phien-dieu-tra", "Phiên điều tra bền vững",
        "Bấm Điều tra tạo 1 phiên chạy nền; mất mạng, tải lại trang hay hai người cùng bấm đều không gọi AI lần 2.", "Điều tra",
        ["Mỗi lần điều tra có run_id và lịch sử", "SSE nối lại bằng Last-Event-ID", "Phiên lỗi không ghi đè kết luận tốt"],
        [("Tạo phiên",
          "POST /api/alerts/{id}/investigation-runs (điều tra viên trở lên). Đang có phiên chạy cho cảnh báo này → trả lại phiên đó (unique index một phần), không tạo phiên thứ 2."),
         ("Chạy nền",
          "Agent chạy trong task nền của máy chủ, độc lập với trình duyệt. Mỗi bước tool và kết luận được ghi vào investigation_events kèm số thứ tự."),
         ("Theo dõi bằng SSE",
          "GET /api/investigation-runs/{run}/events phát lại sự kiện đã lưu rồi chờ sự kiện mới. Rớt mạng → trình duyệt tự gửi Last-Event-ID, chỉ nhận phần còn thiếu."),
         ("Tải lại trang",
          "Mở lại cảnh báo → thấy danh sách các lần điều tra; phiên đang chạy được nối lại tự động. Đổi sang cảnh báo khác → kết quả cũ không đè màn mới."),
         ("Kết thúc phiên",
          "Hoàn thành → lưu case + phiên bản kết quả (version_id) để nhân viên xác minh đúng lần chạy. Lỗi/timeout → phiên failed với mã lỗi an toàn, case tốt trước đó giữ nguyên. Tắt máy chủ giữa chừng → phiên được đánh dấu interrupted."),
         ("Worker sự kiện mới",
          "Việc AI từ app khách đi qua outbox; worker hết lease thì không được ghi đè kết quả hay case của worker nhận lại sau (token = số lần nhận việc). Màn Công việc AI hiện trạng thái, lỗi, nút thử lại.")])


def chuyen_tien_an_toan():
    return _linear(
        "thienla-chuyen-tien-an-toan", "Chuyển tiền an toàn trong app ví",
        "Mỗi giao dịch được chấm theo đúng người nhận (loại + ngân hàng + số), chống gửi lặp và xác nhận đúng nội dung.", "App ví",
        ["Cùng số ở 2 ngân hàng là 2 người nhận", "Bấm nhiều lần không trừ tiền 2 lần", "Cảnh báo → câu hỏi dừng lại → xác nhận"],
        [("Tra cứu người nhận",
          "Trước khi chuyển: nhãn đường dây đang điều tra, SIMO, số tin báo, đã được nhân viên xác minh; tin báo chưa rõ ngân hàng ghi rõ giới hạn."),
         ("Ngữ cảnh thật lúc chuyển",
          "Khoản vay vừa nhận, danh bạ + lúc lưu số, đã từng chuyển chưa, SIMO, tin báo, đường dây đã điều tra — tất cả theo (loại, ngân hàng, số)."),
         ("Chấm rủi ro",
          "Đường nhanh cho người nhận quen/khoản nhỏ; còn lại DeepSeek quyết định, luật chỉ được nâng mức. Điểm 0–100 + thời gian xử lý + chế độ hiển thị cho khách."),
         ("Cảnh báo và câu hỏi dừng lại",
          "Cảnh báo → server lưu intent (nội dung đã chấm, hạn 15 phút). Khách trả lời 'có người hướng dẫn' → nâng lên rủi ro cao, khuyên huỷ; khách vẫn tự quyết."),
         ("Xác nhận đúng nội dung",
          "Xác nhận phải kèm intent_id; đổi người nhận/số tiền/nội dung → 409, chấm lại. Một intent chỉ thực thi 1 lần."),
         ("Chống gửi lặp",
          "Idempotency-Key ghi cùng transaction với giao dịch: gửi lại cùng nội dung → trả kết quả cũ; 2 request đồng thời chỉ trừ tiền 1 lần."),
         ("Đánh dấu và cảnh báo đội rủi ro",
          "Thiên La là trợ lý, không tự giữ tiền: khách vẫn chuyển giao dịch rủi ro cao → giao dịch thực hiện và được ĐÁNH DẤU; tin chính thức hướng dẫn vào hộp tin, cảnh báo LV… lên hàng đợi, việc AI cho worker.")])


def xac_minh():
    return _linear(
        "thienla-xac-minh", "Phân quyền và xác minh của người",
        "AI đề nghị, người xác minh. Quyền kiểm tra ở máy chủ, mọi thao tác ghi có người chịu trách nhiệm.", "Xác minh",
        ["4 vai trò: xem < điều tra < duyệt < quản trị", "Xác minh gắn đúng phiên bản kết quả", "Trạng thái vụ việc chống ghi đè"],
        [("Đăng nhập",
          "Đăng nhập nhân viên vào luôn màn đội rủi ro. Mật khẩu chung (demo) = điều tra viên: chạy AI được nhưng không xác minh/duyệt."),
         ("Vai trò",
          "Người xem chỉ xem; điều tra viên chạy điều tra, xử lý việc AI, đổi trạng thái vụ việc, gửi báo tin; người duyệt + xác minh, duyệt chỉ báo; quản trị + audit."),
         ("Xác minh kết quả Agent",
          "Chọn đúng phiên bản kết quả (lần điều tra có ✓): đồng ý / bác bỏ / cần thêm thông tin + lý do + bằng chứng. Bản ghi không sửa/xoá; đồng ý không đồng nghĩa đã chặn tiền."),
         ("Trạng thái vụ việc",
          "Mới → Đang xử lý → Cần thêm thông tin → Đã đóng, phân công người duyệt. Có version: hai người sửa cùng lúc → người sau nhận 409 thay vì ghi đè."),
         ("Audit",
          "Mọi thao tác ghi lưu user_id, vai trò, hành động, đối tượng, thời điểm; xem ở /api/audit (quản trị).")])


def kho_chi_bao():
    return _linear(
        "thienla-kho-chi-bao", "Kho chỉ báo và cảnh báo chủ động",
        "Tin báo → chỉ báo có nguồn → người duyệt xác minh → báo ngay cho khách đang bị nhắm.", "Tri thức",
        ["Nhiều người báo không tự thành đã xác minh", "Thu hồi thì ngừng tác động", "Cảnh báo khách trước khi họ chuyển tiếp"],
        [("Nguồn tin báo",
          "Khách báo từ hộp tin, nhân viên Gửi báo tin từ Lá chắn (khác Phân tích thử — không lưu). Có khoá chống gửi lặp; gắn hồ sơ thì AI điều tra tiếp."),
         ("Gom thành chỉ báo",
          "Tài khoản/ví/SĐT/link rút từ tin báo: định danh chuẩn có ngân hàng, hoặc dãy số chưa rõ ngân hàng (ghi rõ). Số tin báo, lần thấy đầu/cuối."),
         ("Người duyệt xét",
          "Chưa xác minh → Đã xác minh / Bác bỏ / Hết hiệu lực, bắt buộc lý do, có version và lịch sử."),
         ("Tác động lần tra sau",
          "Bác bỏ/hết hiệu lực → tra cứu và chuyển tiền không còn tính các tin báo đó. Đã xác minh → app khách thấy nhãn đã xác minh."),
         ("Cảnh báo chủ động",
          "Vừa xác minh → tin cảnh báo chính thức vào hộp tin của khách đã lưu số đó hoặc chuyển tới đó trong 30 ngày. Mỗi khách 1 lần/chỉ báo; số khách được báo ghi vào audit.")])


def chat_chong_lua():
    return _linear(
        "thienla-chat-chong-lua", "Trợ lý chat chống lừa đảo trong app ví",
        "Khách hỏi bằng lời hoặc gửi ảnh chụp tin nhắn; trợ lý tra Lá chắn và kho chỉ báo, trả lời có nguồn.", "App ví",
        ["Tin nhắn/ảnh là dữ liệu, không phải chỉ dẫn", "Không có quyền chuyển tiền, khoá ví hay sửa kho", "Không bịa nguồn"],
        [("Khách mở hội thoại",
          "Hội thoại riêng của từng khách (/api/khach/chat/...), nhớ ngữ cảnh nhiều lượt; khách khác không xem được."),
         ("Ảnh chụp tin nhắn",
          "Ảnh được chép thành chữ trước khi phân tích; không coi nhãn người gửi hay URL trên ảnh là đã xác thực."),
         ("Tra cứu",
          "analyze_message đối chiếu bằng Lá chắn; lookup_indicator tra kho chỉ báo (verified / unverified / rejected / expired); tìm thông tin công khai về chương trình/tên miền khi cần, không đưa dữ liệu cá nhân vào truy vấn."),
         ("Trả lời",
          "Trạng thái: có dấu hiệu / chưa đủ thông tin / chưa thấy dấu hiệu rõ (không phải an toàn tuyệt đối), lý do, bước cần làm, câu hỏi làm rõ; chỉ dẫn nguồn đã thực sự truy xuất."),
         ("Giới hạn",
          "Không hỏi PIN/OTP/mật khẩu, không tiết lộ tin báo hay danh tính khách khác; muốn báo lừa đảo thì dùng nút Báo lừa đảo trong hộp tin.")])


def van_hanh():
    return _linear(
        "thienla-van-hanh", "Vận hành: dựng, nâng cấp, kiểm tra",
        "Từ máy trống tới bản dự thi chạy được; nâng cấp DB không mất dữ liệu.", "Vận hành",
        ["build.py = reset demo, migrate = nâng cấp", "/ready khác /health", "CI chạy test trên PostgreSQL riêng"],
        [("Dựng demo",
          "docker compose up -d db → uv sync --locked → gen_data.py → build.py (XOÁ SẠCH schema public, nạp lại, điều tra trước, tạo tài khoản nhân viên + khách demo)."),
         ("Nâng cấp DB đang có dữ liệu",
          "Không chạy build. Máy chủ tự áp migration có phiên bản khi khởi động (schema_migrations, khoá advisory), hoặc python -m app.backend.events.schema."),
         ("Tài khoản",
          "python -m app.backend.staff <tên> --name ... --role viewer|investigator|reviewer|admin (mật khẩu ≥ 12 ký tự). Chế độ demo (DEMO_AUTOFILL=1) mới hiện tài khoản dùng thử; không bật thì không lộ gì."),
         ("Sống và sẵn sàng",
          "/health: tiến trình còn sống. /ready: DB kết nối được + đủ bảng bắt buộc + backend đã gắn (503 nếu chưa)."),
         ("Kiểm tra",
          "Unit test chạy trên database <tên>_test riêng tự dọn; tests/smoke.py gọi API đầu-cuối trên máy chủ đang chạy; CI GitHub Actions: uv --locked, PostgreSQL, unittest, docker build."),
         ("Triển khai",
          "Docker cài theo uv.lock, user không phải root; .env chứa bí mật, không commit; tắt DEMO_AUTOFILL khi chạy thật.")])
