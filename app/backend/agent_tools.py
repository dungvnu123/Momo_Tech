"""Bounded, masked reads of the backend snapshot at the alert's timestamp."""
from uuid import uuid4
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from .evidence.reports import report_views
from .evidence.transactions import money_flow, transaction_rows, transaction_view
from .evidence.validation import validate_case
from .evidence.cluster_money import cluster_money_flow
from .evidence.loans import application_at
from .evidence.senders import account_senders
from .evidence.relations import related_applications
from .cases.context import snapshot_reviews
from .evidence.credit import credit_profile, instant
from .evidence.case_snapshot import protected_victim_ids, read_case_snapshot


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    app_id: str | None = Field(default=None, max_length=64)
    app_ids: list[str] | None = Field(default=None, max_length=100)
    cluster_id: str | None = Field(default=None, max_length=64)
    node_id: str | None = Field(default=None, max_length=64)
    transfer_id: str | None = Field(default=None, max_length=64)
    relation: Literal["shared_device", "shared_reference"] | None = None
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=50)


class BackendAgentTools:
    parameter_fields = {
        "read_case_snapshot": ("cluster_id", "app_ids", "offset", "limit"),
        "credit_profile": ("app_ids",),
        "get_case_reviews": ("offset", "limit"),
        "cluster_money_flow": ("cluster_id", "app_ids", "offset", "limit"),
        "get_cluster": ("cluster_id",), "get_application": ("app_id",),
        "tech_profile": ("app_ids",), "money_flow": ("app_ids", "offset", "limit"),
        "reports_mentioning": ("offset", "limit"), "account_senders": ("node_id", "offset", "limit"),
        "related_applications": ("app_id", "relation", "offset", "limit"),
        "timeline": ("app_id",), "get_transfer": ("transfer_id",),
    }
    descriptions = {
        "read_case_snapshot": "Read cluster scope, money totals, per-application evidence, timestamped credit/technical observations, victim signals and reports in one bounded snapshot. Use first; no arguments reads full alert scope. Follow next_offset for transfer evidence.",
        "credit_profile": "Read timestamped eKYC observations and loan-scoped DPD at alert cutoff, with source IDs and coverage. Missing/live-loan schedules remain unknown. Arrears or failed eKYC alone do not identify an offender.",
        "get_case_reviews": "Read staff verification of prior Agent results for this alert. Frozen at run start, separate from transaction cutoff; human feedback is not independent transaction proof. Paginate with offset/limit.",
        "cluster_money_flow": "Read cluster-wide money aggregates, per-application summaries, shared recipients and source record IDs at the alert time. No arguments needed for full alert scope; paginate transfer evidence with limit/offset.",
        "get_cluster": "Read the alert snapshot, scoped application IDs and signals. No arguments needed.",
        "get_application": "Read safe application fields; supply app_id from the snapshot.",
        "tech_profile": "Read aggregate technical signals for app_ids, or the snapshot by default.",
        "money_flow": "Read masked transfers up to the alert time for app_ids, or the snapshot by default.",
        "reports_mentioning": "Read report assessments and victim attribution for the snapshot, up to the alert time. No arguments needed.",
        "account_senders": "Read senders up to the alert time for an opaque recipient node_id from money_flow.",
        "related_applications": "Follow a readable app_id to applications sharing a device or reference contact at the alert cutoff. Supply relation=shared_device or shared_reference; source-backed links are leads, not role verdicts. Paginate with offset/limit; the original assessment scope stays fixed.",
        "timeline": "Read event timestamps and types up to the alert time for app_id.",
        "get_transfer": "Read a transfer_id, especially triggering_transfer_id from get_cluster: SIMO, report links, recipient context and amount relative to loan.",
    }

    def __init__(self, store, alert):
        self.store, self.alert = store, {**alert, "context": dict(alert.get("context") or {})}
        self.cutoff = alert["ts"]
        from app import db
        focused = alert.get("transfer_id") or ""
        if focused.startswith("KT") and focused[2:].isdigit() and db.has_table(store.db, "khach_transfers"):
            rows = store.q("SELECT t.loan_id,a.app_id FROM khach_transfers t JOIN apps a ON a.phone=t.phone "
                           "WHERE t.tx_id=? AND t.ts<=?", int(focused[2:]), self.cutoff)
            if rows:
                self.alert["context"]["loan_ids"] = {**self.alert["context"].get("loan_ids", {}), rows[0]["app_id"]: rows[0]["loan_id"]}
        self.ids = [r["app_id"] for r in store.apps(alert["app_ids"])
                    if instant(r["applied_at"]) <= instant(self.cutoff)]
        self.tokens = {}
        self.readable_ids = set(self.ids)
        self.review_snapshot = snapshot_reviews(store, self.alert)

    @property
    def definitions(self):
        result = []
        for name, description in self.descriptions.items():
            schema = Arguments.model_json_schema()
            schema["properties"] = {k: v for k, v in schema["properties"].items() if k in self.parameter_fields[name]}
            if name == "read_case_snapshot":
                schema["properties"]["limit"]["default"] = 20
            if name in {"get_application", "timeline", "account_senders", "get_transfer"}:
                schema["required"] = list(self.parameter_fields[name])
            if name == "related_applications":
                schema["required"] = ["app_id", "relation"]
            result.append({"name": name, "description": description, "parameters": schema})
        return result

    def token(self, value):
        if value not in self.tokens:
            self.tokens[value] = "recipient_" + uuid4().hex
        return self.tokens[value]

    def reports(self):
        return report_views(self)

    def assessment_scope(self, app_id, cluster_id=None):
        return self.ids

    def validate_case(self, case, steps):
        validate_case(self, case, steps)
        protected = protected_victim_ids(self)
        if set(case.members) & protected or any(item.role == "suspected_participant" and item.app_id in protected
                                                for item in case.application_assessments):
            raise ValueError("Victim signals require support or further review; do not classify the borrower as an offender")
        if self.review_snapshot["items"]:
            latest = self.review_snapshot["items"][0]["record_id"]
            observed = {r["record_id"] for step in steps if step.result.get("ok")
                        for r in step.result.get("data", {}).get("staff_reviews", [])}
            if latest not in observed:
                raise ValueError("Read get_case_reviews or get_cluster to consider the latest staff feedback before submitting")

    def call(self, name, arguments):
        try:
            if name not in self.descriptions:
                raise ValueError("Unknown tool")
            if not set(arguments) <= set(self.parameter_fields[name]):
                raise ValueError("Unexpected arguments")
            args = Arguments.model_validate(arguments)
            if args.app_id:
                args.app_id = args.app_id.removeprefix("app:")
            if args.app_ids:
                args.app_ids = [value.removeprefix("app:") for value in args.app_ids]
            if args.cluster_id and args.cluster_id != self.alert["cluster_id"]:
                raise ValueError("Outside snapshot")
            ids = args.app_ids if args.app_ids is not None else self.ids
            if not set(ids) <= self.readable_ids:
                raise ValueError("Outside snapshot")
            if args.app_id and args.app_id not in self.readable_ids:
                raise ValueError("Outside snapshot")
            if name == "read_case_snapshot":
                if len(ids) != len(set(ids)):
                    raise ValueError("Duplicate application scope")
                data = read_case_snapshot(self, ids, limit=arguments.get("limit", 20), offset=args.offset)
            elif name == "credit_profile":
                data = credit_profile(self, ids)
            elif name == "get_case_reviews":
                snapshot = self.review_snapshot
                items = snapshot["items"][args.offset:args.offset + args.limit]
                end = args.offset + len(items)
                data = {"staff_reviews": items, "total": snapshot["total"],
                        "truncated": snapshot["truncated"] or end < len(snapshot["items"]),
                        "next_offset": end if end < len(snapshot["items"]) else None,
                        "review_context": {k: v for k, v in snapshot.items() if k != "items"}}
            elif name == "cluster_money_flow":
                if len(ids) != len(set(ids)):
                    raise ValueError("Duplicate application scope")
                data = cluster_money_flow(self, ids, limit=args.limit, offset=args.offset)
            elif name == "get_cluster":
                data = {"cluster_id": self.alert["cluster_id"], "app_ids": self.ids[:100],
                        "size": len(self.ids), "signals": self.alert["signals"],
                        "alert_kind": self.alert.get("kind"), "alert_id": self.alert["alert_id"],
                        "triggering_transfer_id": self.alert.get("transfer_id"),
                        "as_of": self.cutoff, "truncated": len(self.ids) > 100 or self.alert.get("context",{}).get("scope_truncated",False)}
                data["staff_reviews"] = self.review_snapshot["items"][:10]
                data["review_context"] = {k: v for k, v in self.review_snapshot.items() if k != "items"}
                data["review_context"]["preview_truncated"] = self.review_snapshot["total"] > 10
            elif name == "get_application":
                row = application_at(self, self.store.apps([args.app_id])[0])
                fields = ("app_id", "amount", "applied_at", "ip_type", "sim_age_days", "fill_time_sec",
                          "is_emulator", "is_rooted_or_hooked", "device_first_seen_hours")
                data = {"application": {k: row[k] for k in fields},
                        "loan": {k: row[k] for k in ("loan_id", "loan_record_id", "amount", "disbursed_at")},
                        "victim_self_report_count": sum(r["reporter_is_victim"] and args.app_id in r["reporter_app_ids"]
                                                        for r in self.reports())}
            elif name == "tech_profile":
                data = {"app_ids": ids[:100], **self.store.tech_profile(ids)}
            elif name == "money_flow":
                data = money_flow(self, ids, self.reports(), args.offset, args.limit)
            elif name == "get_transfer":
                transfer = next(t for t in transaction_rows(self, sorted(self.readable_ids)) if t["transfer_id"] == args.transfer_id)
                data = {"transfer": transaction_view(self, transfer, self.reports())}
            elif name == "reports_mentioning":
                reports = self.reports()
                data = {"reports": reports[args.offset:args.offset + args.limit], "total": len(reports),
                        "truncated": args.offset + args.limit < len(reports),
                        "next_offset": args.offset + args.limit if args.offset + args.limit < len(reports) else None,
                        "coverage": "Stored report assessments; annotation_mode identifies simulated annotations."}
            elif name == "account_senders":
                kind, bank, account = next(k for k, v in self.tokens.items() if v == args.node_id)
                rows = account_senders(self,kind,bank,account,args.limit,args.offset)
                discovered = {r["app_id"] for r in rows[:args.limit]}
                self.readable_ids.update(sorted(discovered - self.readable_ids)[:max(0, 100 - len(self.readable_ids))])
                data = {"senders": rows[:args.limit], "app_ids": sorted(discovered),
                        "truncated": len(rows) > args.limit,
                        "next_offset": args.offset + args.limit if len(rows) > args.limit else None,
                        "readable_app_ids": sorted(self.readable_ids)[:100]}
            elif name == "related_applications":
                data = related_applications(self, args.app_id, args.relation, args.offset, args.limit)
            else:
                timeline = self.store.timeline(args.app_id, self.cutoff)
                events = timeline["events"]
                data = {"app_id": args.app_id, "dpd": timeline["dpd"],
                        "events": [{"ts": e["ts"], "type": e["type"]} for e in events[:50]],
                        "truncated": len(events) > 50}
                data["live_transfers"] = [transaction_view(self, t, self.reports()) for t in transaction_rows(self, [args.app_id])
                                          if t.get("source_table") == "khach_transfers"][:50]
            # Recompute protection from complete cutoff data, independent of pagination.
            data["protected_victim_app_ids"] = sorted(protected_victim_ids(self))
            return {"ok": True, "tool": name, "data": {**data, "as_of": self.cutoff}}
        except (ValidationError, ValueError, KeyError, IndexError, StopIteration, TypeError):
            return {"ok": False, "tool": name, "error": {"code": "invalid_snapshot_read"}}
