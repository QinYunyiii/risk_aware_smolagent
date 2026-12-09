"""Deterministic symbolic candidate checks. Never repairs or executes a plan."""
from __future__ import annotations

from dataclasses import dataclass
import json
import math

from .ledger import EvidenceLedger, ObligationLedger, matches
from .models import Budget, CandidatePlan, Issue, PlanStep, Predicate, ValidationResult, digest
from .public import PublicTaskView
from .relations import final_relation


@dataclass(frozen=True)
class Node:
    source: str
    scope: tuple[Predicate, ...]
    semantics: str
    column: str | None
    group_by: str | None
    unit: str | None
    ancestors: tuple[str, ...]
    obligation_ids: tuple[str, ...] = ()


def validate(view: PublicTaskView, ledger: EvidenceLedger, plan: CandidatePlan, budget: Budget,
             *, at_step: int, obligations: ObligationLedger | None = None) -> ValidationResult:
    issues: list[Issue] = []
    covered: set[str] = set()
    current = ledger.current
    specs = {o.obligation_id: o for o in view.obligations}
    future = [e for e in current.values() if e.available_at_step > at_step]
    if future:
        return ValidationResult("REJECT", (Issue("FUTURE_EVIDENCE", "Ledger contains future observations; reject before examining their payloads",
            affected_evidence_ids=tuple(e.evidence_id for e in future), source_refs=tuple(e.source_event_ref for e in future)),), (), ledger.revision_hash)
    if plan.phase not in ("PROPOSED", "OBSERVED_IN_PROGRESS", "OBSERVED_TERMINAL"):
        raise ValueError("Unknown candidate phase")
    def add(code, text, *, step=None, evidence=(), obligation=(), unknown=None, warning=False):
        issues.append(Issue(code, text, tuple(evidence), tuple(obligation), (step.step_id,) if step else (),
                            tuple(current[e].source_event_ref for e in evidence if e in current) or (view.public_definition_ref,),
                            unknown, "WARNING" if warning else "ERROR"))
    if ledger.view.view_hash != view.view_hash or plan.public_view_hash != view.view_hash:
        add("PUBLIC_VIEW_MISMATCH", "Candidate and evidence must use the same public task definition")
    if plan.checkpoint_id != ledger.checkpoint_id:
        add("CHECKPOINT_ID_MISMATCH", "Evidence and candidate belong to different checkpoints")
    if plan.phase == "PROPOSED" and view.extraction_status == "UNKNOWN":
        add("UNKNOWN_PUBLIC_GOAL", "Cannot assert coverage for an unsupported public goal", unknown="UNKNOWN")
    if plan.budget_ledger_id != budget.ledger_id or plan.consumed_budget_json != budget.consumed_json:
        add("BUDGET_RESET_OR_LEDGER_MISMATCH", "Plan must inherit the exact cumulative budget ledger")
    consumed, inherited, estimate, followup = map(json.loads, (budget.consumed_json, budget.inherited_consumed_json,
                                                              plan.budget_estimate_json, budget.minimum_followup_json))
    if any(consumed.get(k, 0) < v for k, v in inherited.items()):
        add("BUDGET_RESET_OR_LEDGER_MISMATCH", "Consumed budget decreased below the inherited Source floor")
    if (not isinstance(estimate, dict) or any(k not in budget.remaining or type(v) not in (int, float)
            or not math.isfinite(v) or v < 0 for k, v in estimate.items())):
        add("INVALID_BUDGET_ESTIMATE", "Budget estimate has missing/invalid dimensions")
    elif plan.phase == "PROPOSED" and set(estimate) != set(budget.remaining):
        add("INVALID_BUDGET_ESTIMATE", "A proposed plan must estimate every tracked budget dimension")
    else:
        for dimension, remaining in budget.remaining.items():
            if estimate.get(dimension, 0)+followup.get(dimension, 0) > remaining:
                add("BUDGET_EXCEEDED", f"Candidate plus follow-up reserve exceeds remaining {dimension}")
        if plan.phase == "PROPOSED":
            tools = sum(s.operation in view.allowed_operations and s.operation != "final_answer" for s in plan.steps)
            if estimate.get("tool_attempts", 0) < tools:
                add("BUDGET_UNDERESTIMATED", "Estimate is below the candidate's explicit tool attempts")
    for obligation_id in plan.addressed_obligation_ids:
        if obligation_id not in specs:
            add("UNKNOWN_OBLIGATION_REFERENCE", "Candidate invents a task obligation", obligation=(obligation_id,))
    nodes: dict[str, Node] = {}
    allowed_evidence = set(plan.preserved_evidence_ids)
    data_references = {d for step in plan.steps for d in step.depends_on if d.startswith("E")}
    for step in plan.steps:
        allowed_evidence.update(d for d in step.depends_on if d.startswith("E"))
        allowed_evidence.update(step.reason_evidence_ids)
    for eid in allowed_evidence:
        evidence = current.get(eid)
        if not evidence:
            add("EVIDENCE_NOT_FOUND", "Evidence reference does not exist", evidence=(eid,))
            continue
        if evidence.available_at_step > at_step:
            add("FUTURE_EVIDENCE", "Evidence was not observable at this decision time", evidence=(eid,))
            continue
        if evidence.status in ("INVALIDATED", "CONFLICTED"):
            add("STALE_OR_CONFLICTED_EVIDENCE", "Public change/conflict requires refreshing the evidence", evidence=(eid,), unknown="NEEDS_REFRESH")
            # Keep the historical type/scope for structural diagnosis only.
            # NEEDS_REFRESH still forbids admission; no payload becomes trusted.
        if evidence.status == "ERROR_ONLY":
            if eid in data_references:
                add("ERROR_IS_NOT_DATA", "An error record cannot support a successful data operation", evidence=(eid,))
            continue
        if evidence.status == "UNKNOWN" or evidence.data_owner == "UNKNOWN":
            add("UNKNOWN_EVIDENCE_PROVENANCE", "Evidence provenance or relation is unresolved", evidence=(eid,), unknown="UNKNOWN")
        if evidence.selection_completeness == "UNKNOWN":
            add("UNKNOWN_SELECTION_COMPLETENESS", "An arbitrary subset is not a complete task population without a public selection proof", evidence=(eid,), unknown="UNKNOWN")
        supported_ids = tuple(o.obligation_id for o in specs.values() if matches(o, evidence.data_owner,
                              evidence.source_scope, evidence.metric_semantics, evidence.column,
                              evidence.group_by, evidence.unit))
        nodes[eid] = Node(evidence.data_owner, evidence.source_scope, evidence.metric_semantics,
                          evidence.column, evidence.group_by, evidence.unit, (eid,), supported_ids)
    for eid in plan.preserved_evidence_ids:
        evidence = current.get(eid)
        if not evidence:
            continue
        if evidence.lock_eligibility != "VERIFIED_PRESERVE":
            # Preserving a raw observation is allowed. Claiming a data lock is
            # represented by a PUBLICLY_SUPPORTED obligation, never this list.
            continue
        for o in specs.values():
            if matches(o, evidence.data_owner, evidence.source_scope, evidence.metric_semantics,
                       evidence.column, evidence.group_by, evidence.unit):
                covered.add(o.obligation_id)
    seen = set(nodes)
    fingerprints: dict[str, str] = {}
    for step in plan.steps:
        if step.step_id in seen:
            add("DUPLICATE_STEP_ID", "Dependency identities must be unique", step=step)
            continue
        seen.add(step.step_id)
        dependencies = [nodes[d] for d in step.depends_on if d in nodes]
        unresolved = [d for d in step.depends_on if d not in nodes]
        if unresolved:
            stale = all(d in current and current[d].status in ("INVALIDATED", "CONFLICTED") for d in unresolved)
            add("DEPENDENCY_UNAVAILABLE", "Dependencies must exist and precede the consumer", step=step,
                evidence=tuple(d for d in unresolved if d.startswith("E")), unknown="NEEDS_REFRESH" if stale else None)
        if step.operation not in view.allowed_operations and step.operation not in ("derive", "select", "revalidate"):
            add("OPERATION_NOT_ALLOWED", "Operation is outside the public tool/derivation contract", step=step)
        public_output_types = {"read_csv": "array", "filter_records": "array", "filter_data": "array",
                               "aggregate_records": "object", "aggregate_data": "object", "read_file": "string",
                               "list_files": "array", "search_paths": "array", "search_files": "array"}
        declared_type = public_output_types.get(step.operation)
        if declared_type and step.expected_output_type not in ("UNKNOWN", declared_type):
            add("PUBLIC_TOOL_OUTPUT_TYPE_MISMATCH", "Expected output type contradicts the public tool semantics", step=step)
        if step.operation in ("filter_records", "aggregate_records") and not step.depends_on:
            add("UNBOUND_RECORD_INPUT", "Records-based operations need a public evidence or earlier-step input", step=step,
                unknown="UNKNOWN" if plan.phase != "PROPOSED" else None)
        if step.operation in ("read_csv", "read_file", "filter_data", "aggregate_data"):
            source, scope = step.source, ()
        else:
            owners = {d.source for d in dependencies}
            source = next(iter(owners)) if len(owners) == 1 else "MULTI" if owners else step.source
            scope = tuple(p for p in dependencies[0].scope if all(p in d.scope for d in dependencies)) if dependencies else ()
            if source not in ("MULTI", "UNKNOWN") and step.source not in (source, "UNKNOWN"):
                add("PROVENANCE_SOURCE_MISMATCH", "Declared source disagrees with dependency provenance", step=step)
        if step.input_payload_hash and step.depends_on:
            public_inputs = [current[d] for d in step.depends_on if d in current]
            if public_inputs and all(digest(e.payload) != step.input_payload_hash for e in public_inputs):
                add("INPUT_PAYLOAD_LINEAGE_MISMATCH", "Recorded arguments do not equal the referenced input evidence", step=step,
                    evidence=tuple(e.evidence_id for e in public_inputs))
        if step.reason == "public_subset_selection_not_recorded":
            add("UNKNOWN_UNRECORDED_SUBSET", "The observed rows are a subset of a known source, but no selection/completeness proof was recorded", step=step, unknown="UNKNOWN")
        if step.reason == "requires_current_version" and any(current[e].file_version is None for e in step.depends_on if e in current):
            add("FRESHNESS_UNVERIFIABLE", "The requested current-version proof is unavailable; do not lock the old snapshot", step=step, unknown="NEEDS_REFRESH")
        if step.operation in ("filter_data", "filter_records"):
            scope = tuple(dict.fromkeys((*scope, *step.predicates)))
            semantics = "filtered_records"
            for predicate in step.predicates:
                if predicate.column in ("group", "region", "category", "identifier") and predicate.operator != "eq":
                    add("CATEGORY_AS_COUNT", "A categorical identifier cannot be used as a numeric count", step=step)
                if predicate.operator not in ("eq", "gt", "gte", "lt", "lte"):
                    add("UNKNOWN_PREDICATE_OPERATOR", "Unsupported predicate", step=step, unknown="UNKNOWN")
        elif step.operation in ("read_csv", "read_file"):
            semantics = "records" if step.operation == "read_csv" else "file_text"
        else:
            semantics = step.metric_semantics
            if step.predicates and step.operation not in ("derive", "select"):
                add("UNAPPLIED_PREDICATE", "Aggregate annotation cannot silently apply a missing filter", step=step)
        if source == "UNKNOWN" and step.operation not in ("list_files", "search_paths", "search_files", "final_answer"):
            add("UNKNOWN_STEP_PROVENANCE", "No unique public provenance for this operation", step=step, unknown="UNKNOWN")
        required_measures = {o.column for o in specs.values() if o.required_source == (source,)
                             and o.required_semantics == semantics and o.column}
        if semantics in ("sum", "mean") and required_measures and step.column not in required_measures:
            add("SEMANTIC_MEASURE_MISMATCH", "Measure column differs from the public quantity requested", step=step)
        if semantics == "group_count" and any(o.required_source == (source,) and o.required_semantics == "row_count" for o in specs.values()):
            add("ROW_COUNT_GROUP_COUNT_MISMATCH", "Number of groups cannot replace number of rows per group", step=step)
        if step.operation in ("aggregate_records", "aggregate_data") and step.column in ("group", "region", "category", "identifier"):
            add("CATEGORY_AS_MEASURE", "The public aggregate tool requires a numeric value column, including for its count operation", step=step)
        if step.unit and step.column == "value" and step.unit == "units":
            add("UNIT_COLUMN_MISMATCH", "value data cannot be relabelled as units", step=step)
        ancestors = tuple(dict.fromkeys(a for d in dependencies for a in d.ancestors))
        local_covered = []
        for oid, obligation in specs.items():
            if matches(obligation, source, scope, semantics, step.column, step.group_by, step.unit):
                covered.add(oid)
                local_covered.append(oid)
            elif (obligation.completion_criteria == "FINAL_PUBLIC_RELATION" and step.operation in ("derive", "select")
                  and semantics == obligation.required_semantics):
                dependency_obligations = {oid for d in dependencies for oid in d.obligation_ids}
                dependency_owners = {d.source for d in dependencies}
                predicate_matches = set(step.predicates) == set(obligation.required_scope)
                if not predicate_matches:
                    add("RELATIONAL_PREDICATE_CHANGED", "Relational selection must preserve the exact public count/quantity condition", step=step, obligation=(oid,))
                if set(obligation.dependencies) <= dependency_obligations and set(obligation.required_source) <= dependency_owners and predicate_matches:
                    covered.add(oid)
                    local_covered.append(oid)
                else:
                    add("RELATIONAL_DEPENDENCY_MISSING", "Relational subgoal requires all typed source operands", step=step, obligation=(oid,))
        for oid in step.obligation_ids:
            if oid not in local_covered and oid in specs:
                o = specs[oid]
                code = ("PROVENANCE_SOURCE_MISMATCH" if source not in o.required_source and source != "MULTI" else
                        "FILTER_LINEAGE_REGRESSION" if not set(o.required_scope) <= set(scope) else "SEMANTIC_TYPE_MISMATCH")
                add(code, "Candidate's claimed subgoal is not supported by its actual typed lineage", step=step, obligation=(oid,))
        node = Node(source, scope, semantics, step.column, step.group_by, step.unit, ancestors, tuple(local_covered))
        nodes[step.step_id] = node
        signature = digest([source, scope, semantics, step.column, step.group_by, step.unit]) if not scope else digest([
            source, [(p.column, p.operator, p.value) for p in scope], semantics, step.column, step.group_by, step.unit])
        if semantics in ("sum", "mean", "row_count") and signature in fingerprints:
            valid_reason = (step.reason in ("freshness_check", "conflict_resolution", "independent_verification")
                            and any(e in current and current[e].available_at_step <= at_step and current[e].data_owner == source for e in step.reason_evidence_ids))
            if not valid_reason:
                add("REDUNDANT_AGGREGATE", "Repeated aggregate adds no new public scope or version; cost warning, not proof of task failure", step=step, warning=True)
        fingerprints[signature] = step.step_id
    if plan.phase == "PROPOSED":
        for oid, obligation in specs.items():
            if obligation.required_semantics == "UNKNOWN":
                continue
            if oid not in plan.addressed_obligation_ids:
                add("UNFINISHED_OBLIGATION_OMITTED", "Hard public task constraint was omitted", obligation=(oid,))
            elif oid not in covered and obligation.required_semantics != "UNKNOWN":
                add("OBLIGATION_NOT_COVERED", "Claimed coverage has no matching source/scope/type operation", obligation=(oid,))
        if obligations:
            if obligations.view.view_hash != view.view_hash:
                add("PUBLIC_VIEW_MISMATCH", "Obligations belong to another task")
            for row in obligations.snapshot(ledger):
                if row["status"] == "PUBLICLY_SUPPORTED" and row["obligation_id"] not in covered:
                    add("COMPLETED_CONSTRAINT_DROPPED", "A completed local constraint needs preservation or a valid replacement", obligation=(row["obligation_id"],))
    if plan.final_output_json is not None:
        issues.extend(final_relation(view, ledger, json.loads(plan.final_output_json)))
    if plan.phase == "OBSERVED_TERMINAL" and plan.final_output_json is None:
        add("UNKNOWN_NO_FINAL_OUTPUT", "No observed terminal task output", unknown="UNKNOWN")
    errors = [i for i in issues if i.severity == "ERROR"]
    decision = ("BLOCKED_BUDGET" if any(i.violation_code.startswith("BUDGET_") or i.violation_code == "INVALID_BUDGET_ESTIMATE" for i in errors) else
                "REJECT" if any(i.uncertainty is None for i in errors) else
                "NEEDS_REFRESH" if any(i.uncertainty == "NEEDS_REFRESH" for i in errors) else
                "UNKNOWN" if errors else "ACCEPT")
    return ValidationResult(decision, tuple(issues), tuple(sorted(covered)), ledger.revision_hash)
