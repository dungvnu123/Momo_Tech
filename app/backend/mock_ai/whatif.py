"""Explain a counterfactual snapshot without inventing individual evidence or roles."""
from copy import deepcopy
import json
from pathlib import Path


_TEXT = json.loads((Path(__file__).parent / "prompts" / "whatif.json").read_text(encoding="utf-8"))
_ROLES = {"suspected_participant", "possible_victim", "no_adverse_evidence", "undetermined"}


async def explain_what_if(whatif: dict, base_case: dict | None = None) -> dict:
    """Async-compatible rule fallback; neither snapshot nor original case is changed.

    Group connectivity is useful context, but it does not establish a person's role.
    This fallback has no record-level investigation tools, so all after-roles remain
    undetermined and no source references are manufactured.
    """
    snapshot = deepcopy(whatif)
    base = base_case or {}
    assessments = {row["app_id"]: row for row in base.get("application_assessments", []) if row.get("app_id")}
    groups = snapshot.get("groups_after", [])
    linked = {app_id for group in groups for app_id in group.get("app_ids", [])}
    detached = set(snapshot.get("detached", []))
    app_ids = sorted(set(snapshot["app_ids"]) if "app_ids" in snapshot else linked | detached | set(assessments))
    comparisons = []
    for app_id in app_ids:
        old = assessments.get(app_id, {})
        before_role = old.get("role", "undetermined")
        if before_role not in _ROLES or old.get("assessment_status") == "not_assessed":
            before_role = "undetermined"
        reason_key = "detached_reason" if app_id in detached else "linked_reason" if app_id in linked else "unknown_reason"
        comparisons.append({"app_id": app_id, "before_role": before_role, "after_role": "undetermined",
                            "reason": _TEXT[reason_key], "evidence": []})

    before = snapshot.get("before", {}).get("decision", "skip")
    after = snapshot.get("after", {}).get("decision", "skip")
    summary = _TEXT["summary"].format(
        label=snapshot.get("label", snapshot.get("family", "")),
        before=_TEXT["decisions"].get(before, _TEXT["unknown_decision"]),
        after=_TEXT["decisions"].get(after, _TEXT["unknown_decision"]),
        groups=len(groups), detached=len(detached))
    missing = list(dict.fromkeys([*snapshot.get("questions", []), _TEXT["missing_records"], _TEXT["role_limit"]]))
    return {"mode": "rule", "status": "completed", "what_if": snapshot,
            "base_version_id": base.get("version_id") or base.get("base_version_id"),
            "summary": summary, "independent_evidence": [],
            "application_comparisons": comparisons, "missing_information": missing}
