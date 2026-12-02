# path: eval/shield_variants.py
"""Chạy: uv run python -X utf8 eval/shield_variants.py
Sinh biến thể kiểu gõ chat (viết tắt + gõ sai) từ mọi tin có nhãn, rồi chấm luật dự phòng. Luật không được sửa theo bộ này."""
import csv, json, random, re, sys, unicodedata
from collections import Counter
sys.path.insert(0, ".")
from app.backend.mock_ai.shield import analyze_report
from eval.eval_shield_novel import CASES

ABBR = [("chuyển khoản", "ck"), ("tài khoản", "tk"), ("số tài khoản", "stk"), ("không", "ko"), ("được", "dc"), ("tôi", "t"),
        ("mình", "mk"), ("rồi", "r"), ("gì", "j"), ("vậy", "v"), ("người", "ng"), ("với", "vs"), ("biết", "bít"),
        ("nhé", "nha"), ("điện thoại", "đt"), ("ngân hàng", "nh"), ("bạn", "b"), ("anh", "a"), ("chị", "c"), ("em", "e"),
        ("triệu", "tr"), ("nghìn", "k"), ("trước", "trc"), ("thì", "thi"), ("cho", "cho"), ("như", "nhu")]


def strip_marks(s):
    s = s.replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def chat(text, rng):
    t = text
    for full, short in ABBR:
        if rng.random() < 0.7:
            t = re.sub(r"(?i)\b" + re.escape(full) + r"\b", short, t)
    if rng.random() < 0.5:
        t = strip_marks(t)
    return t.lower() if rng.random() < 0.5 else t


def typo(text, rng):
    words = text.split()
    for i, w in enumerate(words):
        if len(w) > 3 and not any(ch.isdigit() for ch in w) and rng.random() < 0.12:
            j = rng.randrange(len(w))
            words[i] = w[:j] + w[j + 1:]
    t = " ".join(words)
    return re.sub(r"[.,;:!?]", "", t) if rng.random() < 0.5 else t


def sources():
    for name in ["shield_frozen_20261202", "shield_heldout_20261203", "shield_heldout2_20261203",
                 "shield_blind3_20261203", "shield_holdout_20261203", "shield_tl100_20261203"]:
        for c in json.load(open(f"eval/corpora/{name}.json", encoding="utf-8")):
            yield c["case_id"], c["label"], c["text"]
    for i, (l, _, t) in enumerate(CASES, 1):
        yield f"N{i}", l, t


def score(rows):
    n = Counter()
    for _, label, text in rows:
        r = analyze_report(text)
        warned = r["verdict"] in ("scam", "suspicious")
        n[label + "_tot"] += 1
        if label == "legit":
            n["fp"] += warned
        else:
            n[label + "_warn"] += warned
            if label == "victim":
                n["vflag"] += r["reporter_is_victim"]
    return n


rng = random.Random(20261203)
base = list(sources())
out = {"chat": [(i, l, chat(t, rng)) for i, l, t in base], "typo": [(i, l, typo(t, rng)) for i, l, t in base]}
out["chat+typo"] = [(i, l, typo(chat(t, rng), rng)) for i, l, t in base]
for name, rows in [("gốc", base)] + list(out.items()):
    n = score(rows)
    print(f"{name:10} ({len(rows)} tin): lừa {n['scam_warn']}/{n['scam_tot']} = {n['scam_warn']/n['scam_tot']:.0%} · "
          f"nạn nhân cảnh báo {n['victim_warn']}/{n['victim_tot']} · nhận ra {n['vflag']}/{n['victim_tot']} = {n['vflag']/n['victim_tot']:.0%} · "
          f"báo nhầm {n['fp']}/{n['legit_tot']} = {n['fp']/n['legit_tot']:.0%}")
