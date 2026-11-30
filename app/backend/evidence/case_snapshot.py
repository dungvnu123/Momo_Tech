"""A single bounded read of case evidence, with explicit victim protection facts."""
from collections import Counter, defaultdict
from math import isfinite

from app.tools.cluster_summary import summarize_money

from .credit import LOCAL_TIME, credit_profile, instant
from .loans import applications_at
from .transactions import transaction_rows, transaction_view
from .rule_leads import rule_leads
from .relations import attach_coordination


def _technical_profile(app, credit):
    adverse, unknown = [], []
    observations = {}
    kind = app.get("ip_type")
    observations["ip_type"] = kind if kind in {"vpn", "datacenter", "mobile", "residential", "corporate"} else None
    if kind in {"vpn", "datacenter"}:
        adverse.append("vpn_or_datacenter")
    elif kind not in {"mobile", "residential", "corporate"}:
        unknown.append("ip_type")
    for field, threshold, label in (
        ("sim_age_days", 30, "new_sim"),
        ("device_first_seen_hours", 24, "new_device"),
        ("fill_time_sec", 90, "fast_application"),
    ):
        try:
            value = float(app[field])
            if not isfinite(value) or value < 0:
                raise ValueError("Negative observation")
            observations[field] = int(value) if value.is_integer() else value
            if value < threshold:
                adverse.append(label)
        except (KeyError, TypeError, ValueError):
            observations[field] = None
            unknown.append(field)
    try:
        raw = str(app.get("is_emulator", "")).lower()
        if raw not in {"true", "false"}:
            observations["is_emulator"] = None
            unknown.append("is_emulator")
        else:
            observations["is_emulator"] = raw == "true"
            if raw == "true":
                adverse.append("emulator")
    except (TypeError, ValueError):
        unknown.append("is_emulator")
    # Only timestamped eKYC observations are valid at cutoff.
    if credit.get("suspicious_ekyc") is None:
        unknown.append("timestamped_ekyc")
    elif credit["suspicious_ekyc"]:
        adverse.append("suspicious_ekyc")
    observations["suspicious_ekyc"] = credit.get("suspicious_ekyc")
    try:
        night = instant(app["applied_at"]).astimezone(LOCAL_TIME).hour < 6
        observations["applied_at"] = app["applied_at"]
    except (KeyError, TypeError, ValueError):
        night = None
        observations["applied_at"] = None
        unknown.append("applied_at")
    return {
        "record_id": "technical_snapshot:" + app["app_id"],
        "app_id": app["app_id"],
        "observations": observations,
        "adverse_signals": adverse,
        "unknown_observations": unknown,
        "observations_complete": not unknown,
        "normal_technical_profile": not adverse and not unknown,
        "night_application": night,
        "source_refs": [app["loan_record_id"], *credit.get("source_refs", [])],
        "limitation": "These observations do not establish who controlled the wallet or criminal intent.",
    }


def evidence_inputs(context, ids):
    apps = applications_at(context, ids)
    reports = [dict(row, record_id="reports:" + row["report_id"]) for row in context.reports()]
    transfers = [transaction_view(context, row, reports) for row in transaction_rows(context, ids)]
    credit = credit_profile(context, ids)
    credits = {row["app_id"]: row for row in credit["credit_profiles"]}
    technical = attach_coordination([_technical_profile(app, credits[app["app_id"]]) for app in apps], apps)
    return apps, transfers, reports, credit, technical


def victim_signals(apps, transfers, reports, technical):
    profiles = {row["app_id"]: row for row in technical}
    result = []
    for app in apps:
        identifier = app["app_id"]
        self_reports = [row for row in reports if row.get("reporter_is_victim") and identifier in row.get("reporter_app_ids", [])]
        rapid_simo = [row for row in transfers if row["app_id"] == identifier
                      and row.get("status", "done") == "done"
                      and row.get("simo_flag") is True
                      and row.get("minutes_after_disbursal") is not None
                      and 0 <= row["minutes_after_disbursal"] <= 120]
        by_recipient = defaultdict(list)
        for row in rapid_simo:
            by_recipient[row["recipient_node_id"]].append(row)
        # The 80% threshold must apply to one recipient, not several collectors.
        recipient_rows = max(by_recipient.values(), key=lambda rows: sum(row["amount"] for row in rows), default=[])
        amount = sum(row["amount"] for row in recipient_rows)
        loan = int(app["amount"])
        normal = profiles[identifier]["normal_technical_profile"]
        simo_basis = normal and loan > 0 and amount * 5 >= loan * 4
        basis = (["self_report"] if self_reports else []) + (["rapid_simo_normal_tech"] if simo_basis else [])
        refs = [row["record_id"] for row in self_reports] + [row["record_id"] for row in recipient_rows]
        result.append({
            "app_id": identifier,
            "possible_victim_signal": bool(basis),
            "victim_signal_basis": basis,
            "victim_self_report_count": len(self_reports),
            "rapid_simo_amount": amount,
            "rapid_simo_ratio": round(amount / loan, 4) if loan > 0 else None,
            "rapid_simo_transfer_ids": [row["transfer_id"] for row in recipient_rows][:20],
            "rapid_simo_recipient_node_id": recipient_rows[0]["recipient_node_id"] if recipient_rows else None,
            "normal_technical_profile": normal,
            "victim_signal_source_refs": refs[:20],
            "victim_signal_refs_truncated": len(refs) > 20,
        })
    return result


def participant_signals(transfers, technical, victims):
    """Rule screening signals; neither signal determines the borrower's role."""
    senders = defaultdict(set)
    for row in transfers:
        if row.get("status", "done") == "done" and row.get("recipient_node_id"):
            senders[row["recipient_node_id"]].add(row["app_id"])
    result = {}
    for profile in technical:
        identifier = profile["app_id"]
        hubs = sorted(node for node, apps in senders.items() if identifier in apps and len(apps) >= 3)
        basis = (["three_plus_adverse_technical"] if len(profile["adverse_signals"]) >= 3 else []) + \
                (["shared_recipient_three_plus_senders"] if hubs else [])
        if victims[identifier]["possible_victim_signal"]:
            basis = []
        refs = [profile["record_id"]] if "three_plus_adverse_technical" in basis else []
        if "shared_recipient_three_plus_senders" in basis:
            refs += [row["record_id"] for row in transfers
                     if row["app_id"] == identifier and row.get("recipient_node_id") in hubs][:10]
        result[identifier] = {"participant_signal": bool(basis), "participant_signal_basis": basis,
                              "participant_signal_refs": refs}
    return result


def protected_victim_ids(context):
    apps, transfers, reports, _, technical = evidence_inputs(context, sorted(context.readable_ids))
    return {row["app_id"] for row in victim_signals(apps, transfers, reports, technical) if row["possible_victim_signal"]}


def read_case_snapshot(context, ids, *, limit=20, offset=0):
    apps, transfers, reports, credit, technical = evidence_inputs(context, ids)
    coverage = {
        "as_of": context.cutoff,
        "scope_complete": set(ids) == set(context.ids),
        "cohort_truncated": context.alert.get("context", {}).get("scope_truncated", False),
        "loan_scope": "Latest disbursement at cutoff or the triggering transfer's explicit loan binding; held attempts are excluded from outflow totals.",
        "report_analysis": {"complete": all(row["annotation_mode"] not in {"mock", "unknown"} for row in reports),
                            "report_count": len(reports), "note": "Stored annotations are unverified; annotation_mode identifies their origin."},
    }
    data = summarize_money(
        [{"app_id": app["app_id"], "amount": app["amount"], "record_id": app["loan_record_id"]} for app in apps],
        transfers, reports, cluster_id=context.alert["cluster_id"], limit=limit, offset=offset, coverage=coverage,
    )
    signals = {row["app_id"]: row for row in victim_signals(apps, transfers, reports, technical)}
    participants = participant_signals(transfers, technical, signals)
    for summary in data["application_summaries"]:
        summary.update(signals[summary["app_id"]])
        summary.update(participants[summary["app_id"]])
    counts = Counter(flag for profile in technical for flag in profile["adverse_signals"])
    devices, references = defaultdict(set), defaultdict(set)
    for app in apps:
        if app.get("device_id"):
            devices[app["device_id"]].add(app["app_id"])
        for field in ("ref1_phone", "ref2_phone"):
            if app.get(field):
                references[app[field]].add(app["app_id"])
    shared_devices = sorted(sorted(group) for group in devices.values() if len(group) > 1)
    shared_references = sorted(sorted(group) for group in references.values() if len(group) > 1)
    reviews = context.review_snapshot
    data.update({
        "alert_id": context.alert["alert_id"], "alert_kind": context.alert.get("kind"),
        "triggering_transfer_id": context.alert.get("transfer_id"),
        "signals": context.alert["signals"],
        "rule_leads": rule_leads(apps, transfers, technical, signals),
        "technical_profiles": technical,
        "technical_summary": {"counts": dict(counts), "applications": len(apps),
                              "observations_complete": sum(profile["observations_complete"] for profile in technical),
                              "shared_device_count": len(shared_devices),
                              "max_device_applications": max((len(group) for group in devices.values()), default=0),
                              "shared_reference_count": len(shared_references),
                              "max_reference_applications": max((len(group) for group in references.values()), default=0),
                              "shared_device_app_ids": shared_devices[:20],
                              "shared_reference_app_ids": shared_references[:20],
                              "groups_truncated": len(shared_devices) > 20 or len(shared_references) > 20},
        "credit_profiles": credit["credit_profiles"],
        "credit_coverage": credit["coverage"],
        "staff_reviews": reviews["items"][:10],
        "review_context": {**{key: value for key, value in reviews.items() if key != "items"},
                           "preview_truncated": reviews["total"] > 10},
    })
    data["limitations"].append("possible_victim_signal requires victim support/review; it does not verify identity or confirm a victim claim.")
    return data
