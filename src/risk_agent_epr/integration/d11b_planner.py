"""Bind variable controlled-step costs and reject repeated aggregates before dispatch."""
from __future__ import annotations

from .c10_planner import C10PlanGenerator


COUNTERS = ("tool_attempts", "agent_steps")


class D11BPlanGenerator(C10PlanGenerator):
    bind_minimum = True
    prompt = C10PlanGenerator.prompt + """
Use the shortest complete plan. Do not pad steps to the maximum. Never repeat an aggregate on
the same input, measure and grouping. For a full read, two filters and one metric, emit four steps
and set BOTH budget_estimate counters to 4. With two metrics that is five steps and both are 5.
Count your actual steps before submitting. Do not copy the counters from consumed_budget."""

    def bound_schema(self, context) -> dict:
        schema = super().bound_schema(context)
        fields = schema["properties"]
        steps = fields["steps"]
        low, high = steps["minItems"], steps["maxItems"]
        if low == high:
            # C8/C9 already require the exact length and each distinct metric.
            return schema
        estimate = fields["budget_estimate"]["properties"]
        for name in COUNTERS:
            estimate[name].update(minimum=low, description="Exact length of steps, excluding planning and final answer.")
        schema["oneOf"] = [
            {"properties": {
                "steps": {"minItems": n, "maxItems": n},
                "budget_estimate": {"properties": {name: {"const": n} for name in COUNTERS}},
            }} for n in range(low, high + 1)
        ]
        # A raised lower bound proves one population, no reusable evidence and
        # distinct unresolved metrics. Do not assume this for general inputs.
        metrics = steps["items"]["properties"]["metric_semantics"]["enum"]
        if low > 1 and len(metrics) == 1:
            steps.update(contains={"required": ["metric_semantics"]}, minContains=1, maxContains=1)
        return schema

    def check_candidate(self, raw: dict, schema: dict) -> None:
        super().check_candidate(raw, schema)
        # Strict step variants have already checked source vs. one records ID.
        # Step IDs and dictionary key order do not distinguish aggregations.
        seen = set()
        for step in raw["steps"]:
            if step["operation"] not in ("aggregate_data", "aggregate_records"):
                continue
            key = (step["operation"], step.get("source"), tuple(step.get("depends_on", ())),
                   step["metric_semantics"], step["column"], step["group_by"])
            if key in seen:
                raise ValueError("candidate_duplicate_aggregate")
            seen.add(key)
        rules = schema["properties"]["steps"]
        if "maxContains" in rules and not rules["minContains"] <= len(seen) <= rules["maxContains"]:
            raise ValueError("candidate_metric_coverage")
