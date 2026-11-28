"""Application-level eKYC and loan-scoped arrears, reconstructed at the alert cutoff."""

from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from statistics import median
from zoneinfo import ZoneInfo

from app import db
from .loans import applications_at

LOCAL_TIME = ZoneInfo("Asia/Ho_Chi_Minh")


def instant(value):
    value = datetime.fromisoformat(value)
    return value if value.tzinfo else value.replace(tzinfo=LOCAL_TIME)


def amount(value):
    try:
        number = Decimal(str(value))
        return number if number.is_finite() and number >= 0 else None
    except InvalidOperation:
        return None


def credit_profile(context, ids):
    cutoff = instant(context.cutoff)
    grouped = {}
    invalid = defaultdict(set)
    for table in ("ekyc_sessions", "schedule", "repayments"):
        rows = (
            context.store.q(f"SELECT * FROM {table} WHERE app_id=ANY(?)", list(ids))
            if db.has_table(context.store.db, table)
            else []
        )
        bucket = defaultdict(list)
        seen_attempts = set()
        for row in rows:
            timestamp = (
                row.get("ts")
                if table == "ekyc_sessions"
                else row.get("paid_at")
                if table == "repayments"
                else None
            )
            try:
                index = int(row["attempt_no"] if table == "ekyc_sessions" else row["term_no"])
                if index < 1:
                    raise ValueError("Invalid attempt/term")
                if table != "schedule" and instant(timestamp) > cutoff:
                    continue
                if table == "schedule":
                    datetime.fromisoformat(row["due_date"])
            except (ValueError, TypeError, KeyError):
                invalid[table].add(row["app_id"])
                continue
            if table == "ekyc_sessions":
                key = (row["app_id"], index)
                if key in seen_attempts:
                    invalid[table].add(row["app_id"])
                    continue
                seen_attempts.add(key)
            bucket[row["app_id"]].append(row)
        grouped[table] = bucket
    profiles = []
    for app in applications_at(context, ids):
        identifier = app["app_id"]
        sessions = sorted(
            grouped["ekyc_sessions"][identifier],
            key=lambda r: (instant(r["ts"]), int(r["attempt_no"])),
        )
        latest = sessions[-1] if sessions else None
        score = amount(latest.get("liveness_score")) if latest else None
        if score is not None and score > 1:
            score = None
        hooked = str(latest.get("is_rooted_or_hooked", "")).lower() if latest else ""
        checks = []
        if latest:
            if latest.get("result") in {"PASS", "FAIL"}:
                checks.append(latest["result"] == "FAIL")
            if score is not None:
                checks.append(score < Decimal("0.85"))
            if hooked in {"true", "false"}:
                checks.append(hooked == "true")
            if len(sessions) >= 3:
                checks.append(True)
        complete_ekyc = (
            latest
            and latest.get("result") in {"PASS", "FAIL"}
            and score is not None
            and not identifier in invalid["ekyc_sessions"]
            and hooked in {"true", "false"}
        )
        suspicious = True if any(checks) else False if complete_ekyc else None
        limits = []
        refs = [f"ekyc_sessions:{identifier}:{r['attempt_no']}" for r in sessions]
        dpd = None
        if app.get("loan_id") is not None:
            limits.append(
                "No loan-scoped repayment schedule for live loan; legacy schedule excluded"
            )
        elif not app.get("disbursed_at") or instant(app["disbursed_at"]) > cutoff:
            limits.append("No disbursement observed at cutoff")
        elif not grouped["schedule"][identifier] or not db.has_table(
            context.store.db, "repayments"
        ):
            limits.append("Repayment schedule or payment feed unavailable")
        else:
            paid = defaultdict(Decimal)
            valid = (
                identifier not in invalid["repayments"] and identifier not in invalid["schedule"]
            )
            seen_payments = set()
            for payment in grouped["repayments"][identifier]:
                number = amount(payment.get("amount"))
                payment_id = payment.get("payment_id")
                if number is None or not payment_id or payment_id in seen_payments:
                    valid = False
                else:
                    paid[int(payment["term_no"])] += number
                    seen_payments.add(payment_id)
                if payment_id:
                    refs.append("repayments:" + payment_id)
            overdue = []
            terms = set()
            for term in grouped["schedule"][identifier]:
                index = int(term["term_no"])
                if index in terms:
                    valid = False
                terms.add(index)
                due = amount(term.get("total_due"))
                if due is None:
                    valid = False
                    continue
                refs.append(f"schedule:{identifier}:{index}")
                days = (
                    cutoff.astimezone(LOCAL_TIME).date()
                    - datetime.fromisoformat(term["due_date"]).date()
                ).days
                if days > 0 and paid[index] < due:
                    overdue.append(days)
            if valid and set(paid) <= terms:
                dpd = max(overdue, default=0)
            else:
                limits.append("Invalid or duplicate schedule/payment data; DPD unknown")
        if suspicious is None:
            limits.append("No usable timestamped eKYC observations")
        if any(identifier in invalid[table] for table in grouped):
            limits.append(
                "Invalid timestamp/term observations were excluded; coverage is incomplete"
            )
        profiles.append(
            {
                "record_id": "credit_snapshot:" + identifier,
                "app_id": identifier,
                "loan_record_id": app["loan_record_id"],
                "ekyc_attempts_observed": len(sessions),
                "latest_ekyc_at": latest["ts"] if latest else None,
                "suspicious_ekyc": suspicious,
                "dpd": dpd,
                "source_refs": sorted(set(refs)),
                "limitations": limits,
            }
        )
    known_ekyc = [p["suspicious_ekyc"] for p in profiles if p["suspicious_ekyc"] is not None]
    known_dpd = [p["dpd"] for p in profiles if p["dpd"] is not None]
    return {
        "credit_profiles": profiles,
        "app_ids": list(ids),
        "as_of": context.cutoff,
        "suspicious_ekyc_ratio": sum(known_ekyc) / len(known_ekyc) if known_ekyc else None,
        "median_dpd": median(known_dpd) if known_dpd else None,
        "coverage": {
            "applications": len(profiles),
            "ekyc_known": len(known_ekyc),
            "dpd_known": len(known_dpd),
        },
        "limitations": [
            "eKYC is application-level; repayment history must match the loan. Unknown is not safe; arrears alone do not prove fraud."
        ],
    }
