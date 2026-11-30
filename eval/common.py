"""Shared safeguards for manual evaluations. No model requests occur on import."""
import argparse
import contextvars
import hashlib
import json
import math
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path


RESOURCE_CODES = {401: "authentication", 402: "insufficient_balance", 403: "authorization", 429: "rate_limit"}
UNAVAILABLE_CODES = {code: "provider_unavailable" for code in (500, 502, 503, 504)}


class EvaluationStopped(RuntimeError):
    pass


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def add_limits(parser):
    parser.add_argument("--limit", type=positive, default=1, help="Maximum selected cases (default: 1)")
    parser.add_argument("--concurrency", type=positive, choices=range(1, 5), default=1)
    parser.add_argument("--max-requests", type=positive, default=6, help="Maximum actual HTTP attempts, including retries")
    parser.add_argument("--max-tokens", type=positive, default=100_000, help="Conservative token reservation ceiling; see preflight")
    parser.add_argument("--run", action="store_true", help="Opt in to paid model calls; otherwise print preflight only")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))


def resource_error(reason=None, error=None):
    if isinstance(error, EvaluationStopped):
        return "evaluation_budget"
    code = getattr(error, "code", None)
    if code is None:
        code = getattr(getattr(error, "response", None), "status_code", None)
    resource_codes = RESOURCE_CODES | UNAVAILABLE_CODES
    if code in resource_codes:
        return resource_codes[code]
    reason = str(reason or "")
    for code, name in resource_codes.items():
        if f"provider_error_{code}" in reason:
            return name
    return None


class BudgetMeter:
    """Reserve UTF-8 payload bytes + output cap per attempt; charge unknown usage.

    This is a conservative estimate, not exact tokenization.
    """
    def __init__(self, *, max_requests, max_tokens):
        self.max_requests, self.max_tokens = max_requests, max_tokens
        self.attempts = self.accounted_tokens = self.reserved_tokens = 0
        self.records = []
        self.stop_reason = None
        self.blocked_samples = set()
        self._sample = contextvars.ContextVar("evaluation_sample", default="unscoped")
        self._pending = defaultdict(list)

    @contextmanager
    def sample(self, identifier):
        token = self._sample.set(identifier)
        try:
            yield
        finally:
            # Missing response metadata must not refund unknown spend.
            pending = self._pending.pop(identifier, [])
            self.reserved_tokens -= sum(pending)
            self.accounted_tokens += sum(pending)
            self._sample.reset(token)

    def before_request(self, payload):
        identifier = self._sample.get()
        body_bytes = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        reservation = body_bytes + int(payload.get("max_tokens") or 8192)
        if self.stop_reason or self.attempts >= self.max_requests or self.accounted_tokens + self.reserved_tokens + reservation > self.max_tokens:
            self.blocked_samples.add(identifier)
            self.stop_reason = self.stop_reason or "evaluation_budget"
            raise EvaluationStopped(self.stop_reason)
        self.attempts += 1
        self.reserved_tokens += reservation
        self._pending[identifier].append(reservation)

    def observe(self, metadata):
        identifier = self._sample.get()
        pending = self._pending[identifier]
        reservation = pending.pop(0) if pending else 0
        self.reserved_tokens -= reservation
        total = metadata.get("total_tokens")
        self.accounted_tokens += total if isinstance(total, int) else reservation
        record = {**metadata, "sample_id": identifier, "reserved_tokens": reservation}
        self.records.append(record)
        if metadata.get("status_code") in RESOURCE_CODES:
            self.stop_reason = RESOURCE_CODES[metadata["status_code"]]

    def attach(self, client):
        if not hasattr(client, "before_request") or not hasattr(client, "usage_observer"):
            raise RuntimeError("This evaluator requires a client with request-budget and usage hooks")
        client.before_request, client.usage_observer = self.before_request, self.observe
        return client

    def sample_resource_error(self, identifier):
        if identifier in self.blocked_samples:
            return self.stop_reason or "evaluation_budget"
        for record in self.records:
            if record["sample_id"] == identifier and record.get("status_code") in RESOURCE_CODES:
                return RESOURCE_CODES[record["status_code"]]
        return None

    def summary(self):
        keys = ("input_tokens", "cache_hit_tokens", "cache_miss_tokens", "output_tokens", "total_tokens")
        return {
            "http_attempts": self.attempts,
            "max_requests": self.max_requests,
            "max_tokens": self.max_tokens,
            "usage": {key: sum(r[key] for r in self.records if isinstance(r.get(key), int)) for key in keys},
            "attempts_without_usage": sum(r.get("total_tokens") is None for r in self.records),
            "accounted_tokens": self.accounted_tokens,
            "stop_reason": self.stop_reason,
            "reservation_method": "UTF-8 request-body bytes plus max output tokens; conservative, not exact tokenization",
        }


def signature(model, files=(), extra=None):
    payload = {"model": model, "files": {str(p): hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in files}, "extra": extra}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def load_jsonl(path):
    rows, invalid = [], 0
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                invalid += 1
    return rows, invalid


def append_jsonl(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    needs_newline = False
    if path.exists() and path.stat().st_size > 0:
        with path.open("rb") as previous:
            previous.seek(-1, 2)
            needs_newline = previous.read(1) != b"\n"
    with path.open("a", encoding="utf-8") as stream:
        stream.write(("\n" if needs_newline else "") + json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def latencies(rows):
    values = sorted(row["seconds"] for row in rows if row.get("status") == "completed")
    def percentile(fraction):
        if not values:
            return None
        index = (len(values) - 1) * fraction
        lower, upper = math.floor(index), math.ceil(index)
        return round(values[lower] + (values[upper] - values[lower]) * (index - lower), 3)
    return {"successful_cases": len(values), "p50_seconds": percentile(.5), "p95_seconds": percentile(.95)}


def preflight(args, cases, meter, **extra):
    result = {
        "mode": "paid_run" if args.run else "preflight_only",
        "selected_cases": len(cases), "case_ids": list(cases),
        "concurrency": args.concurrency,
        "budget": meter.summary(), **extra,
    }
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return result
