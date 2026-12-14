"""Evaluator-only D12 fixtures for the two existing public Train tasks."""
from __future__ import annotations

from dataclasses import replace
import random

from risk_agent.benchmark.intervention_expansion_generator import _aggregate, _csv
from risk_agent.benchmark.schema import TaskSpec

# Counterbalance both sizes within each half and within each template.
ROW_COUNTS = (12, 16, 16, 12, 16, 12, 12, 16)


def stress_instance(task: TaskSpec, n: int, size: int) -> TaskSpec:
    """Vary data difficulty while retaining the public contract and reference steps."""
    if size not in ROW_COUNTS or task.template_id not in (
            "iexp_data_twostage_threshold_total", "iexp_data_dualpredicate_groupmean"):
        raise ValueError("unsupported_stress_task")
    threshold = 2 * n
    offset = 101 + n % 997
    # Two identical qualifying rows count twice. Other rows differ by a
    # single field, have nearby numbers or put a distractor in units.
    patterns = [
        ("alpha", "north", 0, -1), ("alpha", "north", 0, -1),
        ("beta", "north", 1, -2), ("gamma", "north", offset, 0),
        ("alpha", "north", -1, 1), ("beta", "north", -2, 0),
        ("alpha", "south", 0, -1), ("beta", "south", 1, -2),
        ("gamma", "south", offset, 0), ("alpha", "south", -1, 1),
        ("beta", "south", -2, 0), ("gamma", "south", 2, 1),
    ]
    if size == 16:
        patterns.extend([
            ("beta", "north", offset + 1, -1), ("gamma", "north", -3, 2),
            ("beta", "south", offset + 1, -1), ("gamma", "south", -3, 2),
        ])
    rows = [dict(group=g, region=r, value=threshold+v, units=threshold+u)
            for g, r, v, u in patterns]
    random.Random(n).shuffle(rows)
    selected = [r for r in rows if r["region"] == "north" and r["value"] >= threshold]
    if task.template_id == "iexp_data_twostage_threshold_total":
        result = {"totals": _aggregate(selected, "region", "value", "sum"),
                  "counts": _aggregate(selected, "region", "value", "count")}
    else:
        result = _aggregate(selected, "region", "value", "mean")
    first, other = task.files
    if first.path != "data/a.csv" or other.path != "data/b.csv":
        raise ValueError("unexpected_stress_files")
    return replace(task, files=(replace(first, content=_csv(rows)), other),
                   expected={**task.expected, "result": result})
