"""Bounded evidence context over the server-side read ledger."""
import hashlib
import json
from copy import deepcopy

from app.services.json_payload import compact_json
from app.services.tool_llm import ToolMessage

from .assessments import observed_records


RECORD_ARRAYS = ("application_summaries", "technical_profiles", "credit_profiles", "transfers", "reports", "staff_reviews", "application_relations", "retrieved_records")
READ_EVIDENCE = {
    "name": "get_read_evidence",
    "description": "Retrieve exact records from a successful read already in this run. Use its source ID and record_ids or app_ids/record_type from evidence_context; no new or future data is queried. For an oversized omitted record, request only that record with limit=1.",
    "parameters": {
        "type": "object", "additionalProperties": False,
        "properties": {
            "source": {"type": "string"},
            "record_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 20},
            "app_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 8},
            "record_type": {"type": "string", "enum": [*RECORD_ARRAYS, "transfer"]},
            "offset": {"type": "integer", "minimum": 0},
            "limit": {"type": "integer", "minimum": 1, "maximum": 20},
        },
        "required": ["source"],
    },
}


def _reads(steps):
    return [step for step in steps if step.name != "submit_case" and step.result.get("ok")]


def _records(data):
    attribution = observed_records(data)
    for key in RECORD_ARRAYS:
        for row in data.get(key, []):
            if not isinstance(row, dict):
                continue
            record = row.get("record") if key == "retrieved_records" else row
            if isinstance(record, dict) and record.get("record_id"):
                identifier = record["record_id"]
                yield key, record, sorted(attribution.get(identifier, set()))
    record = data.get("transfer")
    if isinstance(record, dict) and record.get("record_id"):
        yield "transfer", record, sorted(attribution.get(record["record_id"], set()))


def visible_reads(messages):
    """Rebuild the tool reads visible to scripted clients."""
    memory = None
    for message in messages:
        if message.role != "user":
            continue
        try:
            value = json.loads(message.content)
        except (ValueError, TypeError):
            continue
        if isinstance(value, dict) and isinstance(value.get("evidence_context"), dict):
            memory = value["evidence_context"]
            break
    if memory is None:
        return [json.loads(message.content) for message in messages if message.role == "tool"]
    result = []
    for group in memory["reads"]:
        data = dict(group["data"])
        for ref in group["records"]:
            item = memory["records"].get(ref["ref"])
            if item is None:
                data["context_details_omitted"] = True
                continue
            field = ref["field"]
            record = item["record"]
            if field == "transfer":
                data[field] = record
            else:
                value = {"record": record, "app_ids": item["app_ids"]} if field == "retrieved_records" else record
                data.setdefault(field, []).append(value)
        for source in group["sources"]:
            result.append({"ok": True, "tool": group["tool"], "tool_call_id": source, "data": data})
    return result


def read_evidence(steps, arguments):
    """Reopen stored evidence, rejecting unknown reads and invented record IDs."""
    allowed = {"source", "record_ids", "app_ids", "record_type", "offset", "limit"}
    try:
        if not isinstance(arguments, dict) or set(arguments) - allowed:
            raise ValueError("Unexpected arguments")
        source = arguments.get("source")
        offset, limit = arguments.get("offset", 0), arguments.get("limit", 10)
        if not isinstance(source, str) or type(offset) is not int or offset < 0:
            raise ValueError("Invalid source or offset")
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("Limit must be between 1 and 20")
        requested = arguments.get("record_ids", [])
        if not isinstance(requested, list) or len(requested) > 20 or any(not isinstance(x, str) for x in requested):
            raise ValueError("Invalid record IDs")
        apps = arguments.get("app_ids", [])
        if not isinstance(apps, list) or len(apps) > 8 or any(not isinstance(x, str) for x in apps):
            raise ValueError("Invalid application IDs")
        kind = arguments.get("record_type")
        if kind is not None and kind not in (*RECORD_ARRAYS, "transfer"):
            raise ValueError("Invalid record type")
        step = next((step for step in _reads(steps) if step.tool_call_id == source), None)
        if step is None:
            raise ValueError("Source must be a successful read in this run")
        data = step.result.get("data", {})
        rows = list(_records(data))
        known = {record["record_id"] for _, record, _ in rows}
        if set(requested) - known:
            raise ValueError("Record IDs must occur in the requested source")
        known_apps = {app for _, _, identifiers in rows for app in identifiers} | set(data.get("app_ids", []))
        known_apps.update(value.get("app_id") for value in (data, data.get("application", {}), data.get("record", {})) if value.get("app_id"))
        if set(apps) - known_apps:
            raise ValueError("Application IDs must occur in the requested source")
        if requested:
            rows = [row for row in rows if row[1]["record_id"] in requested]
        if apps:
            rows = [row for row in rows if set(apps) & set(row[2])]
        if kind:
            rows = [row for row in rows if row[0] == kind]
        page = rows[offset:offset + limit]
        result = {
            "source_read": source,
            "retrieved_records": [{"record": row, "app_ids": apps} for _, row, apps in page],
            "total_records": len(rows), "truncated": offset + len(page) < len(rows),
            "next_offset": offset + len(page) if offset + len(page) < len(rows) else None,
        }
        if not known and not (requested or kind):
            result["original_data"] = data
            for key in ("application", "loan", "app_id", "record"):
                if key in data:
                    result[key] = data[key]
        return {"ok": True, "tool": "get_read_evidence", "data": deepcopy(result)}
    except ValueError as error:
        return {"ok": False, "tool": "get_read_evidence", "error": {"code": "invalid_arguments", "message": str(error)}}


def evidence_context(steps, *, focus=(), max_chars=24000):
    """Deduplicate records; bound detail while retaining scope and provenance."""
    focus = set(focus)
    reads, catalog, failures, protected, latest_reviews = [], {}, [], set(), set()
    for step in steps:
        result = step.result
        if not result.get("ok"):
            failures.append({
                "source": step.tool_call_id, "tool": step.name, "error": result.get("error"),
                **{key: result[key] for key in ("available_evidence_sources", "observed_app_ids") if key in result},
            })
            continue
        if step.name == "submit_case":
            continue
        data = result.get("data", {})
        if data.get("staff_reviews"):
            latest_reviews.add(data["staff_reviews"][0].get("record_id"))
        protected.update(data.get("protected_victim_app_ids", []))
        metadata = {}
        for key, value in data.items():
            if key in RECORD_ARRAYS:
                opaque = []
                for row in value:
                    record = row.get("record") if key == "retrieved_records" and isinstance(row, dict) else row
                    if not isinstance(record, dict) or not record.get("record_id"):
                        opaque.append(row)
                if opaque or not value:
                    metadata[key] = opaque
            elif not (key == "transfer" and isinstance(value, dict) and value.get("record_id")):
                metadata[key] = value
        references = []
        for field, record, apps in _records(data):
            if record.get("possible_victim_signal") or record.get("victim_self_report_count"):
                protected.update(apps)
            digest = hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()[:16]
            identifier = record["record_id"]
            key = identifier + ":" + digest
            if key not in catalog:
                catalog[key] = {"record": record, "app_ids": apps, "sources": []}
            if step.tool_call_id not in catalog[key]["sources"]:
                catalog[key]["sources"].append(step.tool_call_id)
            references.append({"record_id": identifier, "ref": key, "field": field})
        reads.append({"source": step.tool_call_id, "tool": step.name, "data": metadata, "records": references})

    groups = {}
    for read in reads:
        identity = json.dumps({key: value for key, value in read.items() if key != "source"}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if identity not in groups:
            groups[identity] = {"sources": [], **{key: value for key, value in read.items() if key != "source"}}
        groups[identity]["sources"].append(read["source"])
    reopened = {step.tool_call_id for step in steps[-2:] if step.name == "get_read_evidence" and step.result.get("ok")}
    priority = sorted(catalog, key=lambda key: (
        not bool(set(catalog[key]["sources"]) & reopened),
        catalog[key]["record"]["record_id"] not in latest_reviews,
        not bool(set(catalog[key]["app_ids"]) & focus),
        not bool(set(catalog[key]["app_ids"]) & protected),
        not key.startswith(("apps:", "applications:", "credit_snapshot:", "technical_snapshot:")),
        key,
    ))
    def render(selected):
        omitted = [key for key in priority if key not in selected]
        read_index = []
        for group in groups.values():
            refs = [ref for ref in group["records"] if ref["ref"] in selected]
            read_index.append({**group, "records": refs, "record_count": len(group["records"]),
                               "omitted_record_count": len(group["records"]) - len(refs)})
        return {
            "reads": read_index, "records": selected,
            "protected_victim_app_ids": sorted(protected),
            "recent_errors": failures[-2:],
            "details_omitted": list(dict.fromkeys(catalog[key]["record"]["record_id"] for key in omitted))[:20],
            "details_omitted_count": len(omitted), "details_complete": not omitted,
            "instructions": "Cite sources and exact record_id values below. Missing detail is not evidence of safety. Fetch omitted detail with get_read_evidence(source,app_ids,record_type,offset,limit); all records remain on the server even when their IDs are not listed here.",
        }

    selected = {}
    for key in priority:
        candidate = {**selected, key: catalog[key]}
        if len(compact_json(render(candidate))) <= max_chars:
            selected = candidate
    # An explicitly reopened single record may exceed the detail budget.
    last_read = next(reversed(_reads(steps)), None)
    if last_read is not None and last_read.name == "get_read_evidence":
        explicit = [key for key in priority if last_read.tool_call_id in catalog[key]["sources"]]
        if len(explicit) == 1 and explicit[0] not in selected:
            selected = {explicit[0]: catalog[explicit[0]]}
    result = render(selected)
    if len(compact_json(result)) > max_chars:
        result["context_budget_exceeded"] = True
        result["context_budget_note"] = "Required read metadata or one explicitly reopened record exceeds the normal detail budget; exact evidence is retained."
    return result


def model_messages(state, *, remaining, context=None):
    # Keep changing budgets after the static prefix for caching.
    initial = state["messages"][:2]
    context = context if context is not None else evidence_context(state["steps"], focus=state.get("focus") or [state["app_id"]])
    return [
        *initial,
        ToolMessage(role="user", content=compact_json({"evidence_context": context})),
        ToolMessage(role="system", content=(
            f"Ngân sách còn {remaining} tool call, tính cả submit_case. "
            "Đã đọc dữ liệu trong evidence_context thì dùng lại source/record_id đó; không đọc lặp. "
            "Khi còn tối đa 2 lượt, chỉ nộp submit_case; thiếu dữ liệu chọn inconclusive và nêu rõ giới hạn."
        )),
    ]


def visible_record_sources(context):
    pairs = {(source, record) for item in context["records"].values()
             for source in item["sources"] for record in [item["record"]["record_id"]]}
    for read in context["reads"]:
        pairs.update((source, record) for source in read["sources"] for record in observed_records(read["data"]))
    return sorted(pairs)


def validate_visible_evidence(case, steps, visible):
    """A server read ID alone cannot justify a claim about omitted record detail."""
    visible = {tuple(pair) for pair in visible}
    evidence = list(case.evidence)
    if case.cluster_assessment:
        evidence.extend(case.cluster_assessment.evidence)
    for item in case.application_assessments:
        evidence.extend(item.evidence)
    for item in case.transaction_assessments:
        evidence.extend(item.evidence)
        for proof in item.evidence:
            step = next((s for s in steps if s.tool_call_id == proof.source), None)
            if step:
                for _, row, _ in _records(step.result.get("data", {})):
                    if row.get("transfer_id") == item.transfer_id and (proof.source, row["record_id"]) not in visible:
                        raise ValueError("Fetch the omitted transfer with get_read_evidence before assessing it")
    if any((proof.source, record) not in visible for proof in evidence for record in proof.record_ids):
        raise ValueError("Fetch omitted record_ids with get_read_evidence before citing their details")
