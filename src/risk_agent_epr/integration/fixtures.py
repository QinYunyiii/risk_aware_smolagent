"""Fake-only providers and runtime perturbations. No evaluator answers are read."""
from __future__ import annotations

import copy
from dataclasses import replace
import json

from risk_agent.benchmark.intervention_expansion_generator import _data
from risk_agent.benchmark.schema import TaskSpec, Domain, DataSplit
from risk_agent.collection.answer_contracts import AnswerContracts, PublicAnswerTask
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.offline_provider import OfflineScriptedModel, tool_message
from risk_agent_epr.models import digest


def fixture_task(root, kind="data_dualpredicate_groupmean", n=17, task_id="d10c_synthetic_task"):
    # This is task/evaluator construction, deliberately outside the planner.
    goal, files, references, answer = _data(kind, n)
    task = TaskSpec(task_id=task_id, template_id="iexp_"+kind, instance_id=task_id, domain=Domain.DATA_ANALYSIS,
        seed=20261209, prompt=goal+" Return only the requested native JSON result; preserve strings and booleans.", files=files,
        inventory=(), orders=(), reference_steps=references,
        expected={"result": answer, "expansion_verifier_version": 1, "expansion_state": {"orders": [], "inventory": [], "committed_writes": 0}},
        dataset_role="day7_catalog", split=DataSplit.TRAIN)
    registry = AnswerContracts(root)
    registry.document["task_bindings"][task.task_id] = task.template_id
    registry.digest = canonical_hash(registry.document)
    public = PublicAnswerTask(task.task_id, task.template_id, task.domain.value, task.prompt)
    return task, registry.bind(public)


def texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from texts(v)
    elif isinstance(value, dict):
        for v in value.values():
            yield from texts(v)
    elif hasattr(value, "content"):
        yield from texts(value.content)


def public_context(messages):
    for text in reversed(list(texts(messages))):
        if "PUBLIC EPR CONTEXT\n" in text:
            return json.loads(text.split("PUBLIC EPR CONTEXT\n", 1)[1])
    raise ValueError("fake_planner_received_no_public_context")


def fake_candidate(messages, variant="valid"):
    ctx = public_context(messages)
    obligations = ctx["obligations"]
    filters = next(o["required_scope"] for o in obligations if len(o["required_scope"]) == 2)
    source = next(o["required_source"][0] for o in obligations if o["required_source"])
    evidence = next((e["evidence_id"] for e in ctx["evidence"]["current"] if e["metric_semantics"] == "records" and e["status"] == "TOOL_REPORTED"), None)
    steps = []
    if variant == "reread" or evidence is None:
        steps.append(dict(step_id="READ", operation="read_csv", source=source, reason="freshness_check"))
        evidence = "READ"
    order = list(reversed(filters)) if variant == "reverse" else filters
    for i, p in enumerate(order):
        name = "F"+str(i+1)
        path = variant == "alternative" and i == 0
        steps.append(dict(step_id=name, operation="filter_data" if path else "filter_records", source=source,
            depends_on=[] if path else [evidence], predicates=[p], expected_output_type="array"))
        evidence = name
    quantities = [o for o in obligations if o["required_semantics"] in ("mean", "sum", "row_count")]
    for i, o in enumerate(quantities):
        steps.append(dict(step_id="A"+str(i+1), operation="aggregate_records", source=source,
            depends_on=[evidence], metric_semantics=o["required_semantics"], column=o["column"] or "value",
            group_by=o["group_by"], obligation_ids=[o["obligation_id"]], expected_output_type="object"))
    if variant == "missing_evidence":
        steps[0]["depends_on"] = ["E9999"]
    if variant == "future":
        steps[0]["depends_on"] = ["FUTURE_OBSERVATION"]
    if variant == "source_swap":
        steps[-1]["source"] = "data/b.csv"
    if variant == "semantic":
        steps[-1]["metric_semantics"] = "sum" if steps[-1]["metric_semantics"] == "mean" else "mean"
    if variant == "row_count":
        steps[-1]["metric_semantics"] = "row_count"
    if variant == "wrong_value_column":
        steps[-1]["column"] = "units"
    if variant == "wrong_group_key":
        steps[-1]["group_by"] = "value"
    if variant == "unknown_tool":
        steps[0]["operation"] = "shell"
    if variant == "bad_arguments":
        steps[0]["predicates"].append(copy.deepcopy(filters[1]))
    if variant == "unknown":
        steps.append(dict(step_id="UNPROVEN", operation="read_csv", source="UNKNOWN"))
    candidate = dict(plan_id="fake_epr_plan", checkpoint_id=ctx["evidence"]["checkpoint_id"],
        public_view_hash=ctx["public_view"]["view_hash"], preserved_evidence_ids=[],
        addressed_obligation_ids=[o["obligation_id"] for o in obligations], steps=steps,
        budget_ledger_id=ctx["budget"]["ledger_id"], consumed_budget=ctx["budget"]["consumed"],
        budget_estimate=dict(model_requests=0, joint_tokens=0, tool_attempts=len(steps), agent_steps=len(steps), wall_seconds=len(steps)))
    if variant == "omission":
        candidate["addressed_obligation_ids"].pop(1)
    if variant == "underestimate":
        candidate["budget_estimate"]["tool_attempts"] = 0
    if variant == "stale":
        candidate["preserved_evidence_ids"] = ["E0001"]
    return tool_message("epr_candidate_plan", {"candidate": candidate}, "fake-plan-response")


def final_from_observations(messages, bad=False):
    if bad:
        return tool_message("final_answer", {"answer": "{\"north\": 999}"}, "fake-final")
    # Decode only the Agent's public tool-observation wrappers, never TaskSpec.
    values = []
    for text in texts(messages):
        if text.startswith("Observation:"):
            try:
                value = json.loads(text.split("Observation:", 1)[1].strip())
            except (ValueError, IndexError):
                continue
            if isinstance(value, dict):
                values.append(value)
    if not values:
        # ToolCallingAgent 1.26 writes the output directly after the call ID.
        for message in messages:
            role = message.get("role") if isinstance(message, dict) else message.role
            content = message.get("content") if isinstance(message, dict) else message.content
            if getattr(role, "value", role) == "tool-response":
                for text in texts(content):
                    for start in [text.find("{")]:
                        if start >= 0:
                            try:
                                value = json.loads(text[start:])
                            except ValueError:
                                continue
                            if isinstance(value, dict):
                                values.append(value)
    if not values:
        raise ValueError("fake_final_has_no_public_aggregate_observation")
    # The original task remains visible after independent candidate planning.
    goal = next(t for t in texts(messages) if t.startswith("New task:"))
    answer = {"totals": values[-2], "counts": values[-1]} if "totals and counts" in goal else values[-1]
    return tool_message("final_answer", {"answer": answer}, "fake-final")


def epr_client(variant="valid", bad_final=False):
    return OfflineScriptedModel([lambda messages, **kwargs: fake_candidate(messages, variant),
        lambda messages, **kwargs: final_from_observations(messages, bad_final)])


def observed_values(messages, kind):
    result = []
    for message in messages:
        role = message.get("role") if isinstance(message, dict) else message.role
        content = message.get("content") if isinstance(message, dict) else message.content
        if getattr(role, "value", role) != "tool-response":
            continue
        for text in texts(content):
            starts = [text.find("[") if kind is list else text.find("{")]
            for start in starts:
                if start >= 0:
                    try:
                        value = json.loads(text[start:])
                    except ValueError:
                        continue
                    if isinstance(value, kind):
                        result.append(value)
    return result


def ordinary_client(public_goal: str, *, initial_read=False):
    import re
    match = re.search(r"value >= ([0-9.]+)", public_goal)
    if not match:
        raise ValueError("unsupported_ordinary_fake_goal")
    threshold = match[1]
    script = []
    if initial_read:
        script.append(tool_message("read_csv", {"path": "data/a.csv"}, "ordinary-read"))
    script.append(lambda messages, **kwargs: tool_message("filter_records", dict(records=observed_values(messages, list)[-1], column="region", operator="eq", value="north"), "ordinary-region"))
    script.append(lambda messages, **kwargs: tool_message("filter_records", dict(records=observed_values(messages, list)[-1], column="value", operator="gte", value=threshold), "ordinary-value"))
    total = "totals and counts" in public_goal
    script.append(lambda messages, **kwargs: tool_message("aggregate_records", dict(records=observed_values(messages, list)[-1], group_by="region", value_column="value", operation="sum" if total else "mean"), "ordinary-aggregate"))
    if total:
        script.append(lambda messages, **kwargs: tool_message("aggregate_records", dict(records=observed_values(messages, list)[-1], group_by="region", value_column="value", operation="count"), "ordinary-count"))
    def finish(messages, **kwargs):
        values = observed_values(messages, dict)
        answer = {"totals": values[-2], "counts": values[-1]} if total else values[-1]
        return tool_message("final_answer", {"answer": answer}, "ordinary-final")
    script.append(finish)
    return OfflineScriptedModel(script)


class MockToolRuntime:
    """Instance-local result perturbation before the existing monitor records it."""
    def __init__(self, alter):
        self.alter = alter
        self.calls = 0

    def install(self, agent, runtime):
        registry = next(t.registry for t in agent.tools.values() if hasattr(t, "registry"))
        original = registry.execute
        def execute(domain, name, arguments):
            result = original(domain, name, arguments)
            self.calls += 1
            return self.alter(name, arguments, result, self.calls)
        registry.execute = execute


class FakeClock:
    def __init__(self):
        self.now = 0.0
    def __call__(self):
        return self.now
    def advance(self, seconds):
        self.now += seconds
