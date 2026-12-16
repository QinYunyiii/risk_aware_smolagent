"""Post-seal comparison. Only independent aggregate order, ID and time can vary."""
from __future__ import annotations

import json
from pathlib import Path
from risk_agent_epr.models import canonical, digest
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.contracts import require, sha


def normalized(plan: dict) -> dict:
    return {**{k:v for k,v in plan.items() if k not in ("plan_id", "budget_estimate")},
            "budget_estimate": {k:v for k,v in plan["budget_estimate"].items() if k != "wall_seconds"}}


def graph(plan: dict) -> list:
    steps = plan["steps"]
    filters = [s for s in steps if s["operation"] == "filter_records"]
    aggregates = [s for s in steps if s["operation"] == "aggregate_records"]
    if (not filters or not aggregates or steps != filters + aggregates or
            any(s["depends_on"] != [filters[-1]["step_id"]] for s in aggregates)):
        raise ValueError("not a D18 parallel aggregate graph")
    return filters + sorted(({k:v for k,v in s.items() if k != "step_id"} for s in aggregates), key=canonical)


def compare(directory: Path, generated: dict, result: dict) -> dict:
    first = read(directory / "accounting.json")["providers"][2]["wire"][0]
    call, = first["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"]
    original = json.loads(call["function"]["arguments"])["candidate"]
    row = dict(original_hash=digest(original))
    if "plan" not in generated:
        return row
    proposed = generated["plan"]
    row.update(exact=proposed == original, normalized=normalized(proposed) == normalized(original),
               ordered_steps=proposed["steps"] == original["steps"])
    if result["valid"]:
        row["semantic"] = dict(normalized(proposed), steps=graph(proposed)) == dict(
            normalized(original), steps=graph(original))
    if result["executed"]:
        tools = (directory / "collection/EPR/tools.jsonl").read_text().splitlines()
        row["same_execution"] = result["operations"] == [digest([r["tool_name"], r["tool_arguments"], r["tool_result"]])
                                                         for r in map(json.loads, tools)]
        row["same_answer"] = result["answer_hash"] == read(directory / "collection/EPR_result.json")["final_answer_hash"]
    return row


def compare_sealed(folder: Path, cases: dict[int, Path]) -> list[dict]:
    seal = read(folder / "execution_seal.json")
    expected = {f"{i:02d}_{g}" for i in cases for g in ("G1", "G2")}
    require(set(seal["results"]) == expected and sha(folder/"plans.json") == seal["plans_sha256"],
            "d19_incomplete_diagnostic_seal")
    plans = read(folder/"plans.json")
    require(set(plans) == expected, "d19_incomplete_plans")
    for key in expected:
        require(sha(folder/key/"result.json") == seal["results"][key], "d19_result_changed")
    rows = []
    for key in sorted(expected):
        slot, group = key.split("_")
        record = read(folder/key/"result.json")
        require(record["input_hash"] == plans[key]["input_sha256"], "d19_mixed_plan")
        comparison = compare(cases[int(slot)], plans[key], record)
        rows.append(dict(slot=int(slot), group=group, comparison=comparison, **record))
    return rows
