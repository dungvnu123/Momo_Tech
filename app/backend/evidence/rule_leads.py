"""Bounded investigation leads from observed rules, never borrower verdicts."""
from pathlib import Path
from app.utils import load_prompt_catalog


from collections import defaultdict

_TEXT = load_prompt_catalog(Path(__file__).parent / 'prompts/rule_leads.json')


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
        _TEXT['technical_alternative'])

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
                _TEXT['recipient_alternative'])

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
                _TEXT['shared_relation_alternative'])
    return {"items": leads[:limit], "total": len(leads), "truncated": len(leads) > limit,
            "purpose": _TEXT['purpose']}
