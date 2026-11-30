"""Bounded investigation leads from observed rules, never borrower verdicts."""
from collections import defaultdict


def rule_leads(apps, transfers, technical, victims, *, limit=6):
    protected = {identifier for identifier, row in victims.items() if row["possible_victim_signal"]}
    leads = []

    def add(rule_id, identifiers, refs, checks, alternative):
        identifiers = sorted(set(identifiers) - protected)
        if identifiers:
            refs = sorted(set(refs))
            leads.append({"rule_id": rule_id, "app_ids": identifiers[:8],
                          "app_ids_truncated": len(identifiers) > 8,
                          "source_record_ids": refs[:12], "source_record_ids_truncated": len(refs) > 12,
                          "suggested_reads": checks(identifiers[0]),
                          "innocent_alternative": alternative})

    adverse = [row for row in technical if len(row["adverse_signals"]) >= 3
               and row["app_id"] not in protected]
    add("three_plus_adverse_technical", [row["app_id"] for row in adverse],
        [row["record_id"] for row in adverse],
        lambda first: [{"tool": "related_applications", "arguments": {
            "app_id": first, "relation": "shared_device", "limit": 20}}],
        "Device/SIM changes or authorized assistance can explain technical anomalies; check attributable coordination and possible account takeover.")

    recipients = defaultdict(list)
    for row in transfers:
        if row.get("status", "done") == "done" and row.get("recipient_node_id"):
            recipients[row["recipient_node_id"]].append(row)
    ordered_recipients = sorted(recipients.items(), key=lambda item: (
        -len({row["app_id"] for row in item[1]}), tuple(sorted(row["record_id"] for row in item[1]))))
    for node, rows in ordered_recipients:
        identifiers = {row["app_id"] for row in rows}
        if len(identifiers) >= 3:
            add("shared_recipient_three_plus_senders", identifiers,
                [row["record_id"] for row in rows],
                lambda first, node=node: [{"tool": "account_senders", "arguments": {
                    "node_id": node, "limit": 20, "offset": 0}}],
                "A legitimate merchant or a scam collector receiving victims' money can also have many senders; compare sender control and victim evidence.")

    for relation, fields in (("shared_device", ("device_id",)),
                             ("shared_reference", ("ref1_phone", "ref2_phone"))):
        groups = defaultdict(set)
        for app in apps:
            for value in {app.get(field) for field in fields}:
                if not str(value or "").strip():
                    continue
                groups[value].add(app["app_id"])
        # Different identifiers may connect the same cohort; disclose it once.
        for identifiers in sorted({tuple(sorted(group)) for group in groups.values() if len(group) >= 2}):
            add(relation, identifiers, ["technical_snapshot:" + identifier for identifier in identifiers],
                lambda first, relation=relation: [{"tool": "related_applications", "arguments": {
                    "app_id": first, "relation": relation, "limit": 20}}],
                "Household members, colleagues or an authorized helper can share this relation; compare timing, money and independent technical evidence.")
    return {"items": leads[:limit], "total": len(leads), "truncated": len(leads) > limit,
            "purpose": "Rule hypotheses guide evidence reads, not role labels. Cite observed source records, check counterevidence and protect possible victims."}
