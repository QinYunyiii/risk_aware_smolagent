"""G1 compiles the already-public positional declaration. No goal parser or model."""
from __future__ import annotations


def compile_plan(packet: dict) -> dict:
    if set(packet) != {"plan_constraints", "available", "tools"}:
        raise ValueError("unexpected G1 input")
    rules = packet["plan_constraints"]
    if set(rules) != {"first_input", "remaining_predicates", "aggregate_input", "metrics", "column",
                      "group_by", "step_count", "preserved_evidence_ids", "addressed_obligation_ids"}:
        raise ValueError("invalid constraint fields")
    prefix, metrics = rules["preserved_evidence_ids"], rules["metrics"]
    predicates = rules["remaining_predicates"]
    n = rules["step_count"]
    if not ({"filter_records", "aggregate_records"} <= set(packet["tools"])
            and prefix and len(prefix) == len(set(prefix)) and set(prefix) <= set(packet["available"])
            and rules["first_input"] == prefix[-1] and predicates
            and sorted(metrics) in (["mean"], ["row_count", "sum"])
            and rules["aggregate_input"] == f"S{len(predicates)}"
            and type(n) is int and n == len(predicates) + len(metrics) <= 5):
        raise ValueError("inconsistent D18 constraints")
    steps = []
    parent = rules["first_input"]
    for i, predicate in enumerate(predicates, 1):
        steps.append(dict(step_id=f"S{i}", depends_on=[parent], operation="filter_records",
                          predicates=[predicate], expected_output_type="array"))
        parent = steps[-1]["step_id"]
    for metric in metrics:
        steps.append(dict(step_id=f"S{len(steps)+1}", depends_on=[rules["aggregate_input"]],
                          operation="aggregate_records", column=rules["column"], group_by=rules["group_by"],
                          metric_semantics=metric, expected_output_type="object"))
    return dict(steps=steps, preserved_evidence_ids=prefix, addressed_obligation_ids=rules["addressed_obligation_ids"])
