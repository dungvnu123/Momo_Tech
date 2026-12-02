"""Isolated input views for an investigation that excludes one evidence family."""
from copy import deepcopy
from pathlib import Path

from app.utils import load_prompt_catalog
from .robustness import FAMILIES


_TEXT = load_prompt_catalog(Path(__file__).parent / "prompts" / "whatif_context.json")
_IP_FIELDS = frozenset({"ip", "ip_type"})
_IP_SIGNALS = FAMILIES["ip"]["signals"]


def copy_whatif(whatif):
    if whatif is None:
        return None
    if not isinstance(whatif, dict) or whatif.get("family") != "ip":
        raise ValueError("Only the IP what-if view is supported")
    result = deepcopy(whatif)
    after = result.get("after")
    if not isinstance(after, dict) or not isinstance(after.get("signals"), list):
        raise ValueError("Invalid what-if signal snapshot")
    if any(not isinstance(signal, str) or signal in _IP_SIGNALS for signal in after["signals"]):
        raise ValueError("Excluded evidence remains in the what-if snapshot")
    if not isinstance(after.get("reason"), str):
        raise ValueError("Invalid what-if reason")
    return result


def excludes_ip(context):
    return getattr(context, "whatif", None) is not None


def application_view(context, application):
    """Remove network observations before computing any dependent facts."""
    if excludes_ip(context):
        return {key: value for key, value in application.items() if key not in _IP_FIELDS}
    return application


def technical_summary(profile):
    """The other counts are independent of IP; rebuild text from those counts."""
    result = deepcopy(profile)
    for field in ("counts", "bad"):
        result[field] = {key: value for key, value in result[field].items() if key not in _IP_SIGNALS}
    counts = result["counts"]
    result["summary"] = "; ".join(
        f"{counts[key]} {_TEXT['technical_label_' + key]}"
        for key in ("sim_new", "emulator", "hooked", "device_new", "fast_fill", "night") if counts.get(key)
    ) or _TEXT["no_remaining_technical_signal"]
    result["excluded_signal_families"] = ["ip"]
    return result


def withheld_reviews():
    # Past reviews may quote removed evidence. They remain comparison history,
    # never a source of independent facts in the isolated investigation.
    return {"items": [], "total": 0, "truncated": False, "omitted_for_what_if": True,
            "scope": _TEXT["withheld_review_scope"]}
