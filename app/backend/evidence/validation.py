"""Ground action recommendations without assigning a fraud verdict by rule."""


def _direct_transfers(data):
    records = list(data.get("transfers", []))
    if data.get("transfer"):
        records.append(data["transfer"])
    result = {}
    for record in records:
        identifier = record.get("transfer_id") if isinstance(record, dict) else None
        if not isinstance(identifier, str) or not identifier:
            raise ValueError("Transfer evidence must contain a transfer_id")
        if identifier in result and result[identifier] != record:
            raise ValueError("One source contains conflicting versions of a transfer")
        result[identifier] = record
    return result


def _warning(record):
    return (record.get("simo_flag") is True
            or record.get("verified_reported_recipient_count", 0) > 0
            or record.get("customer_says_coached") is True)


def validate_case(context, case, steps):
    transactions = {}
    by_source = {}
    for step in steps:
        if not step.result.get("ok") or step.name == "submit_case":
            continue
        data = step.result.get("data", {})
        records = _direct_transfers(data)
        if step.name == "get_read_evidence":
            original = by_source.get(data.get("source_read"))
            if original is None:
                raise ValueError("Retrieved evidence must reference an earlier successful read")
            if any(record != original.get(identifier) for identifier, record in records.items()):
                raise ValueError("Retrieved transfer must exactly match its original source")
            for item in data.get("retrieved_records", []):
                record = item.get("record") if isinstance(item, dict) else None
                if not isinstance(record, dict) or not record.get("transfer_id"):
                    continue
                identifier = record["transfer_id"]
                if record != original.get(identifier):
                    raise ValueError("Retrieved transfer must exactly match its original source")
                if item.get("app_ids") != [record.get("app_id")]:
                    raise ValueError("Retrieved transfer application attribution must match its original record")
                records[identifier] = record
        by_source[step.tool_call_id] = records
        for identifier, record in records.items():
            transactions.setdefault(identifier, []).append(record)
    focused = context.alert.get("transfer_id")
    if context.alert.get("kind") == "transfer" and focused:
        if focused not in transactions:
            raise ValueError("Read triggering_transfer_id with get_transfer or money_flow before concluding a transfer alert")
        if not any(item.transfer_id == focused for item in case.transaction_assessments):
            raise ValueError("Supply a transaction_assessments entry for triggering_transfer_id; borrower role can remain inconclusive")
    if case.verdict == "inconclusive" and not case.missing_information:
        raise ValueError("State the specific missing_information and actionable checks; do not use a generic uncertain conclusion")
    seen = set()
    for item in case.transaction_assessments:
        if item.transfer_id in seen:
            raise ValueError("Assess each transfer once")
        seen.add(item.transfer_id)
        observed = transactions.get(item.transfer_id)
        if observed is None:
            raise ValueError("Assess only transfers observed in successful tool results")
        cited = [by_source[e.source][item.transfer_id] for e in item.evidence
                 if item.transfer_id in by_source.get(e.source, {})]
        if not cited:
            raise ValueError("Transaction evidence must cite a tool result containing that exact transfer")
        if item.recommendation == "hold" and not any(_warning(record) for record in cited):
            raise ValueError("Hold needs a recorded recipient warning with verified scope; mock assessments or number-only bank matches require warn or review")
        if item.recommendation == "allow" and any(record.get("simo_flag") is True for record in observed):
            raise ValueError("A recorded SIMO warning is unresolved; recommend review, warn or hold instead of allow")
