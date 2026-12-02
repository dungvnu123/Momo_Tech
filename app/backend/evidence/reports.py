from pathlib import Path
from app.utils import load_prompt_catalog

import json

from .transactions import recipient_key, transaction_rows
from app.graph.normalize import account

_TEXT = load_prompt_catalog(Path(__file__).parent / 'prompts/reports.json')


def report_views(context):
    wallets = {r["phone"] for r in context.store.apps(sorted(context.readable_ids))}
    recipients = {recipient_key(t) for t in transaction_rows(context, sorted(context.readable_ids))}
    reports = []
    for row in context.store.q("SELECT * FROM reports WHERE reported_at <= ? ORDER BY reported_at,report_id", context.cutoff):
        cursor = context.alert.get("context", {}).get("event_sequence")
        linked_by_staff = False
        if cursor is not None:
            position = context.store.q("SELECT sequence, app_id FROM ai_events WHERE kind='report' AND source_id=?", row["report_id"])
            if position and position[0]["sequence"] > cursor:
                continue
            linked_by_staff = bool(position and not row["reporter_phone"] and position[0]["app_id"] in context.readable_ids)
        analysis = json.loads(row["analysis"])
        indicators = analysis["indicators"]
        identifiers = set(indicators["accounts"] + indicators["phones"])
        canonical = analysis.get("canonical_indicators")
        matched_keys = [key for key in recipients if account(key[0],key[1],key[2]) in canonical] if canonical is not None else [key for key in recipients if key[2] in identifiers]
        matched = sorted(context.token(key) for key in matched_keys)
        if not matched and row["reporter_phone"] not in wallets and not linked_by_staff:
            continue
        reporters = context.store.q("SELECT app_id FROM apps WHERE phone=? AND applied_at <= ?",
                                    row["reporter_phone"], context.cutoff)
        reports.append({
            "report_id": row["report_id"], "reported_at": row["reported_at"],
            "source": {"table": "reports", "id": row["report_id"]},
            "verdict": analysis["verdict"], "reporter_is_victim": analysis["reporter_is_victim"],
            "reporter_app_ids": [r["app_id"] for r in reporters],
            "unresolved_receiver_count": len(analysis.get("unresolved_receivers", [])),
            "matched_recipient_node_ids": matched,
            "recipient_match_basis": {context.token(key): "bank_qualified_identifier" if canonical is not None and key[0]=="bank" else "identifier_only_bank_unavailable" if key[0] == "bank" else "wallet_identifier"
                                      for key in matched_keys},
            "match_basis": "identifier_only_bank_unavailable" if matched else "staff_linked_report" if linked_by_staff else "reporter_wallet",
            "annotation_mode": analysis.get("mode", "unknown"),
            "verification_status": analysis.get("verification_status", "unverified"),
            "loan_attribution": _TEXT['loan_attribution'],
        })
    return reports
