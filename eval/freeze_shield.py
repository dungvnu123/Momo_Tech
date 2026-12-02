"""Freeze synthetic text cases and relevant source fingerprints before a paid run."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(cases_path, output, *, model, max_requests=45, max_tokens=200000, concurrency=2):
    cases_path = cases_path.resolve()
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    if len(cases) != 30 or Counter(row["label"] for row in cases) != {"scam": 10, "legit": 10, "victim": 10}:
        raise ValueError("Expected exactly 30 cases, 10 per label")
    if len({row["case_id"] for row in cases}) != 30 or len({row["text"] for row in cases}) != 30:
        raise ValueError("Duplicate IDs or texts")
    for row in cases:
        if row.get("account") and row["account"] not in row["text"]:
            raise ValueError("Target account must be present in its text")
    sources = set()
    for directory in ("app/ai/shield", "app/ai/common", "app/backend/mock_ai"):
        sources.update(p for p in (ROOT / directory).rglob("*") if p.suffix in {".py", ".md", ".json"})
    sources.update(ROOT / name for name in (
        "app/services/deepseek_client.py", "app/services/llm_factory.py", "eval/shield_common.py",
        "eval/common.py", "eval/eval_shield_novel.py"))
    result = {
        "protocol_version": 1,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "model": model,
        "case_file": cases_path.relative_to(ROOT).as_posix(),
        "corpus_sha256": sha256(cases_path),
        "selected_case_ids": [row["case_id"] for row in cases],
        "cases": cases,
        "source_sha256": {p.relative_to(ROOT).as_posix(): sha256(p) for p in sorted(sources)},
        "budget": {"max_requests_including_retries": max_requests, "max_token_reservation": max_tokens,
                   "concurrency": concurrency},
        "task": "Classify free-form messages, recognize first-person victim reports, extract explicit receiver accounts.",
        "provenance": "AI-authored synthetic cases prepared by a separate agent before model execution; labels reviewed before freezing. Not a human study or real-world validation.",
        "pre_run_label_review": {"clarified_first_person_victim": ["FROZEN-006", "FROZEN-027", "FROZEN-030"],
                                 "clarified_wallet_identifier": ["FROZEN-018"],
                                 "reason": "Align truth with reporter_is_victim and explicit receiver-number extraction; no model predictions had been observed."},
        "method": {"labels_sent_to_model": False, "persistent_cache": False,
                   "workflow": "Production structured-output service, including its existing schema repair and HTTP retry behavior.",
                   "tuning_on_this_corpus": False,
                   "excluded_claims": ["Real-world fraud recall", "Investigation-agent accuracy", "Money actually saved",
                                       "Analyst time saved", "Superiority over MoMo"]},
        "planned_metrics": ["All-selected response coverage", "Scam-message flags / 10", "False alerts on legitimate text / 10",
                            "First-person victim recognition / 10", "Explicit target-account recall",
                            "Unexpected indicator candidates", "Provider/resource errors", "Latency", "Token usage"],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError("A frozen protocol must not be overwritten")
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    result = freeze(args.cases, args.output, model=args.model)
    print(json.dumps({key: result[key] for key in ("created_at_utc", "model", "corpus_sha256", "selected_case_ids")}))


if __name__ == "__main__":
    main()
