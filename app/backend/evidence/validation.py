"""Ground action recommendations without assigning a fraud verdict by rule."""
from pathlib import Path
from app.utils import load_prompt_catalog

_TEXT = load_prompt_catalog(Path(__file__).parent / 'prompts/validation.json')




def _direct_transfers(data):
    records = list(data.get("transfers", []))
    if data.get("transfer"):
        records.append(data["transfer"])
    result = {}
    for record in records:
        identifier = record.get("transfer_id") if isinstance(record, dict) else None
        if not isinstance(identifier, str) or not identifier:
            raise ValueError(_TEXT['transfer_id'])
        if identifier in result and result[identifier] != record:
            raise ValueError(_TEXT['conflicting_transfer'])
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
                raise ValueError(_TEXT['earlier_read'])
            if any(record != original.get(identifier) for identifier, record in records.items()):
                raise ValueError(_TEXT['exact_transfer'])
            for item in data.get("retrieved_records", []):
                record = item.get("record") if isinstance(item, dict) else None
                if not isinstance(record, dict) or not record.get("transfer_id"):
                    continue
                identifier = record["transfer_id"]
                if record != original.get(identifier):
                    raise ValueError(_TEXT['exact_transfer'])
                if item.get("app_ids") != [record.get("app_id")]:
                    raise ValueError(_TEXT['transfer_attribution'])
                records[identifier] = record
        by_source[step.tool_call_id] = records
        for identifier, record in records.items():
            transactions.setdefault(identifier, []).append(record)
    focused = context.alert.get("transfer_id")
    if context.alert.get("kind") == "transfer" and focused:
        if focused not in transactions:
            raise ValueError(_TEXT['read_triggering_transfer'])
        if not any(item.transfer_id == focused for item in case.transaction_assessments):
            raise ValueError(_TEXT['assess_triggering_transfer'])
    if case.verdict == "inconclusive" and not case.missing_information:
        raise ValueError(_TEXT['missing_information'])
    seen = set()
    for item in case.transaction_assessments:
        if item.transfer_id in seen:
            raise ValueError(_TEXT['duplicate_assessment'])
        seen.add(item.transfer_id)
        observed = transactions.get(item.transfer_id)
        if observed is None:
            raise ValueError(_TEXT['observed_transfer'])
        cited = [by_source[e.source][item.transfer_id] for e in item.evidence
                 if item.transfer_id in by_source.get(e.source, {})]
        if not cited:
            raise ValueError(_TEXT['exact_transfer_evidence'])
        if item.recommendation == "hold" and not any(_warning(record) for record in cited):
            raise ValueError(_TEXT['hold_warning'])
        if item.recommendation == "allow" and any(record.get("simo_flag") is True for record in observed):
            raise ValueError(_TEXT['unresolved_simo'])
