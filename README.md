<p align="center">
  <img src="web/assets/brand/thien-la-logo-cf4276e4a5.png" alt="Logo Thiên La" width="112" height="112">
</p>

# Momo_Tech — Thiên La

**Trợ lý AI truy vết đường dây gian lận và lừa đảo tín dụng** cho đội rủi ro của các công ty cho vay qua ví điện tử.

> “Một người bị lừa báo tin, cả đường dây lộ diện.”

Chủ đề dự thi: **Chống lừa đảo** (chính) · An ninh mạng · Trợ lý AI.

## Kiến trúc hệ thống hiện tại

[![Sơ đồ kiến trúc Thiên La: giao diện, FastAPI, luật và graph, các luồng AI, DeepSeek, PostgreSQL và theo dõi vận hành](docs/images/thien-la-kien-truc.png)](docs/images/thien-la-kien-truc.png)

**Luồng chính:** Tin báo / giao dịch → Luật tìm đầu mối → Graph nối bằng chứng → AI phân tích, đề xuất → Nhân viên xác minh.

Backend, các luồng AI và realtime worker chạy trong **cùng một ứng dụng Python 3.12 / FastAPI**, dùng PostgreSQL;
DeepSeek là API model bên ngoài. Giao diện dùng HTML, CSS, JavaScript và Cytoscape.js.
Phần theo dõi token, cache, retry và lỗi chỉ đọc metadata; Docker lưu JSONL trên volume `ai_usage`.

Sơ đồ đối chiếu với source hiện tại, gồm phần theo dõi AI vừa bổ sung. Dữ liệu mô phỏng và SIMO trong dự án
chưa kết nối ví / ngân hàng thật. [Xem sơ đồ SVG](docs/images/thien-la-kien-truc.svg).

## Tài liệu

- [docs/ui_ux.md](docs/ui_ux.md) — thiết kế giao diện đội rủi ro và ví khách, hệ thống màu, định dạng và các luồng sử dụng.
- [docs/cai_tien_ai_va_danh_gia.md](docs/cai_tien_ai_va_danh_gia.md) — eKYC/DPD theo snapshot, đánh giá tiếp cụm lớn và kết quả đo lịch sử trên 18 tình huống mô phỏng.
- [docs/xac_minh_ket_qua_agent.md](docs/xac_minh_ket_qua_agent.md) — Agent tự điều tra, nhân viên xác minh theo phiên bản, lịch sử và tool đọc phản hồi.
- [docs/project_structure.md](docs/project_structure.md) — cấu trúc theo chức năng và middleware.
- [docs/ai_observability.md](docs/ai_observability.md) — liên kết log AI theo ca, thống kê token và hàng đợi chỉ đọc; không gọi thêm model.
- [docs/minh_chung_hackathon_20261202.md](docs/minh_chung_hackathon_20261202.md) — lượt đo AI thật trên 30 tin mô phỏng được chốt nhãn trước khi chạy, kết quả đầy đủ và cách trình bày demo.
- [docs/ke_hoach_trien_khai_backend_frontend.md](docs/ke_hoach_trien_khai_backend_frontend.md) — đầu việc backend/frontend còn lại, thứ tự triển khai và tiêu chí nghiệm thu.
- [docs/system_design.md](docs/system_design.md) — thiết kế hệ thống, đánh giá, đối chiếu thủ đoạn thực tế 2026 (có nguồn).
- [docs/Thien_La_gioi_thieu.docx](docs/Thien_La_gioi_thieu.docx) — bản giới thiệu đề tài.
- [docs/huong_dan_su_dung.md](docs/huong_dan_su_dung.md) — **hướng dẫn sử dụng** đầy đủ (app khách, màn đội rủi ro, vận hành, xử lý sự cố).
- HDSD 1 trang A4 để nộp: `uv run --with pymupdf python docs/tools/make_hdsd.py --link <địa chỉ>` → `docs/hdsd/HDSD_Thien_La.pdf`
  (chứa tài khoản dùng thử nên **không commit**).

## Chạy

Hạ tầng: **PostgreSQL 16 trong Docker** + web app FastAPI. Cấu hình ở `.env` (chép từ `.env.example`, **không commit**).
Dữ liệu nghiệp vụ, đồ thị và cache AI nằm trong Postgres: schema `public` (nghiệp vụ, cảnh báo, app khách), `graph` (đồ thị bằng chứng), `ai_cache`
(bộ nhớ đệm AI). Lớp [app/db/](app/db/) ánh xạ tên "database" kiểu cũ (`thienla.db`, `data/graph.db`) sang schema.

```bash
cp .env.example .env               # đổi POSTGRES_PASSWORD, THIENLA_PASSWORD, THIENLA_SECRET, DEMO_PIN; điền LLM_API_KEY để dùng AI
docker compose up -d db            # Postgres ở 127.0.0.1:5433
uv sync --locked
uv run python -X utf8 gen_data.py  # sinh dữ liệu mô phỏng → data/
uv run python -X utf8 build.py     # nạp Postgres + bộ máy realtime + điều tra trước + tài khoản khách demo (~15 giây)
uv run python -m app.graph build --replace   # đồ thị bằng chứng cho API /api/investigations (tuỳ chọn)
uv run uvicorn app.main:app --host 127.0.0.1 --port 4420
# hoặc chạy app trong container:  docker compose --profile app up -d --build
```

`build.py` **xoá sạch schema `public` rồi dựng lại** — cũng là cách đặt lại dữ liệu demo về ban đầu.
Nâng cấp DB đang có dữ liệu thì **không** chạy build: server tự áp migration có phiên bản khi khởi động
(bảng `schema_migrations`), hoặc chạy tay `uv run python -m app.backend.events.schema`. Kiểm tra sẵn sàng: `GET /ready`.

| Địa chỉ | Dành cho |
|---|---|
| http://localhost:4420 | **Đội rủi ro**: Tổng quan, Lá chắn tin báo, Giám sát giao dịch, Điều tra & xác minh, Kho chỉ báo. Đăng nhập bằng tài khoản nhân viên hoặc mật khẩu truy cập `THIENLA_PASSWORD` |
| http://localhost:4420/vi/ | **App ví của khách** (demo): đăng nhập SĐT + PIN (`DEMO_PIN`), xem ví/khoản vay, hộp tin, báo lừa đảo, vay nhanh, tra cứu người nhận, chuyển tiền |
| http://localhost:4420/huong-dan.html | **Hướng dẫn đầy đủ chức năng** + thông tin trình diễn nhân viên khi `DEMO_AUTOFILL=1`; không công khai tài khoản ví |
| http://localhost:4420/flows/ | Luồng trình chiếu (Feature Flow) |
| http://localhost:4420/docs | Swagger (tắt khi đặt mật khẩu) |

**AI:** có `LLM_API_KEY` → Lá chắn, kiểm tra chuyển tiền, chatbot và Thám tử gọi **DeepSeek**.
Agent điều tra kế thừa `BaseAgent`, tối đa 12 tool call mỗi lượt, tối đa 3 lượt khi đánh giá từng hồ sơ; kiểm chứng nguồn.
Chưa có key → Lá chắn, kiểm tra chuyển tiền và điều tra cảnh báo tự rơi về **bản luật** ([app/backend/mock_ai/](app/backend/mock_ai/)),
ghi rõ `mode` trên giao diện — demo vẫn chạy được. `build.py` luôn dựng cảnh báo và kết luận mẫu bằng luật (không gọi LLM);
bấm **Điều tra** để chạy model đã cấu hình và thay kết luận mẫu. Chi tiết: [docs/backend_integration.md](docs/backend_integration.md).

**Lá chắn dùng DeepSeek làm chính** cho tin nhắn chưa xác thực. Nếu DeepSeek lỗi hoặc chưa được cấu hình,
luật dự phòng chỉ đưa cảnh báo khi có dấu hiệu rõ. Khi thiếu căn cứ, API trả `verdict: "inconclusive"`
và giao diện hiện **“Chưa thể kết luận”**. Trên ví khách, mục **“Tôi đã chuyển tiền hoặc thấy giao dịch lạ”**
cho phép mở hướng dẫn báo ngân hàng hoặc ví ngay cả khi chưa phân tích được tin.

Cấu hình DeepSeek trong `.env`:

```dotenv
LLM_API_KEY=<API key DeepSeek của bạn>
LLM_MODEL_NAME=deepseek-flash
LLM_BASE_URL=https://api.deepseek.com
```

`LLM_MODEL_NAME` để trống dùng `deepseek-flash`; `LLM_BASE_URL` để trống dùng endpoint mặc định.
Các model hiện có là `deepseek-flash` và `deepseek-v4-pro`;
xem [tài liệu model DeepSeek](https://api-docs.deepseek.com/quick_start/pricing/). Adapter DeepSeek hỗ trợ phân tích,
chat và gọi công cụ. Với `deepseek-flash`, chatbot đọc được ảnh tin nhắn và tra cứu web với nguồn trích dẫn;
`deepseek-v4-pro` chỉ dùng cho nội dung chữ và gọi công cụ trong tích hợp này.

**Nội dung hướng dẫn AI** được lưu bằng tiếng Việt trong các file riêng:

| Phần | Nơi sửa nội dung |
|---|---|
| Trợ lý mặc định | [app/agents/default/](app/agents/default/) |
| Hội thoại, đọc ảnh, lập kế hoạch, tra cứu web | [app/agents/chat/prompts/](app/agents/chat/prompts/) |
| Điều tra và đánh giá từng hồ sơ | [app/agents/investigation/](app/agents/investigation/) và [app/backend/investigation_prompt.md](app/backend/investigation_prompt.md) |
| Lá chắn, giao dịch, thực thể, sàng lọc cụm | `app/ai/{shield,transfer,entities,triage}/prompt.md` |
| Mô tả công cụ, chỉ dẫn sửa kết quả và giới hạn bằng chứng | Các thư mục `prompts/` trong `app/agents/`, `app/ai/`, `app/backend/`, `app/tools/` |

File `.md` chứa chỉ dẫn và mẫu ghép biến; file `.json` chứa danh mục mô tả, phản hồi bằng tiếng Việt.
Tên công cụ, trường JSON, giá trị enum và dữ liệu nguồn giữ nguyên để tương thích API.
Python giữ phần ghép dữ liệu, cấu trúc và luật kiểm tra. Sau khi sửa file, khởi động lại ứng dụng để áp dụng đồng bộ;
nếu chạy Docker, dựng lại image và cập nhật container bằng `docker compose --profile app up -d --build app`.

**Lúc chuyển tiền (app khách):** mỗi giao dịch được chấm điểm rủi ro 0–100 kèm thời gian xử lý. Người nhận nằm trong
**đường dây đã điều tra** (bảng `ring_accounts`: nhận tiền từ ≥ 2 hồ sơ của cùng 1 vụ), trong SIMO hoặc đã bị báo → cảnh báo rủi ro cao (khách tự quyết).
Cảnh báo kèm câu hỏi "có ai đang hướng dẫn bạn chuyển không?" — trả lời *có* → cảnh báo rủi ro cao (khách tự quyết). Người nhận quen / khoản nhỏ không
tín hiệu → đường nhanh, không gọi AI.

**Chế độ trình diễn:** đặt `DEMO_AUTOFILL=1` → màn đội rủi ro tự đăng nhập. App khách luôn nhập SĐT và PIN được cấp riêng; không có danh sách tài khoản công khai.
Chế độ này **trả mật khẩu cho trình duyệt** — chỉ bật khi demo.

**Mô phỏng hoạt động:** tab Điều tra & xác minh → mở **Phòng mô phỏng** → **▶ Bật mô phỏng** (hoặc `SIM_AUTOSTART=1`): tự sinh khoản vay + chuyển tiền
ngẫu nhiên, phần lớn bình thường, một phần là lừa — đếm số vụ lừa bị chặn và số giao dịch bình thường bị làm phiền.
Mô phỏng luôn dùng bản luật (không tốn lượt gọi AI).

**Kịch bản demo đầu-cuối:** đăng nhập app khách → mở tin nhắn lạ trong hộp tin → vay nhanh → chuyển tiền theo tin →
giao dịch bị **cảnh báo rủi ro cao** kèm lý do → "Báo lừa đảo" → sang màn đội rủi ro, cảnh báo `LV…` hiện trên hàng đợi.

## AI làm gì, luật làm gì (đã đo)

Luật và đồ thị tìm cụm có quan hệ; AI đọc tin báo tự do, nhận ra lời kể của nạn nhân và đề xuất cách xác minh.
Lượt đo ngày 02/12/2026 dùng **30 tin mô phỏng mới, nhãn được chốt trước khi gọi DeepSeek**, gồm 10 tin lừa,
10 tin hợp lệ và 10 lời kể của nạn nhân. Đây là dữ liệu do AI soạn và được rà nhãn, chưa phải kiểm chứng trên người dùng thật.

| Chỉ tiêu trên toàn bộ nhóm đã chọn | Luật | AI |
|---|---:|---:|
| Phản hồi dùng được | 30/30 | 26/30 |
| Tin lừa được cảnh báo | 8/10 | 7/10 |
| Cảnh báo nhầm tin hợp lệ | 3/10 | 0/10 |
| Nhận ra người báo là nạn nhân | 3/10 | 9/10 |
| Trích đúng số nhận tiền được gắn nhãn* | 13/13 | 0/13 |

Lượt đo ngày 02/12 ghi nhận **4 lỗi đầu ra**. *Khi đó, 13 số nhận tiền thiếu tên ngân hàng hoặc thuộc loại ví ngoài định dạng được hỗ trợ.
Bản cập nhật sau lượt đo giữ số có ngữ cảnh nhận tiền trong mục **Số nhận tiền cần xác minh** và hỏi tên ngân hàng hoặc ví trên biên lai.
[Kết quả gốc và cách kiểm tra](docs/minh_chung_hackathon_20261202.md).

Ngày 03/12, chạy lại đúng 30 tin với DeepSeek trên bản `d8a8801` cho **27/30 phản hồi AI hợp lệ**, cảnh báo 8/10 tin lừa,
báo nhầm 0/10 tin hợp lệ và nhận ra 9/10 nạn nhân. Luồng AI giữ 10/13 số nhận tiền để hỏi thêm, bộ luật giữ 13/13.
Trong ba ca AI lỗi ở bản đó, bộ luật dự phòng gắn nhãn an toàn cho một tin lừa và một lời kể của nạn nhân.
[Đối chiếu hai lượt gọi DeepSeek](eval/evidence/shield-repeat-20261203/so_sanh.md).

Sau khi sửa bộ luật, cả ba ca trên đều có cảnh báo khi phát lại ngoại tuyến. Người bị lừa được hướng dẫn dừng gửi tiền,
giữ biên lai và liên hệ ngân hàng hoặc ví qua kênh chính thức. Khi chạy riêng bộ luật trên đủ 30 tin, hệ thống cảnh báo
9/10 tin lừa và báo nhầm 3/10 tin hợp lệ. [Kết quả trước và sau khi sửa, theo từng nhóm tin](eval/evidence/shield-repeat-20261203/kiem_tra_du_phong.md).

**Lượt đo mới nhất (03/12, bản `f790bc4`), 169 tin mô phỏng trong 5 bộ, trong đó một bộ 30 tin do thành viên khác viết
độc lập:** DeepSeek phản hồi hợp lệ 168/169, cảnh báo **61/62 tin lừa** (ca còn lại là lỗi AI, luật dự phòng bắt được → **62/62**),
cảnh báo 43/43 lời kể nạn nhân và nhận ra 42/43 (cờ nạn nhân đúng 42/47 — 5 lần gắn cho lời kể "bị nhắm tới nhưng chưa trả"),
**báo nhầm 0/64 tin thường**; ~2.500 token/tin, trễ trung vị 3,1 giây. Trên bộ độc lập, lần chấm đầu: AI 10/10 tin lừa,
bộ luật cũ chỉ 1/10 và luật mới (trước khi mở rộng theo bộ này) 0/10; bộ độc lập thứ hai R30 (chỉ luật): 5/10 tin lừa,
báo nhầm 2/10; bộ 100 ca (chấm lần đầu): 14/34 tin lừa, báo nhầm 5/33. Trên biến thể gõ chat/gõ sai luật chưa từng gặp,
luật sau khi vá còn ~80% tin lừa, ~60–70% nạn nhân — luật dự phòng chỉ là lưới an toàn khi AI lỗi.
Prompt đã được chỉnh sau lượt đầu (bớt báo nhầm, thêm nạn nhân bị chiếm tài khoản/giả chữ ký), nên đây không phải phép thử mù hoàn toàn.
[Báo cáo đầy đủ và kết quả từng tin](eval/evidence/shield-rules-ai-20261203/ket_qua.md).

Các số liệu 24 tin, 58 hồ sơ gian lận và giá trị khoản vay trong [docs/system_design.md — mục 8b–8c](docs/system_design.md)
là thử nghiệm lịch sử trên dữ liệu mô phỏng, không phải tiền đã cứu được hoặc độ chính xác vận hành thật.
Lượt đo Lá chắn này không đánh giá độ chính xác của Thám tử điều tra hay phần kiểm tra giả thuyết IP.

## Kiểm tra

Luồng AI cho sự kiện mới từ app khách, cập nhật graph và tự điều tra:
[docs/ai_realtime.md](docs/ai_realtime.md). Trình chiếu ở
`/flows/#/thienla-ai-realtime`. Worker bật mặc định; có thể tắt bằng
`AI_REALTIME_ENABLED=0` để xử lý từng sự kiện qua API.

```bash
uv run python -m unittest discover -s tests          # chạy trên database <tên>_test riêng, tự dọn
uv run python -X utf8 build.py && python tests/smoke.py .env   # server đang chạy ở :4420 — 62 phép thử API đầu-cuối
```

Test đơn vị cần để trống `THIENLA_PASSWORD`, `DEMO_AUTOFILL`, `APP_API_KEY`, `LLM_API_KEY`, `STAFF_TEST_ENABLED` (đặt rỗng khi chạy).
Các test adapter DeepSeek dùng phản hồi giả lập, không gọi API thật: `uv run python -m unittest discover -s tests -p test_deepseek.py -v`.

## Luồng trình chiếu

**Tài liệu flow đầy đủ (21 luồng, sinh tự động từ định nghĩa):** [docs/flows.md](docs/flows.md).

Dựng lại bằng `uv run python -X utf8 flows/build_flows.py`, mở `/flows/`, chọn nhóm **Thiên La**, bấm ▶ Trình chiếu:
- `thienla-kien-truc`: từ 200.000 hồ sơ tới đường dây (khối 3D).
- `thienla-ca-du-vay`: ca thật Công an An Giang cảnh báo 09/11/2026, ca demo chính.
- `thienla-agent-dieu-tra`, `thienla-backend-agent-pipeline`, `thienla-ai-batch-pipeline`: vòng điều tra của agent, pipeline backend → agent, pipeline AI theo lô.
- `thienla-vong-doi-ho-so`, `thienla-realtime`, `thienla-hang-doi`: vòng đời hồ sơ, bộ máy realtime, cách dùng hàng đợi.
- `thienla-app-khach`, `thienla-mo-phong`, `thienla-ha-tang`: app khách đầu-cuối, bộ mô phỏng, hạ tầng + bảo mật.

## Dữ liệu mô phỏng
Toàn bộ là dữ liệu giả (thương hiệu “F1 Vay” hư cấu). Thư mục `data/` không commit — sinh lại bằng seed cố định
(`uv run gen_data.py`): 200.000 hồ sơ + eKYC, lịch trả, lần trả, chuyển tiền, tin báo, `ground_truth.json` (chỉ dùng để chấm điểm).

## Trạng thái

Đăng nhập đội rủi ro: đặt `THIENLA_PASSWORD` và `THIENLA_SECRET` trong `.env`.
Tài khoản nhân viên test trên server: đặt `STAFF_TEST_ENABLED=1`,
`STAFF_TEST_USERNAME`, `STAFF_TEST_PASSWORD` trong `.env`, rồi chạy
`docker compose --profile app up -d --build app`. Tài khoản reviewer được tạo khi
app khởi động; xem [hướng dẫn xác minh](docs/xac_minh_ket_qua_agent.md).
Để trống mật khẩu thì chạy local không cần đăng nhập. Khi đặt mật khẩu, API
hồ sơ/điều tra yêu cầu phiên cookie hoặc khóa service hợp lệ; Swagger/OpenAPI
được tắt. Lá chắn và thống kê tổng hợp vẫn công khai, có giới hạn lượt gọi.
Chỉ bật `THIENLA_BEHIND_PROXY=1` khi chạy sau reverse proxy do mình quản lý.

- [x] BaseAgent + LangGraph, AgentManager và controller FastAPI
- [x] Module graph dữ liệu riêng: PostgreSQL (schema `graph`), quan hệ có nguồn bằng chứng và graph con NetworkX
- [x] Agent điều tra kế thừa BaseAgent, gọi tool có giới hạn và client DeepSeek
- [x] AI phân tích tin báo, hợp nhất thực thể, sàng lọc cụm và đánh giá giao dịch
- [x] Sinh dữ liệu mô phỏng + baseline luật
- [x] Tài liệu thiết kế
- [x] Backend dựng cụm ứng viên, giao diện và luồng điều tra gọi AI
- [x] PostgreSQL + Docker, app ví khách, mô phỏng hoạt động
- [x] Triển khai online

## Tài sản có sẵn, bên thứ ba và công cụ AI

Khai báo theo quy định sở hữu trí tuệ của cuộc thi. Phần không liệt kê dưới đây do đội tạo ra trong thời gian cuộc thi.

**Tài sản có sẵn của thành viên đội**

| Tài sản | Dùng vào | Ghi chú |
|---|---|---|
| [feature-flow](https://github.com/hoangvunghi/feature-flow) (v0.3.0) | Bộ vẽ và trình chiếu 21 luồng ở `/flows/` | Công cụ của thành viên đội, commit đầu 23/11/2026 — trước khi bắt đầu repo Thiên La (27/11/2026). Nội dung các luồng Thiên La (`flows/`) viết trong thời gian thi. |

**Thư viện mã nguồn mở**

| Thư viện | Phiên bản | Giấy phép |
|---|---|---|
| FastAPI | 0.165 | MIT |
| Pydantic | 2.14 | MIT |
| LangGraph | 1.2 | MIT |
| Uvicorn | 0.54 | BSD-3-Clause |
| HTTPX | 0.29 | BSD-3-Clause |
| NetworkX | 3.7 | BSD-3-Clause |
| python-dotenv | 1.2 | BSD-3-Clause |
| psycopg | 3.3 | LGPL-3.0 (dùng như thư viện, không sửa mã) |
| Cytoscape.js | 3.30.2 | MIT |
| three.js | r160 | MIT |
| Lenis | 1.1.18 | MIT |
| GSAP + ScrollTrigger | 3.12.5 | GSAP Standard License (miễn phí, kể cả dùng thương mại) |
| PostgreSQL | 16 (Docker) | PostgreSQL License |

**Phông chữ:** Be Vietnam Pro, Inter Tight — SIL Open Font License 1.1 (qua Google Fonts).

**Dịch vụ bên thứ ba:** DeepSeek API — model AI chạy trong sản phẩm (Lá chắn, kiểm tra chuyển tiền, chatbot, Thám tử),
dùng theo điều khoản của DeepSeek. Thiếu key thì sản phẩm tự chạy bằng bản luật.

**Công cụ AI hỗ trợ phát triển:** Claude Code (Anthropic) và Codex (OpenAI) — hỗ trợ viết code, tài liệu và kiểm thử. Đội chịu trách nhiệm
về thiết kế, các tín hiệu phát hiện, cách đo và toàn bộ nội dung đã nộp.

**Dữ liệu:** 100% mô phỏng, tự sinh bằng `gen_data.py` (seed cố định). Thương hiệu "F1 Vay" là hư cấu; không dùng dữ liệu
khách hàng, dữ liệu nội bộ của tổ chức nào hay tên ngân hàng thật.

## Môi trường phát triển

Toàn bộ dự án dùng **uv**, Python **3.12** (xem `.python-version`). Khai báo
thư viện trong `pyproject.toml`, commit `uv.lock` để đồng bộ phiên bản.

```bash
uv sync --locked
uv run uvicorn app.main:app --reload
uv run python -m unittest discover -s tests -v
uv run gen_data.py
```

Thêm thư viện bằng `uv add <package>`, công cụ phát triển bằng
`uv add --dev <package>`. Không dùng `requirements.txt` hoặc cài thư viện trực
tiếp vào môi trường bằng pip. Phần nền tảng dùng FastAPI, Pydantic, LangGraph
và uvicorn. Agent điều tra dùng HTTP API DeepSeek; xem hướng dẫn cấu hình AI ở trên.

Mở `http://127.0.0.1:8000/docs` để xem API. Điều tra bằng
`POST /api/investigations` với `app_id`, không cần chọn agent. Ứng dụng khởi
động được khi chưa có key: Lá chắn / kiểm tra chuyển tiền / điều tra cảnh báo rơi về bản luật; riêng `POST /api/investigations` trả `503` nếu thiếu cấu hình LLM.
API agent mặc định cũ vẫn dùng client được truyền vào `create_app()`.

Nếu `uv` chưa có trong PATH, bản cục bộ của workspace này nằm tại
`.tools/bin/uv.exe`; ví dụ PowerShell: `.\.tools\bin\uv.exe sync --locked`.
Thư mục `.tools/` không được commit; máy khác cần cài uv trước.

Chi tiết mở rộng nền tảng: [docs/agent_foundation.md](docs/agent_foundation.md).

Graph dữ liệu: [docs/data_graph.md](docs/data_graph.md).

Tool truy vấn graph: [docs/graph_tools.md](docs/graph_tools.md).

Tổng hợp dòng tiền, đánh giá cụm và vai trò từng hồ sơ có nguồn kiểm chứng:
[docs/cluster_assessments.md](docs/cluster_assessments.md).

Agent điều tra và cấu hình DeepSeek: [docs/investigation_agent.md](docs/investigation_agent.md).

Toàn bộ module AI và cách kiểm tra: [docs/ai_pipeline.md](docs/ai_pipeline.md).

Pipeline thử theo lô từ backend, bổ sung graph bằng AI rồi điều tra:
[docs/ai_batch_pipeline.md](docs/ai_batch_pipeline.md). API
`POST /api/ai/pipeline/run` và CLI `uv run python -m app.ai pipeline`
chạy trên bản snapshot riêng, không thay kết quả đang phục vụ giao diện.
Xem [Feature Flow của pipeline theo lô](http://127.0.0.1:4420/flows/#/thienla-ai-batch-pipeline).

```bash
uv run python -m app.agents.investigation --app-id HS00001 --demo --stream
```

```bash
uv run gen_data.py
uv run python -m app.graph build --replace
uv run python -m app.graph inspect app:HS00001 --depth 2
```
