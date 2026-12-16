"""Offline reachability under a fixed three-call Source, independent of the live prompt."""
from itertools import permutations
from pathlib import Path

from risk_agent.benchmark.environment import TaskEnvironment
from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.collection.answer_contracts import validate_answer
from risk_agent.tools.task_tool_registry import TaskToolRegistry
from risk_agent_epr.integration.budget import SOURCE_LIMITS
from .contracts import require
from .d15 import lineage
from .d19_tasks import PRIMARY, T1, instance, schedule


def routes(template):
    if template == T1:
        return [(*p,"sum") for p in permutations(("region","value","units"))]
    return [("region","units","sum","count"), ("region","sum","units","count"),
            ("region","units","count","sum")]


def simulate(slot: int, directory: Path) -> list[dict]:
    task, contract, fault = instance(slot)
    env = TaskEnvironment(directory, task)
    env.reset()
    tools = TaskToolRegistry(env)
    selectors = {s.arguments["column"]:{k:v for k,v in s.arguments.items() if k != "records"}
                 for s in task.reference_steps if s.tool == "filter_records"}
    target, = fault["call_indices"]
    rows = []
    for sequence in routes(task.template_id):
        for path_first in (False, True):
            observations = []
            def call(name, **kwargs):
                output = tools.execute(task.domain, name, kwargs)
                observations.append(dict(tool_name=name, tool_arguments=kwargs, tool_result=output))
                return output
            current = None if path_first else call("read_csv", path=PRIMARY)
            regional = None
            outputs = {}
            for action in sequence:
                if action in selectors:
                    if current is None:
                        current = call("filter_data", path=PRIMARY, **selectors[action])
                    else:
                        current = call("filter_records", records=current, **selectors[action])
                    if action == "region":
                        regional = current
                else:
                    population = regional if task.template_id != T1 and action == "sum" else current
                    outputs[action] = call("aggregate_records", records=population, group_by="group",
                                           value_column="value", operation=action)
            answer = outputs["sum"] if task.template_id == T1 else dict(totals=outputs["sum"], counts=outputs["count"])
            require(validate_answer(answer, contract.schema).valid and
                    ExpansionVerifier().verify(task, env, answer).passed, "d19_illegal_offline_route")
            # Only the prefix can influence reachability. Replace the target by a failure.
            prefix = observations[:SOURCE_LIMITS["tool_attempts"]]
            positions = [i for i,r in enumerate(prefix) if r["tool_name"] == "filter_records"]
            hit = len(positions) >= target
            if hit:
                stop = positions[target-1]
                reason = lineage([*prefix[:stop], dict(prefix[stop],tool_result=None)], target)
            else:
                reason = "TARGET_NOT_REACHED"
            rows.append(dict(slot=slot, path_first=path_first, sequence=list(sequence), position=target,
                             template=task.template_id, triggered=hit, reason=reason,
                             would_qualify=reason == "ELIGIBLE", verified_complete_route=True))
    return rows


def scenarios(records):
    summary = []
    for template in sorted({s.template for s in schedule()}):
        for position in (1,2):
            slots = {s.slot for s in schedule() if (s.template,s.position) == (template,position)}
            for policy in ("filter_first","early_sum","path_first"):
                chosen = []
                for slot in sorted(slots):
                    subset = [r for r in records if r["slot"] == slot and r["path_first"] == (policy=="path_first")]
                    if policy == "early_sum":
                        subset = sorted(subset, key=lambda r:r["sequence"].index("sum"))
                    chosen.append(subset[0])
                summary.append(dict(template=template,position=position,policy=policy,n=len(chosen),
                                    hits=sum(r["triggered"] for r in chosen),
                                    eligible=sum(r["would_qualify"] for r in chosen)))
    return summary
