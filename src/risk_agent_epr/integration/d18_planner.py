"""D18 positional constraints for the public two-filter, single-population pilot."""
from __future__ import annotations

from dataclasses import dataclass
import json

from risk_agent_epr.models import canonical
from .budget import MAX_CONTROLLED_TOOLS
from .c7_planner import C7PlanGenerator
from .context import PublicContext
from .d16_planner import D16PlanGenerator, TABLE, projected_context
from .planner import PlanGenerator
from .recorder import CandidateFailure

PROMPT = """Submit exactly one epr_candidate_plan call with a native candidate object. No prose or repair.
Copy checkpoint_id, view_hash as public_view_hash, ledger_id as budget_ledger_id and consumed as
consumed_budget exactly. Supply a plan_id. Copy preserved_evidence_ids and addressed_obligation_ids
from plan_constraints. Never read again. Never include source or obligation_ids in a step.
Use step_id S1, S2, ... in order. Each depends_on is a ONE-element array, starting with first_input.
For each remaining_predicates item in order, emit filter_records with predicates [that item],
expected_output_type "array". Each later filter depends on the preceding step.
For EACH metric exactly once emit aggregate_records with metric_semantics, column, group_by,
expected_output_type "object". ALL aggregates depend directly on the SAME last filter (aggregate_input).
No other step fields. Set budget_estimate.agent_steps and tool_attempts BOTH to step_count.
Set joint_tokens and model_requests to 0 and wall_seconds positive. Final answer is separate.
""" + TABLE


@dataclass(frozen=True)
class _Request:
    original: PublicContext
    planning_json: str

    @property
    def hashes(self) -> dict:
        return self.original.hashes


def _constraints(context: PublicContext, prefix: list[str]) -> dict:
    # D16 has checked source identity, completeness, versions, rows and predicate lineage.
    if not prefix:
        raise CandidateFailure("REJECT", "d18_no_verified_public_input")
    obligations = context.body["obligations"]
    filters = [o for o in obligations if o["required_semantics"] == "filtered_records"]
    goals = [o for o in obligations if o["required_semantics"] != "filtered_records"]
    metrics = [o["required_semantics"] for o in goals]
    if (len(filters) != 2 or sorted(metrics) not in (["mean"], ["row_count", "sum"])
            or not {"filter_records", "aggregate_records"} <= set(context.view.allowed_operations)):
        raise CandidateFailure("REJECT", "d18_unsupported_obligations")
    scope = goals[0]["required_scope"]
    measure, = [o for o in goals if o["required_semantics"] != "row_count"]
    if (len(scope) != len(filters) or not measure["column"] or not measure["group_by"]
            or any(o["required_source"] != measure["required_source"] for o in obligations)
            or any(o["required_scope"] != scope[:i] for i, o in enumerate(filters, 1))
            or any(o["required_scope"] != scope or o["group_by"] != measure["group_by"]
                   or o["column"] not in (None, measure["column"]) for o in goals)):
        raise CandidateFailure("REJECT", "d18_ambiguous_population")
    # One read followed by zero or more proven filters. An off-scope filter is never credited.
    remaining = scope[len(prefix)-1:]
    count = len(remaining) + len(metrics)
    if not remaining or count > MAX_CONTROLLED_TOOLS:
        raise CandidateFailure("REJECT", "d18_unsupported_depth")
    return dict(preserved_evidence_ids=prefix, first_input=prefix[-1], remaining_predicates=remaining,
                aggregate_input=f"S{len(remaining)}", metrics=metrics, column=measure["column"],
                group_by=measure["group_by"], step_count=count,
                addressed_obligation_ids=[o["obligation_id"] for o in obligations])


def prepare_context(context: PublicContext, recorder=None) -> _Request:
    frame = json.loads(projected_context(context, recorder).planning_json)
    frame["plan_constraints"] = _constraints(context, frame["reusable_prefix"])
    return _Request(context, canonical(frame))


def _position(index: int, parent: str, operation: str, output: str, **rules) -> dict:
    props = dict(step_id={"const": f"S{index}"}, operation={"const": operation},
                 depends_on={"const": [parent]}, expected_output_type={"const": output}, **rules)
    return dict(type="object", required=list(props), properties=props, additionalProperties=False)


class D18PlanGenerator(D16PlanGenerator):
    prompt = PROMPT

    def bound_schema(self, context: PublicContext | _Request) -> dict:
        request = context if isinstance(context, _Request) else prepare_context(context)
        rules = json.loads(request.planning_json)["plan_constraints"]
        schema = C7PlanGenerator.bound_schema(self, request.original)
        fields = schema["properties"]
        for name in ("preserved_evidence_ids", "addressed_obligation_ids"):
            fields[name] = {"const": rules[name]}
        positions = []
        for i, predicate in enumerate(rules["remaining_predicates"], 1):
            parent = rules["first_input"] if i == 1 else f"S{i-1}"
            positions.append(_position(i, parent, "filter_records", "array", predicates={"const": [predicate]}))
        coverage = []
        for metric in rules["metrics"]:
            positions.append(_position(len(positions)+1, rules["aggregate_input"], "aggregate_records", "object",
                column={"const": rules["column"]}, group_by={"const": rules["group_by"]},
                metric_semantics={"enum": rules["metrics"]}))
            coverage.append(dict(contains=dict(required=["metric_semantics"],
                properties={"metric_semantics": {"const": metric}}), minContains=1, maxContains=1))
        n = rules["step_count"]
        fields["steps"] = dict(type="array", minItems=n, maxItems=n, prefixItems=positions,
                               items=False, allOf=coverage)
        for name in ("tool_attempts", "agent_steps"):
            fields["budget_estimate"]["properties"][name] = {"const": n}
        return schema

    def check_candidate(self, raw: dict, schema: dict) -> None:
        """Validate the untouched response even when the backend ignores JSON Schema keywords."""
        fields = schema["properties"]
        if (not set(schema["required"]) <= raw.keys() <= fields.keys()
                or raw.get("phase", "PROPOSED") != "PROPOSED"):
            raise ValueError("d18_candidate_fields")
        for name in ("preserved_evidence_ids", "addressed_obligation_ids"):
            if raw[name] != fields[name]["const"]:
                raise ValueError("d18_binding:" + name)
        positions = fields["steps"]["prefixItems"]
        steps = raw["steps"]
        if not isinstance(steps, list) or len(steps) != len(positions):
            raise ValueError("d18_step_count")
        metrics = []
        for i, (step, position) in enumerate(zip(steps, positions, strict=True)):
            rules = position["properties"]
            if not isinstance(step, dict) or step.keys() != rules.keys():
                raise ValueError(f"steps[{i}].fields")
            for name, rule in rules.items():
                if "const" in rule and canonical(step[name]) != canonical(rule["const"]):
                    raise ValueError(f"steps[{i}].{name}")
            if "metric_semantics" in rules:
                metrics.append(step["metric_semantics"])
        if (not all(isinstance(metric, str) for metric in metrics)
                or sorted(metrics) != sorted(positions[-1]["properties"]["metric_semantics"]["enum"])):
            raise ValueError("d18_metric_coverage")
        # Reuse strict C7 identity, typed operations and actual-length budget checks.
        local = {**fields, "steps": {"items": {"oneOf": positions}}}
        C7PlanGenerator.check_candidate(self, raw, {"properties": local})

    def generate(self, *, context, recorder, **kwargs):
        return PlanGenerator.generate(self, context=prepare_context(context, recorder), recorder=recorder, **kwargs)
