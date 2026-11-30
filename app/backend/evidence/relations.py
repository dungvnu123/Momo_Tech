"""Source-backed application links, without exposing device or reference values."""

from collections import defaultdict

from .credit import instant


def attach_coordination(technical, apps):
    """Attach bounded peer observations within this snapshot, not role predictions."""
    devices, references = defaultdict(set), defaultdict(set)
    by_id = {app["app_id"]: app for app in apps}
    for identifier, app in by_id.items():
        if str(app.get("device_id") or "").strip():
            devices[app["device_id"]].add(identifier)
        for field in ("ref1_phone", "ref2_phone"):
            if str(app.get(field) or "").strip():
                references[app[field]].add(identifier)
    for profile in technical:
        identifier = profile["app_id"]
        app = by_id[identifier]
        device_peers = devices.get(app.get("device_id"), set()) - {identifier}
        reference_peers = set().union(*(references.get(app.get(field), set())
                                       for field in ("ref1_phone", "ref2_phone"))) - {identifier}
        refs = list(profile.get("source_refs", [])) + ["apps:" + identifier]
        for kind, peers in (("shared_device", device_peers), ("shared_reference", reference_peers)):
            visible = sorted(peers)[:20]
            profile[kind + "_peer_app_ids"] = visible
            profile[kind + "_peer_count"] = len(peers)
            profile[kind + "_peers_truncated"] = len(peers) > len(visible)
            refs += ["apps:" + peer for peer in visible]
        profile["coordination_scope"] = "current_snapshot"
        profile["source_refs"] = list(dict.fromkeys(refs))
    return technical


def related_applications(context, app_id, relation, offset, limit):
    if not app_id or app_id not in context.readable_ids:
        raise ValueError("Outside readable scope")
    anchor = context.store.apps([app_id])[0]
    if instant(anchor["applied_at"]) > instant(context.cutoff):
        raise ValueError("Application is after cutoff")
    if relation == "shared_device":
        device = anchor.get("device_id")
        predicate, params = "device_id=?", [device]
        has_value = bool(str(device or "").strip())
    elif relation == "shared_reference":
        refs = sorted({anchor[field] for field in ("ref1_phone", "ref2_phone")
                       if str(anchor.get(field) or "").strip()})
        predicate, params = "(ref1_phone=ANY(?) OR ref2_phone=ANY(?))", [refs, refs]
        has_value = bool(refs)
    else:
        raise ValueError("Unknown application relation")
    total, peers = 0, []
    if has_value:
        # Naive source timestamps follow the same Vietnam timezone as instant().
        # Compare instants so an offset representation cannot leak a future app.
        where = (
            "app_id<>? AND " + predicate + " AND "
            "(CASE WHEN applied_at ~ '(Z|[+-][0-9]{2}:?[0-9]{2})$' "
            "THEN applied_at::timestamptz "
            "ELSE applied_at::timestamp AT TIME ZONE 'Asia/Ho_Chi_Minh' END)<=?::timestamptz"
        )
        params = [app_id, *params, instant(context.cutoff)]
        total = int(context.store.q("SELECT COUNT(*) AS total FROM apps WHERE " + where, *params)[0]["total"])
        peers = [row["app_id"] for row in context.store.q(
            "SELECT app_id FROM apps WHERE " + where + " ORDER BY app_id LIMIT ? OFFSET ?",
            *params, limit, offset,
        )]
    capacity = max(0, 100 - len(context.readable_ids))
    discovered = sorted(set(peers) - context.readable_ids)
    context.readable_ids.update(discovered[:capacity])
    records = []
    for peer in peers:
        endpoints = sorted([app_id, peer])
        records.append({
            "record_id": "application_relation:" + relation + ":" + ":".join(endpoints),
            "app_ids": endpoints,
            "relation_type": relation,
            "source_refs": ["apps:" + identifier for identifier in endpoints],
        })
    end = offset + len(peers)
    return {
        "application_relations": records,
        "app_id": app_id,
        "relation_type": relation,
        "total": total,
        "truncated": end < total,
        "next_offset": end if end < total else None,
        "readable_app_ids": sorted(context.readable_ids),
        "unreadable_app_ids": sorted(set(peers) - context.readable_ids),
        "assessment_scope_unchanged": True,
        "coverage": "Exact matching source application fields at cutoff; newly readable applications are bounded to 100 total. Application fields are not versioned.",
        "limitation": "Shared devices or reference contacts can be legitimate family/workplace links. They do not establish wallet control or criminal intent.",
    }
