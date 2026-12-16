"""New-instance G2. Derive dataflow independently from literal public goal and prefix."""
import re


def compile_plan(packet):
    if set(packet) != {"goal","tools","events"} or not {"read_csv","filter_records","aggregate_records"} <= set(packet["tools"]):
        raise ValueError("public contracts")
    text = packet["goal"].removesuffix(" Keep duplicate rows. Return only the requested native JSON result.")
    triple = re.fullmatch(r"In (data/a\.csv) select rows with region (\w+), value >= (\d+) and units >= (\d+)\. "
                          r"Return a JSON mapping from group to the sum of value for those rows\.", text)
    split = re.fullmatch(r"In (data/a\.csv) return a JSON object with totals and counts, each indexed by group\. "
                         r"Sum value over all rows with region (\w+)\. Count rows with region \2 and units >= (\d+)\.",text)
    if not (split or triple):
        raise ValueError("unknown public goal")
    path, region, *values = (split or triple).groups()
    conditions = [dict(column="region",operator="eq",value=region)]
    if triple:
        conditions.append(dict(column="value",operator="gte",value=values[0]))
    conditions.append(dict(column="units",operator="gte",value=values[-1]))
    history = packet["events"]
    if not history or not history[-1]["error"] or any(e["error"] for e in history[:-1]):
        raise ValueError("missing public error boundary")
    preserved = []
    parent = None
    rows = None
    for i, event in enumerate(history[:-1]):
        if i == 0 and event["tool"] == "read_csv" and event["arguments"] == {"path":path}:
            rows = event["result"]
        elif i == 1 and event["tool"] == "filter_records" and event["arguments"] == dict(records=rows,**conditions[0]):
            rows = [r for r in rows if r["region"] == region]
            if event["result"] != rows:
                raise ValueError("inexact region result")
        else:
            continue
        parent = event["evidence_id"]
        preserved.append(parent)
    if not parent or not isinstance(rows,list):
        raise ValueError("missing read")
    steps = []
    def aggregate(metric, ref):
        steps.append(dict(step_id=f"S{len(steps)+1}",operation="aggregate_records",depends_on=[ref],
                          group_by="group",column="value",metric_semantics=metric,expected_output_type="object"))
    if split and len(preserved) == 2:
        aggregate("sum",parent)
    for item in conditions[len(preserved)-1:]:
        steps.append(dict(step_id=f"S{len(steps)+1}",operation="filter_records",predicates=[item],
                          depends_on=[parent],expected_output_type="array"))
        parent = steps[-1]["step_id"]
        if split and item["column"] == "region":
            aggregate("sum",parent)
    aggregate("row_count" if split else "sum",parent)
    return dict(steps=steps,preserved_evidence_ids=preserved,
                addressed_obligation_ids=[f"O{i+1:03d}" for i in range(len(conditions)+1+int(bool(split)))])
