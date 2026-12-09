"""Append-only, branch-local evidence revisions and independent public obligations."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, replace
from decimal import Decimal, InvalidOperation
import json
from typing import Any

from .models import Evidence, Predicate, PublicEvent, canonical, digest
from .public import PublicTaskView, reject_private


def subset(rows: list, parent: list) -> bool:
    return not (Counter(map(digest, rows)) - Counter(map(digest, parent)))


def filter_rows(rows: list[dict], predicates: tuple[Predicate, ...]) -> list[dict]:
    def match(row: dict, p: Predicate) -> bool:
        value = str(row[p.column])
        if p.operator == "eq":
            return value == p.value
        a, b = Decimal(value), Decimal(p.value)
        if not a.is_finite() or not b.is_finite():
            raise ValueError("Nonfinite predicate")
        return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[p.operator]
    return [r for r in rows if all(match(r, p) for p in predicates)]


def aggregate(rows: list[dict], column: str, group_by: str, semantics: str) -> dict:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[str(row[group_by])].append(row)
    result = {}
    for group, members in grouped.items():
        if semantics == "row_count":
            result[group] = len(members)
            continue
        numbers = [Decimal(str(r[column])) for r in members]
        if any(not n.is_finite() for n in numbers):
            raise ValueError("Nonfinite aggregate")
        result[group] = float(sum(numbers)/len(numbers) if semantics == "mean" else sum(numbers))
    return result


def equal(a: Any, b: Any) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    if type(a) in (int, float) and type(b) in (int, float):
        # Numerical agreement is used only inside a provenance-bound relation.
        return abs(Decimal(str(a))-Decimal(str(b))) <= Decimal("1e-9")
    return a == b


class EvidenceLedger:
    def __init__(self, view: PublicTaskView, *, checkpoint_id: str = "synthetic_cp"):
        self.view = view
        self.checkpoint_id = checkpoint_id
        self._events: tuple[PublicEvent, ...] = ()
        self._revisions: tuple[Evidence, ...] = ()

    @property
    def events(self) -> tuple[PublicEvent, ...]:
        return self._events

    @property
    def history(self) -> tuple[Evidence, ...]:
        return self._revisions

    @property
    def current(self) -> dict[str, Evidence]:
        return {r.evidence_id: r for r in self._revisions}

    @property
    def revision_hash(self) -> str:
        return digest([r.summary() for r in self.history])

    @property
    def step(self) -> int:
        return self.events[-1].step if self.events else 0

    def clone(self) -> EvidenceLedger:
        result = EvidenceLedger(self.view, checkpoint_id=self.checkpoint_id)
        result._events, result._revisions = self._events, self._revisions
        return result

    def _revise(self, old: Evidence, status: str, event: PublicEvent) -> None:
        self._revisions += (replace(old, revision=old.revision+1, status=status,
                                   lock_eligibility="NOT_LOCKABLE", invalidation_ref=event.source_ref),)

    def resolve_records(self, rows: list) -> tuple[Evidence | None, str]:
        available = [e for e in self.current.values() if e.status not in ("ERROR_ONLY", "INVALIDATED", "CONFLICTED", "UNKNOWN")
                     and isinstance(e.payload, list) and e.metric_semantics in ("records", "filtered_records")]
        exact = [e for e in available if digest(rows) == digest(e.payload)]
        candidates = exact or [e for e in available if rows and subset(rows, e.payload)]
        signatures = {(e.data_owner, e.file_version, e.source_scope) for e in candidates}
        if len(signatures) != 1:
            return None, "UNKNOWN_AMBIGUOUS_OR_UNOBSERVED_RECORD_SOURCE"
        return candidates[-1], "EXACT_PUBLIC_DATAFLOW" if exact else "PUBLIC_SUBSET_NOT_COMPLETENESS_PROOF"

    def append(self, event: PublicEvent) -> Evidence:
        args, value = event.arguments, event.result
        # Observation payloads can legitimately have arbitrary dynamic keys;
        # the adapter, not recursive content-key guesses, isolates tool payloads.
        if any(e.event_id == event.event_id for e in self.events):
            raise ValueError("Duplicate public event")
        if self.events and (event.sequence <= self.events[-1].sequence or event.step < self.step):
            raise ValueError("Event order cannot regress")
        if event.sequence < 1 or event.step < 0 or len(event.source_hash) != 64 or not event.source_ref:
            raise ValueError("Missing event source or order")
        if event.tool not in self.view.allowed_operations:
            raise ValueError("Tool outside public contracts")
        parent, relation = None, None
        if isinstance(args.get("records"), list):
            parent, relation = self.resolve_records(args["records"])
        owner = args.get("path", parent.data_owner if parent else "UNKNOWN")
        scope = parent.source_scope if parent else ()
        lineage = (parent.evidence_id,) if parent else ()
        version = event.file_version or (parent.file_version if parent else None)
        semantics, status, check = "UNKNOWN", "TOOL_REPORTED", None
        completeness = parent.selection_completeness if parent and relation == "EXACT_PUBLIC_DATAFLOW" else "UNKNOWN"
        column, group_by, unit = args.get("value_column"), args.get("group_by"), None
        if event.error:
            semantics, status = "error", "ERROR_ONLY"
            completeness = "NOT_APPLICABLE"
        elif event.tool == "read_csv" and isinstance(value, list):
            semantics = "records"
            completeness = "REPORTED_FULL_SOURCE"
        elif event.tool == "read_file" and isinstance(value, str):
            semantics = "file_text"
            completeness = "NOT_APPLICABLE"
        elif event.tool in ("filter_records", "filter_data"):
            p = Predicate(str(args.get("column", "UNKNOWN")), str(args.get("operator", "UNKNOWN")), str(args.get("value", "UNKNOWN")))
            scope = tuple(dict.fromkeys((*scope, p)))
            semantics = "filtered_records"
            if parent is not None:
                try:
                    if equal(filter_rows(args["records"], (p,)), value):
                        status, check = "PUBLIC_RELATION_CHECKED", "filter(input_records, public_predicate) equals output; local only"
                        completeness = ("PUBLIC_TRANSFORM_COMPLETE" if relation == "EXACT_PUBLIC_DATAFLOW"
                            and parent.selection_completeness in ("REPORTED_FULL_SOURCE", "PUBLIC_TRANSFORM_COMPLETE") else "UNKNOWN")
                    else:
                        status, check = "CONFLICTED", "public filter relation contradicted"
                except (KeyError, ValueError, TypeError, InvalidOperation):
                    status = "UNKNOWN"
            elif event.tool == "filter_records":
                status = "UNKNOWN"
        elif event.tool in ("aggregate_records", "aggregate_data"):
            semantics = "row_count" if args.get("operation") == "count" else str(args.get("operation", "UNKNOWN"))
            unit = "units" if column == "units" and semantics == "sum" else None
            if parent is None and event.tool == "aggregate_data":
                candidates = [e for e in self.current.values() if e.data_owner == owner and e.metric_semantics == "records"
                              and e.status not in ("INVALIDATED", "CONFLICTED", "UNKNOWN")]
                if candidates:
                    parent = candidates[-1]
                    lineage, version = (parent.evidence_id,), parent.file_version
                    completeness = parent.selection_completeness
            if parent is not None and (event.tool == "aggregate_data" or relation == "EXACT_PUBLIC_DATAFLOW"):
                try:
                    if semantics not in ("row_count", "sum", "mean"):
                        raise ValueError("Unsupported aggregate")
                    rows = parent.payload if event.tool == "aggregate_data" else args["records"]
                    if equal(aggregate(rows, column, group_by, semantics), value):
                        status, check = "PUBLIC_RELATION_CHECKED", "aggregate on provenance-bound public input equals output; no truth/freshness claim"
                    else:
                        status, check = "CONFLICTED", "public aggregate relation contradicted"
                except (KeyError, ValueError, TypeError, InvalidOperation):
                    status = "UNKNOWN"
        else:
            semantics = "public_tool_output"
        new_status = status
        # Public version changes invalidate the old revision and its descendants.
        # Same-version/no-version contradictions remain unresolved, never locked.
        if not event.error and event.tool in ("read_csv", "read_file"):
            roots = [e for e in self.current.values() if e.data_owner == owner and e.metric_semantics == semantics
                     and e.status not in ("INVALIDATED", "ERROR_ONLY")]
            for old in roots:
                changed_version = bool(version and old.file_version and version != old.file_version)
                conflict = not changed_version and digest(value) != digest(old.payload)
                if changed_version or conflict:
                    status_change = "INVALIDATED" if changed_version else "CONFLICTED"
                    affected = {old.evidence_id}
                    for prior in list(self.current.values()):
                        if prior.evidence_id in affected or affected.intersection(prior.transformation_lineage):
                            affected.add(prior.evidence_id)
                            self._revise(prior, status_change, event)
                    if conflict:
                        new_status = "CONFLICTED"
        columns = tuple(sorted({k for row in value for k in row})) if isinstance(value, list) and all(isinstance(r, dict) for r in value) else ()
        lock = ("VERIFIED_PRESERVE" if new_status == "PUBLIC_RELATION_CHECKED" and check
                and completeness in ("REPORTED_FULL_SOURCE", "PUBLIC_TRANSFORM_COMPLETE")
                and owner != "UNKNOWN" and semantics != "UNKNOWN" else "UNKNOWN" if new_status == "UNKNOWN" else "NOT_LOCKABLE")
        fingerprint = digest(dict(tool=event.tool, args=args, owner=owner, version=version))
        evidence = Evidence(f"E{event.sequence:04d}", 1, event.source_ref, event.source_hash,
                            event.step, event.sequence, owner, version, scope, columns, unit, semantics,
                            column, group_by, lineage, new_status, lock, check, event.step, None,
                            canonical(value), fingerprint, completeness)
        self._revisions += (evidence,)
        self._events += (event,)
        return evidence

    def export(self) -> dict:
        return dict(revision_hash=self.revision_hash, public_view_hash=self.view.view_hash, checkpoint_id=self.checkpoint_id,
                    event_count=len(self.events), current=[e.summary() for e in self.current.values()],
                    revisions=[e.summary() for e in self.history], raw_payloads_exported=False)


def matches(obligation, owner: str, scope: tuple[Predicate, ...], semantics: str,
            column: str | None, group_by: str | None, unit: str | None = None) -> bool:
    return (obligation.completion_criteria == "SYMBOLIC_OPERATION"
            and obligation.required_source == (owner,)
            and set(obligation.required_scope).issubset(scope)
            and obligation.required_semantics == semantics
            and (not obligation.column or obligation.column == column)
            and (not obligation.group_by or obligation.group_by == group_by)
            and (not obligation.unit or obligation.unit == unit))


class ObligationLedger:
    def __init__(self, view: PublicTaskView):
        self.view = view
        self._versions: tuple[dict, ...] = ()

    def snapshot(self, evidence: EvidenceLedger) -> tuple[dict, ...]:
        rows = []
        for obligation in self.view.obligations:
            relevant = [e for e in evidence.current.values() if matches(obligation, e.data_owner, e.source_scope,
                        e.metric_semantics, e.column, e.group_by, e.unit)]
            supported = [e for e in relevant if e.status == "PUBLIC_RELATION_CHECKED" and e.lock_eligibility == "VERIFIED_PRESERVE"]
            status = ("UNKNOWN" if obligation.required_semantics == "UNKNOWN" else
                      "PUBLICLY_SUPPORTED" if supported else
                      "CONFLICTED" if any(e.status == "CONFLICTED" for e in relevant) else
                      "UNKNOWN" if any(e.selection_completeness == "UNKNOWN" or e.status == "UNKNOWN" for e in relevant) else
                      "PARTIALLY_SUPPORTED" if any(e.status == "TOOL_REPORTED" for e in relevant) else "UNRESOLVED")
            rows.append(dict(**asdict(obligation), supporting_evidence_ids=[e.evidence_id for e in supported], status=status,
                             status_scope="local public relation only; not task completion or evaluator outcome"))
        return tuple(json.loads(canonical(rows)))

    def update(self, evidence: EvidenceLedger) -> tuple[dict, ...]:
        rows = self.snapshot(evidence)
        snapshot = dict(evidence_revision_hash=evidence.revision_hash, step=evidence.step, obligations=rows)
        self._versions += (json.loads(canonical(snapshot)),)
        return tuple(json.loads(canonical(rows)))

    @property
    def history(self) -> tuple[dict, ...]:
        return tuple(json.loads(canonical(self._versions)))
