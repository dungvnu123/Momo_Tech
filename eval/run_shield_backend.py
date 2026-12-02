"""Sinh tin mô phỏng có nhãn rồi gửi từng tin qua API Lá chắn của Thiên La."""
import argparse
import csv
import json
import random
import secrets
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


SERVICES = (
    "lớp bơi", "phòng tập", "khóa học vẽ", "lớp luyện thi", "lớp làm bánh",
    "dịch vụ giữ xe", "dịch vụ trông thú cưng", "khóa học đàn", "dịch vụ sửa xe",
    "dịch vụ giặt ủi", "lớp cầu lông", "dịch vụ in ảnh",
)
# Each scenario keeps its label when the service or wording changes.
SCENARIOS = {
    "scam": (
        "Có người lấy ảnh đại diện của {service} đòi tôi chuyển cọc. Bên cung cấp vừa xác nhận đó là người giả danh. Tôi chưa trả.",
        "Tin nhắn bảo muốn lấy lại phí {service} thì phải đọc mã đăng nhập ví cho người gọi. Tôi chưa đưa mã.",
        "Người tự nhận phụ trách {service} gửi lệnh trừ tiền rồi giục tôi bấm duyệt để nhận tiền hoàn. Tôi chưa bấm.",
        "Tôi hỏi về {service} thì nhận được đường dẫn yêu cầu nhập mật khẩu ngân hàng. Nhân viên tại quầy xác nhận trang ấy là giả.",
        "Tài khoản nhắn riêng báo tôi trúng suất {service} và phải mua thẻ cào, chụp mã gửi họ mới được nhận. Tôi chưa mua.",
    ),
    "legit": (
        "Tôi tự đến quầy thanh toán cho {service}. Khoản tiền trên hóa đơn khớp với sao kê và tôi đã nhận biên lai.",
        "Bên {service} vừa hoàn khoản thu thừa về đúng thẻ tôi đã dùng. Tôi tự mở ứng dụng kiểm tra và thấy tiền đã về đủ.",
        "Tôi đang soạn thông báo cho {service} với nội dung “đừng đọc mã xác thực cho người lạ”. Tôi chỉ muốn hỏi câu này có dễ hiểu không.",
        "Tin từ {service} nhắc lịch hẹn tôi đã đặt. Tôi đã đối chiếu lịch ở quầy, không có khoản nào phải trả thêm.",
        "Tôi tự tắt gia hạn {service} trong ứng dụng. Thư xác nhận đến ngay sau đó, đúng yêu cầu của tôi.",
    ),
    "victim": (
        "Tôi đã đặt cọc cho {service}. Hôm nay tới nơi mới biết người nhận giả danh nhân viên, tài khoản đó cũng đã chặn tôi.",
        "Tôi đọc mã đăng nhập cho người tự xưng là bên {service}. Họ đổi số khôi phục, bây giờ tôi mất quyền vào ví.",
        "Tôi chưa chuyển tiền nhưng ảnh giấy tờ của tôi đã bị dùng để lập trang {service} giả. Người mua đang tới đòi tôi hoàn tiền.",
        "Em tưởng được hoàn phí {service} nên đã duyệt yêu cầu. Sao kê cho thấy tiền bị rút khỏi ví và bên dịch vụ xác nhận họ không gửi yêu cầu nào.",
        "Tôi đã giao phiếu dùng {service} sau khi thấy ảnh biên lai của người mua. Ngân hàng vừa xác nhận ảnh đó giả, người mua đã dùng hết phiếu.",
    ),
}
OPENINGS = ("", "Chào anh chị. ", "Mình muốn hỏi giúp việc này. ", "Nhờ bên ví xem giúp. ")
WARNINGS = {"scam", "suspicious"}
VERDICTS = WARNINGS | {"safe", "inconclusive"}


def generate(count, seed):
    rng = random.Random(seed)
    groups = {}
    for label, patterns in SCENARIOS.items():
        pool = [prefix + pattern.format(service=service)
                for service in SERVICES for pattern in patterns for prefix in OPENINGS]
        rng.shuffle(pool)
        groups[label] = pool
    labels = list(groups)
    rows = []
    while len(rows) < count:
        rng.shuffle(labels)
        for label in labels[:count - len(rows)]:
            rows.append({"case_id": f"GEN-{len(rows) + 1:04}", "label": label,
                         "text": groups[label].pop()})
    return rows


def post_case(endpoint, text, timeout):
    data = json.dumps({"text": text}, ensure_ascii=False).encode("utf-8")
    req = Request(endpoint, data=data, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=timeout) as response:
        payload = json.load(response)
    if not isinstance(payload, dict) or not isinstance(payload.get("mode"), str):
        raise ValueError("Thiếu mode trong phản hồi API")
    if payload.get("verdict") not in VERDICTS or type(payload.get("reporter_is_victim")) is not bool:
        raise ValueError("Kết quả Lá chắn sai định dạng")
    return payload


def matches(label, verdict, victim):
    if label == "victim":
        return victim and verdict in WARNINGS
    if label == "scam":
        return verdict in WARNINGS and not victim
    return verdict == "safe" and not victim


def rule_engine():
    # Works from eval/ in a checkout or from Downloads with the checkout as cwd.
    for root in (Path(__file__).resolve().parents[1], Path.cwd()):
        if (root / "app/backend/integration/reports.py").is_file():
            sys.path.insert(0, str(root))
            break
    from app.backend.integration.reports import fallback_report
    return fallback_report

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100, help="Số tin muốn sinh (mặc định 100)")
    parser.add_argument("--seed", type=int, help="Dùng lại cùng seed để tái tạo bộ tin")
    parser.add_argument("--base-url", default="http://127.0.0.1:4420", help="Địa chỉ backend")
    parser.add_argument("--output", type=Path, default=Path("output/shield-backend"))
    parser.add_argument("--generate-only", action="store_true", help="Chỉ xuất bộ ca và nhãn kỳ vọng")
    parser.add_argument("--mode", choices=("both", "rules", "api"), default="both",
                        help="both: so rule với AI trên cùng tin (mặc định); rules: chỉ luật; api: chỉ gọi BE.")
    parser.add_argument("--timeout", type=int, default=90, help="Giây chờ cho mỗi yêu cầu")
    args = parser.parse_args()
    capacity = len(SERVICES) * len(OPENINGS) * min(map(len, SCENARIOS.values())) * len(SCENARIOS)
    if not 1 <= args.count <= capacity or args.timeout < 1:
        parser.error(f"--count phải từ 1 đến {capacity}, --timeout phải dương")
    seed = args.seed if args.seed is not None else secrets.randbits(32)
    cases = generate(args.count, seed)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = args.output / f"{stamp}-{seed}"
    folder.mkdir(parents=True)
    with (folder / "cases.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["case_id", "label", "text"])
        writer.writeheader()
        writer.writerows(cases)
    print(f"Đã chốt {len(cases)} ca, seed={seed}. {folder.resolve()}", flush=True)
    if args.generate_only:
        return 0

    endpoint = args.base_url.rstrip("/") + "/api/shield/analyze"
    fields = ["case_id", "label", "text", "rule_verdict", "rule_reporter_is_victim", "rule_match",
              "mode", "verdict", "reporter_is_victim",
              "backend_match", "ai_verdict", "ai_reporter_is_victim", "ai_match", "seconds", "error"]
    analyze_rule = rule_engine() if args.mode in ("rules", "both") else None
    counts = Counter()
    started = 0.0
    api_stopped = False
    with (folder / "results.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for case in cases:
            row = dict(case)
            if analyze_rule:
                rule = analyze_rule(case["text"], mode="rules_fallback")
                row["rule_verdict"] = rule["verdict"]
                row["rule_reporter_is_victim"] = rule["reporter_is_victim"]
                row["rule_match"] = matches(case["label"], rule["verdict"], rule["reporter_is_victim"])
                counts["rule_match"] += row["rule_match"]
                counts["rule_inconclusive"] += rule["verdict"] == "inconclusive"
            if args.mode == "rules" or api_stopped:
                if api_stopped:
                    row["error"] = "Chưa gửi do lượt gọi backend trước đó bị lỗi"
                writer.writerow(row)
                continue
            # The public route allows 30 requests per minute per client.
            time.sleep(max(0, 2.1 - (time.monotonic() - started)))
            started = time.monotonic()
            try:
                result = post_case(endpoint, case["text"], args.timeout)
                for key in ("mode", "verdict", "reporter_is_victim"):
                    row[key] = result[key]
                row["backend_match"] = matches(case["label"], result["verdict"], result["reporter_is_victim"])
                if result["mode"] == "deepseek":
                    # The endpoint can upgrade the outer verdict using history/graph.
                    raw = result.get("analysis") or {}
                    if raw.get("verdict") not in VERDICTS or type(raw.get("reporter_is_victim")) is not bool:
                        raise ValueError("Thiếu kết quả DeepSeek trước khi đối chiếu lịch sử")
                    row["ai_verdict"] = raw["verdict"]
                    row["ai_reporter_is_victim"] = raw["reporter_is_victim"]
                    row["ai_match"] = matches(case["label"], raw["verdict"], raw["reporter_is_victim"])
                    counts["deepseek"] += 1
                    counts["ai_match"] += row["ai_match"]
                else:
                    counts["other_mode"] += 1
                counts["backend_match"] += row["backend_match"]
            except (OSError, ValueError) as exc:
                row["error"] = str(exc)
                counts["errors"] += 1
                api_stopped = isinstance(exc, URLError) and (
                    not isinstance(exc, HTTPError) or exc.code in (401, 403, 404, 429))
            row["seconds"] = round(time.monotonic() - started, 3)
            writer.writerow(row)
            file.flush()
            counts["attempted"] += 1
            print(case["case_id"], row.get("error") or row["mode"], flush=True)
    if analyze_rule:
        print(f"Rule khớp cả kết luận và vai trò {counts['rule_match']}/{len(cases)}; "
              f"chưa thể kết luận {counts['rule_inconclusive']}/{len(cases)}.")
    if args.mode == "rules":
        return 0
    print(f"Đã gửi {counts['attempted']}/{len(cases)}. DeepSeek trả {counts['deepseek']}, "
          f"khớp nhãn {counts['ai_match']}/{counts['deepseek']}. "
          f"Chế độ khác {counts['other_mode']}. Lỗi {counts['errors']}. "
          f"Kết quả cuối của backend khớp {counts['backend_match']}/{len(cases)} ca đã chọn.")
    return int(counts["errors"] > 0 or counts["deepseek"] == 0)


if __name__ == "__main__":
    sys.exit(main())
