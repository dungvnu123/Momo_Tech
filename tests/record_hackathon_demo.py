"""Record a captioned live UI demo without exposing login credentials.

Example (credentials stay in the supplied private guide):
  python tests/record_hackathon_demo.py --credentials-html PATH --ffmpeg PATH --record
The default --inspect mode only logs in and reads public app metadata/cases.
Recording permits at most one Shield analysis and one what-if run; all other
page-initiated mutations are blocked. No reviews, transfers or reports are sent.
"""
import argparse
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from urllib.parse import urlencode, urlsplit

from playwright.sync_api import sync_playwright
import playwright as playwright_package


ROOT = Path(__file__).resolve().parents[1]


class GuideAccounts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.accounts = []
        self.account = None
        self.capture = None
        self.buffer = []

    def handle_starttag(self, tag, attrs):
        if tag == "section" and "account" in dict(attrs).get("class", "").split():
            self.account = {"title": "", "codes": []}
        if self.account is not None and tag in {"h3", "code"}:
            self.capture, self.buffer = tag, []

    def handle_data(self, data):
        if self.capture:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        if self.account is not None and tag == self.capture:
            value = "".join(self.buffer).strip()
            if tag == "h3":
                self.account["title"] = value
            else:
                self.account["codes"].append(value)
            self.capture = None
        if tag == "section" and self.account is not None:
            self.accounts.append(self.account)
            self.account = None


def credentials(path):
    parser = GuideAccounts()
    parser.feed(path.read_text(encoding="utf-8"))
    account = next((row for row in parser.accounts if "rủi ro" in row["title"].lower()), None)
    if not account or len(account["codes"]) < 2:
        raise RuntimeError("The private guide does not contain a staff account block")
    return {"username": account["codes"][0], "password": account["codes"][1]}


def get_json(context, url):
    response = context.request.get(url, timeout=25000)
    if not response.ok:
        raise RuntimeError(f"Read-only request failed ({response.status}) at {urlsplit(url).path}")
    return response.json()


def caption(page, text):
    page.evaluate("""text => {
      let box = document.getElementById('recording-caption');
      if (!box) {
        box = document.createElement('aside'); box.id = 'recording-caption';
        Object.assign(box.style, {position:'fixed',bottom:'18px',left:'50%',transform:'translateX(-50%)',
          width:'min(1160px,94vw)',padding:'16px 23px',borderRadius:'13px',background:'rgba(24,16,29,.94)',
          color:'white',font:'500 22px/1.45 "Segoe UI",Arial,sans-serif',zIndex:'2147483647',
          pointerEvents:'none',boxShadow:'0 8px 35px #0004',border:'1px solid #ffffff35'});
        document.body.appendChild(box);
      }
      box.textContent = text;
    }""", text)


def pause(page, seconds, deadline):
    remaining = max(0, min(seconds, deadline - time.monotonic()))
    if remaining:
        page.wait_for_timeout(remaining * 1000)


def focus(page, selector, *, timeout=12000):
    item = page.locator(selector).first
    item.wait_for(state="visible", timeout=timeout)
    item.scroll_into_view_if_needed(timeout=timeout)
    return item


def select_cluster(page, cid):
    page.locator("#tab-net").click()
    query = page.locator("#f-q")
    query.wait_for(state="visible")
    query.fill(cid)
    page.wait_for_timeout(800)
    item = page.locator("#alert-list .item").filter(has_text=cid).first
    item.wait_for(state="visible", timeout=15000)
    item.click()
    page.locator("#case-tab-relations").click()
    focus(page, "#graph")
    page.wait_for_timeout(800)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credentials-html", required=True, type=Path)
    parser.add_argument("--site", default="https://thienlamomo.click")
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "output/submission/Thien_La_Demo_20261202.mp4")
    args = parser.parse_args()
    site = args.site.rstrip("/")
    if urlsplit(site).scheme != "https" or urlsplit(site).hostname != "thienlamomo.click":
        raise RuntimeError("This recording is restricted to the authorized thienlamomo.click website")
    if args.record and (not args.ffmpeg or not args.ffmpeg.is_file()):
        raise RuntimeError("Supply the existing ffmpeg executable to make the MP4")
    if args.record:
        registry = Path(playwright_package.__file__).parent / "driver/package/browsers.json"
        revision = next(row["revision"] for row in json.loads(registry.read_text(encoding="utf-8"))["browsers"] if row["name"] == "ffmpeg")
        cache = ROOT / ".tools/playwright-recording"
        helper = cache / f"ffmpeg-{revision}" / "ffmpeg-win64.exe"
        helper.parent.mkdir(parents=True, exist_ok=True)
        if not helper.is_file():
            shutil.copy2(args.ffmpeg, helper)
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(cache)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        raw_dir = ROOT / "output/submission/demo-raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        options = {"viewport": {"width": 1440, "height": 900}, "reduced_motion": "reduce"}
        if args.record:
            options.update(record_video_dir=str(raw_dir), record_video_size={"width": 1440, "height": 900})
        context = browser.new_context(**options)
        try:
            login = context.request.post(site + "/api/staff/login", data=credentials(args.credentials_html), timeout=25000)
            if not login.ok:
                raise RuntimeError(f"Staff login failed ({login.status}); credentials were not printed")
            role = login.json().get("user", {}).get("role")
            ready = get_json(context, site + "/ready")
            overview = get_json(context, site + "/api/overview")
            candidates = {}
            for cid in ("C00008", "C00013"):
                rows = get_json(context, site + "/api/alerts?" + urlencode({"q": cid, "latest": "true", "limit": 100}))["items"]
                if not rows:
                    continue
                detail = get_json(context, site + "/api/alerts/" + rows[0]["alert_id"])
                candidates[cid] = {"alert_id": rows[0]["alert_id"], "size": rows[0].get("size"),
                                   "case_mode": (detail.get("case") or {}).get("mode"),
                                   "source_count": len((detail.get("case") or {}).get("tool_steps", []))}
            safe_metadata = {"ready": ready.get("ready"), "role": role,
                             "ai_configured": overview.get("ai", {}).get("configured"), "cases": candidates}
            print(json.dumps({"preflight": safe_metadata}, ensure_ascii=False), flush=True)
            if not args.record:
                return
            if not ready.get("ready") or not all(cid in candidates for cid in ("C00008", "C00013")):
                raise RuntimeError("Required read-only demo cases are unavailable")

            calls = {"shield": 0, "what_if": 0, "blocked_mutations": 0}
            def guard(route):
                request = route.request
                path = urlsplit(request.url).path
                if request.method in {"GET", "HEAD", "OPTIONS"}:
                    return route.continue_()
                kind = "shield" if path == "/api/shield/analyze" else "what_if" if re.fullmatch(r"/api/alerts/[^/]+/what-if-runs", path) else None
                if kind and calls[kind] < 1:
                    calls[kind] += 1
                    return route.continue_()
                calls["blocked_mutations"] += 1
                return route.fulfill(status=403, json={"detail": "This demo only permits its two analysis actions"})
            context.route("**/api/**", guard)
            context.add_init_script("localStorage.setItem('tab','shield')")
            page = context.new_page()
            page.set_default_timeout(12000)
            started = time.monotonic()
            deadline = started + 169
            errors, observed, shots = [], {}, []
            page.on("pageerror", lambda error: errors.append(type(error).__name__))
            def mark(text):
                caption(page, text)
                shots.append({"at_seconds": round(time.monotonic() - started, 2), "caption": text})
            def observe(response):
                path = urlsplit(response.url).path
                if path == "/api/shield/analyze" and response.request.method == "POST":
                    try:
                        result = response.json()
                        observed["shield"] = {"http_status": response.status, "mode": result.get("mode"), "verdict": result.get("verdict")}
                    except Exception:
                        observed["shield"] = {"http_status": response.status}
                elif re.fullmatch(r"/api/alerts/[^/]+/what-if-runs", path) and response.request.method == "POST":
                    try:
                        result = response.json()
                        observed["what_if_run"] = {key: result.get(key) for key in ("run_id", "status", "base_version_id")}
                    except Exception:
                        observed["what_if_run"] = {"http_status": response.status}
            page.on("response", observe)
            try:
                page.goto(site + "/gioi-thieu.html", wait_until="domcontentloaded", timeout=25000)
                mark("THIÊN LA · Demo thao tác thật trên website. Toàn bộ hồ sơ và dòng tiền là dữ liệu mô phỏng.")
                pause(page, 8, deadline)
                page.goto(site + "/", wait_until="domcontentloaded", timeout=25000)
                page.locator("#tab-shield").click()
                focus(page, "#shield-text")
                mark("1 · Lá chắn: thử một tin nhắn mẫu có sẵn. Đây là ca demo, không phải dữ liệu kiểm thử độc lập.")
                pause(page, 5, deadline)
                page.locator("#shield-samples .chip").first.click()
                mark("Phân tích được gọi trực tiếp. Nếu AI không phản hồi, giao diện sẽ ghi rõ đang dùng bộ luật dự phòng.")
                try:
                    page.locator("#shield-out .verdict").wait_for(state="visible", timeout=22000)
                    focus(page, "#shield-out")
                except Exception:
                    mark("Lần phân tích hiện chưa có kết quả hoàn chỉnh; video tiếp tục phần điều tra dữ liệu mô phỏng.")
                pause(page, 8, deadline)

                select_cluster(page, "C00013")
                mark("2 · C00013: đang xem cảnh báo và bản mẫu luật đã lưu; chưa chạy điều tra AI mới.")
                pause(page, 7, deadline)
                try:
                    page.evaluate("() => { const n=cy.nodes(\"[kind='app']\").first(); if(n.length)n.emit('tap'); }")
                    focus(page, "#dossier")
                    mark("Bấm hồ sơ để xem dòng thời gian và các giao dịch nguồn. Nhận định phải đối chiếu với bằng chứng.")
                    pause(page, 8, deadline)
                    page.locator("#dossier-x").click()
                except Exception:
                    mark("Đồ thị cho thấy các điểm dùng chung; một liên kết đơn lẻ chưa đủ kết luận vai trò từng người.")
                    pause(page, 5, deadline)

                select_cluster(page, "C00008")
                focus(page, "#whatif")
                mark("3 · C00008: kiểm tra giả thuyết dùng chung mạng. Chọn “Chung IP” để thử loại bỏ dấu hiệu này.")
                pause(page, 5, deadline)
                page.locator("#whatif-chips [data-family=ip]").click()
                focus(page, "#whatif-result .wf-compare")
                mark("So sánh trước và sau: bản thử giữ nguyên dữ liệu, kết luận và xác minh gốc. “Mong manh” không có nghĩa là vô hại.")
                pause(page, 10, deadline)
                ai_available = safe_metadata["ai_configured"] and role in {"investigator", "reviewer", "admin"}
                if ai_available and time.monotonic() < deadline - 35:
                    focus(page, "[data-whatif-ai]")
                    mark("4 · Bắt đầu đúng một phiên AI đánh giá lại khi bỏ IP. Thời gian chờ được ghi nguyên, không tua nhanh.")
                    page.locator("[data-whatif-ai]").click()
                    focus(page, "#whatif-ai-result")
                    limit = min(deadline - 15, time.monotonic() + 75)
                    while time.monotonic() < limit and not page.locator("#whatif-ai-result .wf-ai-heading").count():
                        pause(page, 1, deadline)
                    result_box = page.locator("#whatif-ai-result")
                    if result_box.locator(".wf-ai-heading").count():
                        mode = result_box.locator(".wf-ai-heading .tag").inner_text()
                        observed["what_if"] = {"displayed_mode": mode, "completed_in_video": True}
                        mark("Kết quả thực tế: " + mode + ". Xem bằng chứng còn lại và vai trò trước/sau; chưa đủ dữ liệu thì chưa xác định vai trò.")
                        focus(page, "#whatif-ai-result")
                        pause(page, 6, deadline)
                        details = result_box.locator(".case-evidence summary")
                        if details.count():
                            details.first.click()
                            focus(page, "#whatif-ai-result .case-evidence[open]")
                        elif result_box.locator(".wf-app-comparisons").count():
                            focus(page, "#whatif-ai-result .wf-app-comparisons")
                        pause(page, 6, deadline)
                    else:
                        observed["what_if"] = {"completed_in_video": False, "visible_status": result_box.inner_text()[:250]}
                        mark("Giới hạn thực tế: phiên đánh giá lại chưa hoàn tất trong thời lượng video. Không hiển thị kết quả AI giả.")
                        pause(page, 7, deadline)
                else:
                    observed["what_if"] = {"started": False, "reason": "not_configured_or_time_limit"}
                    mark("Video chỉ hiển thị bản thử theo luật: chưa có kết quả đánh giá lại từ AI trong lượt trình diễn này.")
                    pause(page, 8, deadline)
                mark("Thiên La hỗ trợ điều tra có dẫn nguồn và thử giả thuyết. Nhân viên đối chiếu trước khi xử lý khách hàng.")
                pause(page, 8, deadline)
            except Exception as error:
                observed["recording_limit"] = type(error).__name__
                try:
                    mark("Lượt demo gặp giới hạn thao tác/kết nối thực tế. Các kết quả đã hiện trên màn hình được giữ nguyên.")
                    pause(page, 8, deadline)
                except Exception:
                    pass
            finally:
                duration = time.monotonic() - started
                video = page.video
                page.close()
                raw_path = video.path()
            args.output.parent.mkdir(parents=True, exist_ok=True)
            command = [str(args.ffmpeg), "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw_path),
                       "-vf", "tpad=stop_mode=clone:stop_duration=12", "-t", "179", "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(args.output)]
            subprocess.run(command, check=True, capture_output=True)
            probe = subprocess.run([str(args.ffmpeg), "-hide_banner", "-i", str(args.output)], capture_output=True, text=True)
            match = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", probe.stderr)
            export_seconds = round(int(match[1]) * 3600 + int(match[2]) * 60 + float(match[3]), 2) if match else None
            metadata = {"site": site, "recording_wall_seconds": round(duration, 2), "max_export_seconds": 179,
                        "export_seconds": export_seconds, "requested_outro_hold_seconds": 12,
                        "editing": "Continuous recording, no speed changes or internal cuts; final frame held for reading.",
                        "mutations": calls, "observed": observed, "browser_errors": errors, "shots": shots,
                        "recording": str(args.output.relative_to(ROOT)), "raw_recording": str(raw_path.relative_to(ROOT))}
            args.output.with_suffix(".json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps({"recorded": str(args.output.relative_to(ROOT)), "seconds": round(duration, 2), "mutations": calls, "observed": observed}, ensure_ascii=False), flush=True)
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
