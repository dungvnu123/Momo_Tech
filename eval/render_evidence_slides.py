"""Render seven Vietnamese evidence slides from the measured Shield summary.

Local Edge/Playwright only: no remote fonts, images, model calls or credentials.
"""
import argparse
import html
import hashlib
import json
from pathlib import Path


CSS = """
@page { size:1280px 720px; margin:0 }
* { box-sizing:border-box }
body { margin:0; color:#242431; font-family:'Segoe UI',Arial,sans-serif; background:#faf7fa }
.slide { width:1280px; height:720px; position:relative; overflow:hidden; background:#fffdfd;
 padding:42px 62px 48px; break-after:page; page-break-after:always }
.slide:last-child { break-after:auto; page-break-after:auto }
.slide::before { content:''; position:absolute; top:0; left:0; width:100%; height:8px; background:#a50064 }
.eyebrow { font-size:16px; letter-spacing:1.8px; font-weight:700; color:#a50064; margin:0 0 17px }
h2 { font-size:37px; line-height:1.2; margin:0 0 20px; letter-spacing:-.5px }
h3 { font-size:21px; margin:0 0 12px; line-height:1.3 }
p { font-size:20px; line-height:1.5; margin:0 0 13px }
.lead { font-size:25px; line-height:1.5; color:#535768 }
.small { font-size:16px; line-height:1.45 }
.tiny { font-size:14px; line-height:1.4 }
.muted { color:#686878 }
.columns { display:grid; grid-template-columns:1fr 1fr; gap:23px }
.three { display:grid; grid-template-columns:repeat(3,1fr); gap:17px }
.card { border:1px solid #e7dfe7; background:white; border-radius:14px; padding:21px }
.soft { background:#faeef5; border-color:#efdce7 }
.dark { background:#2c2539; color:white; border-color:#2c2539 }
.dark p { color:#ece2ec }
.tag { display:inline-block; border-radius:24px; padding:7px 12px; color:#8e075a; background:#f5e2ee; font-size:15px; margin:0 6px 9px 0 }
.metric { font-size:36px; font-weight:700; color:#a50064; line-height:1.15; margin-bottom:10px }
.metric-label { font-size:17px; color:#575b69; line-height:1.4 }
.banner { padding:14px 18px; border-left:5px solid #a50064; background:#faeef5; font-size:18px; line-height:1.4; margin:17px 0 }
.warning { border-color:#d39229; background:#fff6e9 }
.footer { position:absolute; bottom:20px; left:62px; right:62px; display:flex; justify-content:space-between; color:#7b7581; font-size:13px }
.steps { display:grid; grid-template-columns:repeat(5,1fr); gap:14px; margin:27px 0 }
.step { position:relative; min-height:155px; border:1px solid #e7dfe7; border-radius:13px; padding:18px 15px }
.step:not(:last-child)::after { content:'→'; position:absolute; right:-16px; top:54px; z-index:1; color:#a50064; font-size:25px }
.step b { display:block; font-size:20px; margin:12px 0 8px }
.step span { font-size:16px; line-height:1.35; color:#676575 }
.step em { font-size:15px; color:#a50064; font-style:normal; font-weight:700 }
table { width:100%; border-collapse:collapse; margin:12px 0; font-size:18px }
th { padding:11px 14px; text-align:left; background:#f6eef3; color:#6b5a68; font-size:16px }
td { padding:13px 14px; border-bottom:1px solid #e7e2e7; vertical-align:top }
td.number { font-weight:700; color:#a50064; white-space:nowrap }
.tight td { font-size:15px; line-height:1.35; padding:9px 12px }
.tight th { padding:9px 12px }
.note-grid { display:grid; grid-template-columns:1fr 1fr; gap:18px 24px }
.note { border-top:2px solid #dfc5d6; padding-top:12px }
.note h3 { margin-bottom:7px }
.note p { font-size:18px; line-height:1.4 }
.mono, code { font-family:Consolas,monospace; font-size:14px; overflow-wrap:anywhere }
.code { white-space:pre-wrap; font:17px/1.55 Consolas,monospace; margin:0 }
.sources { font-size:14px; line-height:1.65; color:#5b5662; overflow-wrap:anywhere }
"""


def esc(value):
    return html.escape(str(value if value is not None else "chưa có dữ liệu"))


def ratio(metric):
    denominator = metric.get("denominator", 0)
    return f"{metric.get('count', 0)}/{denominator}" if denominator else "chưa đủ dữ liệu"


def decimal(value):
    return f"{value:.2f}" if isinstance(value, (int, float)) else "chưa có dữ liệu"


def integer(value):
    return f"{value:,}".replace(",", ".") if isinstance(value, int) else "chưa có dữ liệu"


def page(number, eyebrow, title, body):
    return f'''<section class="slide"><div class="eyebrow">{eyebrow}</div><h2>{title}</h2>{body}
    <div class="footer"><span>THIÊN LA · Minh chứng trên tình huống mô phỏng · 02/12/2026</span><span>{number:02d} / 07</span></div></section>'''


def validate_sources(summary, protocol, *, protocol_file_sha256=None):
    if summary.get("selection_source") != "frozen_manifest":
        raise ValueError("An explicit frozen corpus is required")
    actual_hash = summary.get("provenance", {}).get("manifest_file_sha256")
    expected_hash = protocol_file_sha256 or protocol.get("corpus_sha256")
    if not actual_hash or actual_hash != expected_hash:
        raise ValueError("Summary corpus hash differs from frozen protocol")
    identifiers = [case["case_id"] for case in summary["cases"]]
    if len(identifiers) != len(set(identifiers)) or set(identifiers) != set(protocol.get("selected_case_ids", [])):
        raise ValueError("Summary selection differs from frozen protocol")
    if summary["coverage"]["unknown_unrecorded_identities"] or summary["coverage"]["duplicate_selected_ids"]:
        raise ValueError("Ambiguous or duplicate selected results")
    if any(case.get("conflict") for case in summary["cases"]):
        raise ValueError("Results conflict with the frozen corpus")


def build_html(summary, protocol, *, source_dir="eval/evidence/shield-20261202", protocol_file_sha256=None):
    validate_sources(summary, protocol, protocol_file_sha256=protocol_file_sha256)
    coverage, systems, usage = summary["coverage"], summary["systems"], summary["usage"]
    selected, valid = coverage["selected"], coverage["valid_ai_responses"]
    latency = summary["latency"]["valid_ai"]
    model = summary["provenance"].get("model") or protocol.get("model")
    corpus_hash = protocol["corpus_sha256"]
    prompt_hash = protocol.get("source_sha256", {}).get("app/ai/shield/prompt.md")
    pages = []
    pages.append(page(1, "THIÊN LA / TRỢ LÝ CHO ĐỘI RỦI RO", "Từ lời kể của khách<br>đến đầu mối có thể kiểm tra.", f'''
      <p class="lead">AI đọc tin báo tự do. Luật và đồ thị nối dữ liệu.<br>Nhân viên đối chiếu bằng chứng, xác minh từng người.</p>
      <div style="margin-top:24px"><span class="tag">Người dùng: chuyên viên rủi ro</span><span class="tag">Phạm vi đo: Lá chắn tin báo</span><span class="tag">AI đề xuất, người xác minh</span></div>
      <div class="three" style="margin-top:25px">
        <div class="card soft"><div class="metric">{selected}</div><div class="metric-label">tình huống mô phỏng<br>đóng băng trước khi chạy</div></div>
        <div class="card"><div class="metric">{valid}/{selected}</div><div class="metric-label">phản hồi AI hợp lệ<br>trên toàn bộ tập đã chọn</div></div>
        <div class="card"><div class="metric" style="font-size:27px">{esc(model)}</div><div class="metric-label">model được chạy thực tế<br>theo protocol lưu kèm</div></div>
      </div><p class="small muted" style="margin-top:20px">Bộ dữ liệu do agent riêng soạn, nhãn được rà soát trước khi chạy. Kết quả không đại diện độ chính xác chống lừa đảo ngoài thực tế.</p>'''))
    pages.append(page(2, "BÀI TOÁN / VAI TRÒ CỦA AI", "Hiểu tin báo trước khi mở điều tra.", '''
      <div class="columns">
        <div class="card"><h3>Chuyên viên cần phân biệt</h3><p>Tin đang dụ người đọc làm gì?</p><p>Người gửi đang kể mình đã bị hại?</p><p>Có số tài khoản hoặc ví nào được nêu rõ?</p>
          <div class="banner">Lời kể nạn nhân cần được bảo vệ và đối chiếu trước khi đề xuất vai trò.</div></div>
        <div class="card dark"><h3>Đầu ra có cấu trúc</h3><pre class="code">verdict
  safe | suspicious | scam

reporter_is_victim
  true | false

indicators
  accounts[] · phones[]</pre></div>
      </div><p class="small muted" style="margin-top:18px">Minh họa hợp đồng dữ liệu. Cờ rủi ro và lời kể bị hại không xác minh danh tính hoặc ý định của một người. Chất lượng từng đầu ra được kiểm tra riêng ở trang kết quả.</p>'''))
    pages.append(page(3, "LUỒNG SẢN PHẨM / CÁCH TRÌNH DIỄN", "Một tin báo đi tới bàn xác minh.", '''
      <div class="steps">
        <div class="step"><em>01 · KHÁCH</em><b>Gửi tin báo</b><span>Nội dung chữ do khách chủ động cung cấp.</span></div>
        <div class="step soft"><em>02 · AI</em><b>Đọc ngữ cảnh</b><span>Phân loại, cờ nạn nhân và đầu mối số.</span></div>
        <div class="step"><em>03 · LUẬT + GRAPH</em><b>Nối bằng chứng</b><span>Quan hệ giao dịch, thiết bị và tin báo.</span></div>
        <div class="step"><em>04 · AGENT</em><b>Hỗ trợ điều tra</b><span>Đọc công cụ, dẫn mã nguồn, đề xuất vai trò.</span></div>
        <div class="step"><em>05 · NHÂN VIÊN</em><b>Xác minh</b><span>Ghi nhận xét theo phiên bản kết quả.</span></div>
      </div><div class="card soft"><h3>Kiểm tra giả thuyết: nếu bỏ tín hiệu chung IP?</h3>
        <p class="small">Chạy lại luật sàng lọc trên bản sao → tính nhóm liên kết còn lại → AI đọc bằng chứng đã loại IP để giải thích thay đổi.</p>
        <p class="small muted">Phép thử độ nhạy của luật, không huấn luyện model mới và không tự chứng minh một người vô hại.</p></div>
      <div class="banner warning">Số liệu tiếp theo chỉ đo bước “Lá chắn tin báo”. Chưa dùng phép đo này để kết luận chất lượng agent điều tra hoặc toàn bộ luồng.</div>'''))
    metrics = []
    for group, label in (("scam", "Tin lừa được cảnh báo"), ("victim", "Nhận ra lời kể nạn nhân")):
        metrics.append((label, ratio(systems["rules"]["groups"][group]["success_all_selected"]), ratio(systems["ai"]["groups"][group]["success_all_selected"])))
    metrics.insert(1, ("Tin hợp lệ bị cảnh báo · ít hơn là tốt hơn", ratio(systems["rules"]["groups"]["legit"]["false_alerts_among_valid"]), ratio(systems["ai"]["groups"]["legit"]["false_alerts_among_valid"])))
    metrics.append(("Tài khoản mục tiêu trong đầu ra chuẩn hóa (*)", ratio(systems["rules"]["target_account_extraction"]["found_all_selected"]), ratio(systems["ai"]["target_account_extraction"]["found_all_selected"])))
    rows = "".join(f'<tr><td>{esc(label)}</td><td class="number">{esc(rules)}</td><td class="number">{esc(ai)}</td></tr>' for label, rules, ai in metrics)
    failures = summary["failures"]
    output_errors = failures["processing"].get("AIOutputError", 0) + sum(failures["invalid_response"].values())
    other_processing = sum(failures["processing"].values()) - failures["processing"].get("AIOutputError", 0)
    resource_provider = sum(failures["resource"].values()) + sum(failures["provider"].values())
    failure_caption = f"{output_errors} lỗi đầu ra AI"
    if other_processing:
        failure_caption += f"; {other_processing} lỗi xử lý"
    failure_caption += f"; {resource_provider} lỗi tài nguyên/provider" if resource_provider else "; không có lỗi HTTP"
    pages.append(page(4, "KẾT QUẢ ĐO / AI VÀ BẢN LUẬT HIỆN CÓ", "Công bố đánh đổi, không gộp thành “độ chính xác”.", f'''
      <p class="small muted">{selected} ca đã chọn · {coverage['completed_selected']} ca hoàn tất · {valid} phản hồi AI hợp lệ · {selected-valid} ca thiếu phản hồi hợp lệ.</p>
      <table><thead><tr><th>Nhiệm vụ trên tập mô phỏng</th><th>Bản luật</th><th>AI · {esc(model)}</th></tr></thead><tbody>{rows}</tbody></table>
      <div class="three" style="margin-top:19px">
        <div class="card"><div class="metric" style="font-size:28px">{decimal(latency['p50_seconds'])} / {decimal(latency['p95_seconds'])} s</div><div class="metric-label">p50 / p95 thời gian mỗi ca<br>trên {latency['samples']} phản hồi AI hợp lệ</div></div>
        <div class="card"><div class="metric" style="font-size:28px">{integer(usage['tokens']['total_tokens'])}</div><div class="metric-label">token ghi nhận từ metadata<br>{esc(failure_caption)}</div></div>
        <div class="card soft"><div class="metric" style="font-size:27px">Chưa xác định</div><div class="metric-label">chi phí tiền tệ<br>chưa xác minh cấu hình giá</div></div>
      </div><p class="tiny muted" style="margin-top:15px">(*) Hợp đồng chuẩn hóa hiện chưa biểu diễn số thiếu ngân hàng / ví ngoài định dạng; đây là giới hạn đầu ra pipeline, chưa tách riêng khả năng đọc số của model. Hàng báo nhầm tính trên phản hồi hợp lệ; các hàng thành công dùng toàn bộ ca tương ứng đã chọn.</p>'''))
    account_misses = sum(case["ai"]["account_found"] is False for case in summary["cases"])
    candidate_count = systems["ai"]["unexpected_indicator_candidates"]["cases_with_candidates_among_valid"]["count"]
    flagged = [case for case in summary["cases"] if case.get("errors")]
    flagged.sort(key=lambda case: (case["ai"]["valid_response"],
                                  not any(error.startswith("ai:") for error in case["errors"]), case["case_id"]))
    translations = {"false_alert_on_legit": "cảnh báo tin hợp lệ", "victim_not_recognized": "chưa nhận ra lời kể nạn nhân", "scam_not_flagged": "chưa cảnh báo tin lừa", "target_account_missing": "thiếu tài khoản mục tiêu", "unexpected_indicator_candidates_require_review": "chỉ báo ngoài nhãn mục tiêu cần xem lại", "status_failed": "lỗi xử lý/đầu ra"}

    def issue_text(case):
        issues = []
        for error in case["errors"]:
            system, _, reason = error.partition(": ")
            issues.append(("AI" if system == "ai" else "Luật" if system == "rules" else system) + ": " + translations.get(reason, reason))
        return "; ".join(issues)

    error_rows = "".join(f'<tr><td class="mono">{esc(case["case_id"])}</td><td>{esc(case["label"])}</td><td>{esc(issue_text(case))}</td></tr>' for case in flagged[:4])
    if not error_rows:
        error_rows = '<tr><td colspan="3">Không ghi nhận lỗi theo các tiêu chí đã đo trên tập này.</td></tr>'
    pages.append(page(5, "ĐỌC KẾT QUẢ / LỖI VÀ HỢP ĐỒNG DỮ LIỆU", "Một giới hạn quan trọng nằm ở pipeline chuẩn hóa.", f'''
      <div class="three">
        <div class="card"><div class="metric">{selected-valid}</div><div class="metric-label">ca AI thiếu đầu ra hợp lệ<br>trên toàn bộ tập đã chọn</div></div>
        <div class="card"><div class="metric">{account_misses}</div><div class="metric-label">ca đầu ra AI hợp lệ thiếu<br>tài khoản mục tiêu đã ghi nhãn</div></div>
        <div class="card soft"><div class="metric">{candidate_count}</div><div class="metric-label">ca trả chỉ báo khi nhãn<br>không có tài khoản đích</div></div>
      </div><table class="tight"><thead><tr><th>Ca</th><th>Nhãn</th><th>Lỗi hoặc ứng viên cần đối chiếu</th></tr></thead><tbody>{error_rows}</tbody></table>
      <p class="tiny muted">Ưu tiên ca AI thiếu phản hồi hợp lệ, sau đó theo mã ca; hiển thị tối đa 4 ca. Báo cáo lưu đầy đủ mọi ca lỗi và trường hợp cần đối chiếu.</p>
      <div class="banner warning">Hợp đồng chuẩn hóa chưa giữ được tài khoản thiếu ngân hàng / ví ngoài định dạng. Giữ nguyên kết quả pipeline; chưa suy ra riêng năng lực trích số của model. Hướng sửa chưa triển khai: giữ chỉ báo thô và yêu cầu xác minh ngân hàng.</div>
      <p class="tiny muted">Chỉ báo ngoài nhãn mục tiêu là ứng viên cần kiểm tra, chưa tự động được coi là trích sai.</p>'''))
    pages.append(page(6, "GIỚI HẠN / PHẠM VI CỦA MINH CHỨNG", "Kết quả nhỏ, giới hạn phải rõ.", f'''
      <div class="note-grid">
        <div class="note"><h3>{selected} ca do AI soạn</h3><p>Agent riêng soạn tình huống; agent rà nhãn trước chạy. Chưa có dữ liệu thật hoặc nhóm gán nhãn người độc lập.</p></div>
        <div class="note"><h3>Đóng băng trước khi chạy</h3><p>Corpus, mã và prompt được ghi hash. Không chỉnh theo kết quả tập này; chưa chứng minh khả năng khái quát.</p></div>
        <div class="note"><h3>Chỉ đo Lá chắn tin báo</h3><p>Chưa đo lại chất lượng agent điều tra. Cờ nạn nhân của tin nhắn không xác minh vai trò pháp lý của người vay.</p></div>
        <div class="note"><h3>Chưa có nghiên cứu vận hành</h3><p>Chưa đo thời gian chuyên viên tiết kiệm, tiền thực tế được bảo vệ hoặc tác động trên khách thật.</p></div>
        <div class="note"><h3>Luật và đồ thị vẫn giữ vai trò</h3><p>Bỏ IP là phép thử độ nhạy của luật. Chưa tính lại ngưỡng tín hiệu riêng cho mọi nhóm con sau tách.</p></div>
        <div class="note"><h3>Hợp đồng dữ liệu cần cải thiện</h3><p>Tách riêng dữ liệu số thô và chỉ báo đã xác minh. Giữ được số chưa rõ ngân hàng, rồi kiểm chứng bản sửa trên bộ ca mới.</p></div>
      </div>'''))
    pages.append(page(7, "GIẢ THUYẾT TÁC ĐỘNG / NGUỒN VÀ TÁI LẬP", "Bước tiếp theo: đo giá trị cho chuyên viên.", f'''
      <div class="columns">
        <div class="card soft"><h3>Giả thuyết, chưa phải kết quả</h3><p class="small">Tin báo có cấu trúc có thể giúp chuyên viên mở hồ sơ và đối chiếu nạn nhân thuận tiện hơn.</p><p class="small">Đo tiếp trên bộ ca mới: thời gian tìm nguồn, lỗi đọc lời kể và quyết định cần thêm thông tin.</p></div>
        <div class="card"><h3>Điều đã đo</h3><p class="small">Phân loại văn bản, cờ người tự báo bị hại, đầu ra số sau chuẩn hóa; so với bản luật hiện có trên cùng corpus.</p><p class="small">Công bố ca lỗi, coverage, token, thời gian. Không suy ra ROI hoặc khả năng vượt hệ thống doanh nghiệp.</p></div>
      </div><h3 style="margin-top:21px">Nguồn số liệu và dấu vết tái lập</h3>
      <div class="sources">
        <div>Corpus: <span class="mono">eval/corpora/shield_frozen_20261202.json</span></div>
        <div>Kết quả: <span class="mono">{esc(source_dir)}/</span> · <span class="mono">protocol.json · results.json · shield-summary.json · shield-report.md</span></div>
        <div>Corpus SHA-256: <span class="mono">{esc(corpus_hash)}</span></div>
        <div>Prompt SHA-256: <span class="mono">{esc(prompt_hash)}</span></div>
        <div>Mã nguồn trong protocol: <span class="mono">{esc(protocol.get('source_commit'))}</span></div>
      </div><div class="banner small">Tạo lại báo cáo: <span class="mono">python -m eval.summarize_shield --input …/results.json --manifest eval/evidence/shield-20261202/protocol.json --output-dir …</span></div>'''))
    return '<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Thiên La — Minh chứng AI</title><style>' + CSS + '</style></head><body>' + "".join(pages) + '</body></html>'


def render_pdf(document, output, *, channel="msedge"):
    from playwright.sync_api import sync_playwright

    output.parent.mkdir(parents=True, exist_ok=True)
    html_path = output.with_suffix(".html")
    html_path.write_text(document, encoding="utf-8")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel, headless=True)
        try:
            browser_page = browser.new_page(viewport={"width": 1280, "height": 720})
            browser_page.route("https://**/*", lambda route: route.abort())
            browser_page.route("http://**/*", lambda route: route.abort())
            browser_page.goto(html_path.resolve().as_uri(), wait_until="load")
            browser_page.evaluate("document.fonts.ready")
            overflow = browser_page.locator(".slide").evaluate_all("slides => slides.map((slide,index) => ({page:index+1,overflow:slide.scrollHeight>slide.clientHeight || slide.scrollWidth>slide.clientWidth})).filter(item=>item.overflow)")
            if overflow:
                raise ValueError("Slide content overflow: " + json.dumps(overflow))
            browser_page.pdf(path=str(output), width="1280px", height="720px", print_background=True, prefer_css_page_size=True)
            count = browser_page.locator(".slide").count()
            for number in (4, 5, 7):
                browser_page.locator(".slide").nth(number - 1).screenshot(path=str(output.with_name(output.stem + f"-page{number}.png")))
        finally:
            browser.close()
    return {"pdf": str(output), "html": str(html_path), "pages": count, "bytes": output.stat().st_size}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--protocol", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--channel", default="msedge")
    args = parser.parse_args(argv)
    summary = json.loads(args.summary.read_text(encoding="utf-8-sig"))
    protocol_bytes = args.protocol.read_bytes()
    protocol = json.loads(protocol_bytes.decode("utf-8-sig"))
    document = build_html(summary, protocol, source_dir=args.summary.parent.as_posix(),
                          protocol_file_sha256=hashlib.sha256(protocol_bytes).hexdigest())
    result = render_pdf(document, args.output, channel=args.channel)
    print(json.dumps(result, ensure_ascii=False))
    return result


if __name__ == "__main__":
    main()
