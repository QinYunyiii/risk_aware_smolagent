"""G2 finite public CSV grammar. No template IDs, task specifications or EPR parsers."""
from __future__ import annotations

from decimal import Decimal
import re


def interpret(goal: str) -> tuple[str, list[dict], list[str], str]:
    text = goal.removesuffix(" Return only the requested native JSON result; preserve strings and booleans.")
    mean = re.fullmatch(r"From ([\w/]+\.csv) select (.+), then return a JSON mapping of (\w+) to mean value\. "
                        r"Either path-based or records-based filtering may be used\.", text)
    total = re.fullmatch(r"In ([\w/]+\.csv) keep (.+)\. Return JSON with totals and counts, each indexed by "
                         r"(\w+)\. Both predicates are required\.", text)
    if not (mean or total):
        raise ValueError("unsupported public grammar")
    source, selection, group = (mean or total).groups()
    if source.startswith("/"):
        raise ValueError("invalid public source")
    predicates = []
    for term in re.split(r" (?i:and) ", selection):
        category = re.fullmatch(r"region (\w+)", term)
        numeric = re.fullmatch(r"value >= (\d+(?:\.\d+)?)", term)
        if category:
            predicates.append(dict(column="region", operator="eq", value=category[1]))
        elif numeric:
            predicates.append(dict(column="value", operator="gte", value=numeric[1]))
        else:
            raise ValueError("unsupported public predicate")
    if len(predicates) != 2 or {p["column"] for p in predicates} != {"value", "region"}:
        raise ValueError("ambiguous selection")
    return source, predicates, (["mean"] if mean else ["sum", "row_count"]), group


def compile_plan(packet: dict) -> dict:
    if set(packet) != {"goal", "events", "tools"}:
        raise ValueError("unexpected G2 input")
    source, predicates, metrics, group = interpret(packet["goal"])
    if not {"read_csv", "filter_records", "aggregate_records"} <= set(packet["tools"]):
        raise ValueError("public tool unavailable")
    prefix = []
    rows = None
    version = None
    for index, event in enumerate(packet["events"], 1):
        if (set(event) != {"sequence", "evidence_id", "tool", "arguments", "result", "error", "file_version"}
                or event["sequence"] != index or event["evidence_id"] in prefix):
            raise ValueError("invalid public event")
        if event["error"]:
            if index != len(packet["events"]) or event["result"] is not None:
                raise ValueError("unexpected error boundary")
            continue
        args = event["arguments"]
        if event["tool"] == "read_csv" and args == {"path": source} and rows is None:
            rows, version = event["result"], event["file_version"]
            if not isinstance(rows, list) or not all({group, "value", "region"} <= set(r) for r in rows):
                raise ValueError("unsupported public rows")
        elif event["tool"] == "filter_records" and rows is not None and len(prefix) <= len(predicates):
            p = predicates[len(prefix)-1]
            if args != dict(records=rows, **p) or event["file_version"] not in (None, version):
                raise ValueError("inconsistent public chain")
            if p["operator"] == "eq":
                rows = [r for r in rows if r[p["column"]] == p["value"]]
            else:
                rows = [r for r in rows if Decimal(r[p["column"]]) >= Decimal(p["value"])]
            if rows != event["result"]:
                raise ValueError("incorrect public selection")
        else:
            raise ValueError("unproved public dependency")
        prefix.append(event["evidence_id"])
    if not prefix:
        raise ValueError("no observed full read")
    operations = []
    parent = prefix[-1]
    for p in predicates[len(prefix)-1:]:
        step = f"S{1+len(operations)}"
        operations.append(dict(step_id=step, operation="filter_records", depends_on=[parent],
                               predicates=[p], expected_output_type="array"))
        parent = step
    # In this grammar 'totals' refers to the numeric value in the selection.
    for metric in metrics:
        operations.append(dict(step_id=f"S{1+len(operations)}", operation="aggregate_records",
                               metric_semantics=metric, group_by=group, column="value",
                               depends_on=[parent], expected_output_type="object"))
    return dict(preserved_evidence_ids=prefix, steps=operations,
                addressed_obligation_ids=[f"O{i+1:03d}" for i in range(len(predicates)+len(metrics))])
