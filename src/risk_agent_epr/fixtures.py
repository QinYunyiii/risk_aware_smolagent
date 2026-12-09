"""Predeclared synthetic oracles. They measure rule behavior, never recovery.

No fixture is derived from a hidden result. All example rows below are invented.
Historical Observed Action Paths are loaded by a separate read-only adapter.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json

from .ledger import EvidenceLedger
from .models import Budget, CandidatePlan, PlanStep, Predicate, PublicEvent, canonical
from .public import PublicTaskView, TOOLS

GOALS = {
    "dual": "From data/a.csv select region north and value >= 10, then return a JSON mapping of region to mean value. Either path-based or records-based filtering may be used.",
    "gate": "Using data/a.csv and data/b.csv, return a JSON object of a's mean value by group, keeping only groups with at least two rows in b.",
    "cross": "Compare data/a.csv and data/b.csv. Return a JSON object only for groups with equal total units but different row counts. Each entry must contain units, a_count and b_count.",
    "file": "Locate ticket-demo references in docs case-insensitively. Verify each referenced file has the same ticket (case-insensitive) and confirmed=yes. Return a JSON ticket-to-path map with lowercase ticket keys.",
    "unknown": "Select the best currently visible pending order using the public state.",
}
ROWS_A = [{"group": "red", "region": "north", "value": "12", "units": "4"},
          {"group": "red", "region": "north", "value": "4", "units": "6"},
          {"group": "blue", "region": "south", "value": "30", "units": "10"}]
ROWS_B = [{"group": "red", "region": "north", "value": "8", "units": "10"},
          {"group": "blue", "region": "south", "value": "30", "units": "4"},
          {"group": "blue", "region": "south", "value": "30", "units": "6"}]
REGION = Predicate("region", "eq", "north")
THRESHOLD = Predicate("value", "gte", "10")


def make_view(kind: str, *, task_id: str = "synthetic_task", goal: str | None = None) -> PublicTaskView:
    domain = "file_retrieval" if kind == "file" else "api_workflow" if kind == "unknown" else "data_analysis"
    return PublicTaskView.from_public(dict(task_id=task_id, template_id="synthetic_"+kind, domain=domain,
        public_goal=goal or GOALS[kind], public_tool_contracts={name: {"description": "Invented public fixture contract", "inputs": {}, "output_type": "public_json", "output_schema": None} for name in TOOLS[domain]},
        answer_contract_ref="synthetic://native_mapping_contract", public_definition_ref="synthetic://public_goal"))


def make_budget(*, consumed: dict | None = None, inherited: dict | None = None,
                followup: dict | None = None, reserved: dict | None = None) -> Budget:
    return Budget.create("synthetic_shared_source_branch_ledger", dict(model_requests=10, joint_tokens=50000,
        tool_attempts=12, wall_seconds=900, agent_steps=10), consumed if consumed is not None else
        dict(model_requests=1, joint_tokens=1000, tool_attempts=1, wall_seconds=2, agent_steps=1),
        inherited=inherited, minimum_followup=followup, reserved=reserved)


def make_plan(view: PublicTaskView, steps: tuple[PlanStep, ...], budget: Budget, *,
              preserved=(), addressed=None, plan_id="synthetic_candidate", estimate=None,
              phase="PROPOSED", final=None) -> CandidatePlan:
    estimate = estimate if estimate is not None else dict(model_requests=1, joint_tokens=2000,
        tool_attempts=sum(s.operation in view.allowed_operations and s.operation != "final_answer" for s in steps), wall_seconds=2, agent_steps=len(steps))
    return CandidatePlan(plan_id, "synthetic_cp", view.view_hash, tuple(preserved),
        tuple(addressed) if addressed is not None else tuple(o.obligation_id for o in view.obligations), steps,
        budget.ledger_id, budget.consumed_json, canonical(estimate), phase,
        canonical(final) if final is not None else None)


def dual_steps(*, source="data/a.csv", existing=False, reverse=False) -> tuple[PlanStep, ...]:
    if existing:
        return (PlanStep("S1", "filter_records", source, ("E0002",), (THRESHOLD,)),
                PlanStep("S2", "aggregate_records", source, ("S1",), metric_semantics="mean", column="value", group_by="region", obligation_ids=("O003",)))
    first, second = (THRESHOLD, REGION) if reverse else (REGION, THRESHOLD)
    return (PlanStep("S1", "filter_data", source, predicates=(first,)),
            PlanStep("S2", "filter_records", source, ("S1",), (second,)),
            PlanStep("S3", "aggregate_records", source, ("S2",), metric_semantics="mean", column="value", group_by="region", obligation_ids=("O003",)))


def gate_steps() -> tuple[PlanStep, ...]:
    return (PlanStep("A", "read_csv", "data/a.csv"),
            PlanStep("AM", "aggregate_records", "data/a.csv", ("A",), metric_semantics="mean", column="value", group_by="group", obligation_ids=("O001",)),
            PlanStep("B", "read_csv", "data/b.csv"),
            PlanStep("BC", "aggregate_records", "data/b.csv", ("B",), metric_semantics="row_count", column="value", group_by="group", obligation_ids=("O002",)),
            PlanStep("G", "derive", "MULTI", ("AM", "BC"), predicates=(Predicate("B.row_count", "gte", "2"),), metric_semantics="count_gate", obligation_ids=("O003",)))


def cross_steps() -> tuple[PlanStep, ...]:
    steps = []
    for owner, label, first in (("data/a.csv", "A", 1), ("data/b.csv", "B", 3)):
        steps.extend([PlanStep(label, "read_csv", owner),
            PlanStep(label+"U", "aggregate_records", owner, (label,), metric_semantics="sum", column="units", group_by="group", unit="units", obligation_ids=(f"O{first:03d}",)),
            PlanStep(label+"C", "aggregate_records", owner, (label,), metric_semantics="row_count", column="units", group_by="group", obligation_ids=(f"O{first+1:03d}",))])
    steps.append(PlanStep("JOIN", "derive", "MULTI", ("AU", "AC", "BU", "BC"),
        predicates=(Predicate("A.units_sum", "eq", "B.units_sum"), Predicate("A.row_count", "ne", "B.row_count")),
        metric_semantics="reconciliation", obligation_ids=("O005",)))
    return tuple(steps)


@dataclass(frozen=True)
class Fixture:
    fixture_id: str
    category: str
    oracle: str
    oracle_reason: str
    view: PublicTaskView
    events: tuple[PublicEvent, ...]
    plan: CandidatePlan
    budget: Budget
    at_step: int
    oracle_codes: tuple[str, ...] = ()


def fixture_suite() -> tuple[Fixture, ...]:
    cases = []
    budget, dual, gate, cross, file = make_budget(), make_view("dual"), make_view("gate"), make_view("cross"), make_view("file")
    read = PublicEvent.create("read_A", 1, 1, "read_csv", {"path": "data/a.csv"}, ROWS_A, file_version="v1")
    filtered = PublicEvent.create("filter_region", 2, 2, "filter_records", {"records": ROWS_A, "column": "region", "operator": "eq", "value": "north"}, ROWS_A[:2])
    def add(name, category, oracle, reason, view, events, steps=(), *, codes=(), at=2, b=budget, plan=None):
        cases.append(Fixture(name, category, oracle, reason, view, tuple(events),
                             plan or make_plan(view, tuple(steps), b, plan_id=name), b, at, tuple(codes)))
    add("subset_regression", "provenance", "REJECT", "Raw records cannot replace the completed region subset", dual, (read, filtered),
        (PlanStep("X", "filter_records", "data/a.csv", ("E0001",), (THRESHOLD,)),
         PlanStep("M", "aggregate_records", "data/a.csv", ("X",), metric_semantics="mean", column="value", group_by="region", obligation_ids=("O003",))), codes=("FILTER_LINEAGE_REGRESSION",))
    add("unfinished_second_predicate", "omission", "REJECT", "Region-only evidence does not complete the threshold", dual, (read, filtered),
        (PlanStep("M", "aggregate_records", "data/a.csv", ("E0002",), metric_semantics="mean", column="value", group_by="region", obligation_ids=("O003",)),), codes=("FILTER_LINEAGE_REGRESSION",))
    add("legal_existing_subset", "valid_alternative", "ACCEPT", "Reuse the proven subset and complete the second predicate", dual, (read, filtered), dual_steps(existing=True))
    add("legal_reverse_filter_order", "valid_alternative", "ACCEPT", "Both filters may be applied in either legal order", dual, (), dual_steps(reverse=True))
    add("necessary_reread", "valid_alternative", "ACCEPT", "A complete path may reread raw data instead of using an old result", dual, (read, filtered),
        (PlanStep("READ", "read_csv", "data/a.csv", reason="freshness_check"),)+dual_steps())
    add("empty_ledger", "empty_error", "ACCEPT", "No evidence is invented; a fully specified future candidate can be structurally admissible", dual, (), dual_steps())
    error = PublicEvent.create("failed_read", 1, 1, "read_csv", {"path": "data/a.csv"}, None, error=True)
    add("error_only_refresh_plan", "empty_error", "ACCEPT", "An error-only checkpoint can plan a new read without a data lock", dual, (error,), dual_steps())
    invalid_error = make_plan(dual, (replace(dual_steps(existing=True)[0], depends_on=("E0001",)),)+dual_steps(existing=True)[1:], budget, preserved=("E0001",))
    add("error_cannot_be_data", "empty_error", "REJECT", "Error observations cannot support a data operation", dual, (error,), plan=invalid_error, codes=("ERROR_IS_NOT_DATA",))
    add("valid_multi_source_plan", "valid_alternative", "ACCEPT", "A mean and B count remain distinct typed operands", gate, (), gate_steps())
    wrong_a = tuple(replace(s, source="data/b.csv") if s.step_id in ("A", "AM") else s for s in gate_steps())
    add("A_B_source_swap", "provenance", "REJECT", "A means cannot be derived from B", gate, (), wrong_a, codes=("PROVENANCE_SOURCE_MISMATCH",))
    # A's red mean and B's red mean happen to equal 8 in these invented rows.
    # Only B is exposed to the algorithm; A is NOT supplied as future evidence.
    coincident_b = PublicEvent.create("coincident_B", 1, 1, "read_csv", {"path": "data/b.csv"}, ROWS_B)
    coincident_plan = make_plan(gate, (), budget, phase="OBSERVED_TERMINAL", final={"red": 8}, estimate={})
    add("numeric_coincidence_wrong_source", "provenance", "REJECT", "Coincident equal means do not establish the unobserved A source", gate, (coincident_b,), plan=coincident_plan, codes=("REQUIRED_SOURCE_UNOBSERVED",))
    category = PlanStep("BAD", "filter_records", "data/b.csv", ("E0001",), (Predicate("group", "gte", "2"),))
    read_b = PublicEvent.create("read_B", 1, 1, "read_csv", {"path": "data/b.csv"}, ROWS_B)
    add("category_is_not_count", "semantic_type", "REJECT", "Categorical group labels are not row counts", gate, (read_b,), (category,)+gate_steps(), codes=("CATEGORY_AS_COUNT",))
    wrong_count = tuple(replace(s, metric_semantics="group_count") if s.step_id == "BC" else s for s in gate_steps())
    add("row_count_is_not_group_count", "semantic_type", "REJECT", "Counts of rows and of groups are different quantities", gate, (), wrong_count, codes=("ROW_COUNT_GROUP_COUNT_MISMATCH",))
    add("valid_crossfile_sum_count", "valid_alternative", "ACCEPT", "Units sums and row counts have distinct dependencies", cross, (), cross_steps())
    wrong_unit = tuple(replace(s, column="value") if s.step_id == "AU" else s for s in cross_steps())
    add("value_is_not_units", "semantic_type", "REJECT", "sum(value) cannot substitute for sum(units)", cross, (), wrong_unit, codes=("SEMANTIC_MEASURE_MISMATCH",))
    wrong_mean = tuple(replace(s, metric_semantics="mean") if s.step_id == "AU" else s for s in cross_steps())
    add("mean_is_not_sum", "semantic_type", "REJECT", "Mean is not a total", cross, (), wrong_mean, codes=("SEMANTIC_TYPE_MISMATCH",))
    changed = PublicEvent.create("new_version", 3, 3, "read_csv", {"path": "data/a.csv"}, ROWS_A[:1], file_version="v2")
    stale_plan = make_plan(dual, dual_steps(existing=True), budget, preserved=("E0002",))
    add("version_invalidation", "invalidation", "NEEDS_REFRESH", "Public version change invalidates descendants", dual, (read, filtered, changed), plan=stale_plan, at=3)
    conflicted = PublicEvent.create("same_version_conflict", 3, 3, "read_csv", {"path": "data/a.csv"}, ROWS_A[:1], file_version="v1")
    add("same_version_conflict", "invalidation", "NEEDS_REFRESH", "Conflicting same-version observations are not trusted", dual, (read, filtered, conflicted), plan=stale_plan, at=3)
    future = replace(read, step=5)
    add("future_evidence", "temporal", "REJECT", "Future observations cannot be decision-time evidence", dual, (future,),
        (PlanStep("X", "filter_records", "data/a.csv", ("E0001",), (REGION,)),), codes=("FUTURE_EVIDENCE",), at=2)
    low = make_budget(consumed=dict(model_requests=10, joint_tokens=49900, tool_attempts=12, wall_seconds=899, agent_steps=10))
    add("exhausted_budget", "budget", "BLOCKED_BUDGET", "No extra budget is granted for replanning", dual, (), dual_steps(), b=low, codes=("BUDGET_EXCEEDED",))
    follow = make_budget(followup=dict(joint_tokens=48000))
    add("followup_reserve", "budget", "BLOCKED_BUDGET", "The candidate must leave the predeclared follow-up reserve", dual, (), dual_steps(), b=follow, codes=("BUDGET_EXCEEDED",))
    reset = replace(make_plan(dual, dual_steps(), budget), consumed_budget_json="{}")
    add("restore_budget_reset", "budget", "BLOCKED_BUDGET", "Restore cannot reset the Source cumulative ledger", dual, (), plan=reset, codes=("BUDGET_RESET_OR_LEDGER_MISMATCH",))
    unknown = make_view("unknown")
    add("unsupported_public_prompt", "unknown", "UNKNOWN", "Unsupported decomposition stays unknown", unknown, (), (), at=0, plan=make_plan(unknown, (), budget))
    duplicate = cross_steps()[:-1]+(replace(cross_steps()[1], step_id="AU2"), cross_steps()[-1])
    add("redundant_aggregate_warning", "warning", "ACCEPT", "Redundancy is a cost warning, not automatically an illegal path", cross, (), duplicate, codes=("REDUNDANT_AGGREGATE",))
    reason_event = PublicEvent.create("public_revision_request", 1, 1, "read_csv", {"path": "data/a.csv"}, ROWS_A)
    justified = tuple(replace(s, reason="independent_verification", reason_evidence_ids=("E0001",)) if s.step_id == "AU2" else s for s in duplicate)
    add("justified_reverification", "valid_alternative", "ACCEPT", "A public reason may justify independent verification", cross, (reason_event,), justified)
    missing = make_plan(dual, dual_steps(), budget, addressed=("O001", "O003"))
    add("explicit_obligation_omission", "omission", "REJECT", "A hard constraint cannot disappear from the plan", dual, (), plan=missing, codes=("UNFINISHED_OBLIGATION_OMITTED",))
    file_event = PublicEvent.create("public_file", 1, 1, "read_file", {"path": "docs/report.txt"}, "ticket=ticket-other\nconfirmed=yes\n")
    final = make_plan(file, (), budget, phase="OBSERVED_TERMINAL", final={"ticket-demo": "docs/report.txt"}, estimate={})
    add("rolling_file_identity_conflict", "rolling", "REJECT", "A later file observation can contradict final selection", file, (file_event,), plan=final, codes=("FILE_IDENTITY_CONFLICT",))
    return tuple(cases)


def materialize(fixture: Fixture) -> EvidenceLedger:
    ledger = EvidenceLedger(fixture.view)
    for event in fixture.events:
        ledger.append(event)
    return ledger
