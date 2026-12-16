"""Synthetic Sources and response scripts, unreachable from production providers."""
import json
import re
from risk_agent.intervention.offline_provider import OfflineScriptedModel, tool_message
from .fixtures import observed_values, public_context, texts
from .d19_view import view
from .harness import capture_fake_source, scoped


def capture(root,directory,task,contract,fault):
    rule = re.search(r"(value|units) >= (\d+)",task.prompt)
    script = [tool_message("read_csv",{"path":"data/a.csv"},"source-read")]
    def selector(column,operator,value):
        return lambda messages,**kwargs:tool_message("filter_records",dict(records=observed_values(messages,list)[-1],
                column=column,operator=operator,value=value),"source-"+column)
    script.extend([selector("region","eq","north"),selector(rule[1],"gte",rule[2])])
    client = OfflineScriptedModel(script)
    checkpoint = scoped(capture_fake_source,public_view=view)(root=root,directory=directory,task=task,contract=contract,
            client=client,fault_case=fault,fixture_target_step=fault["call_indices"][0]+1)
    if not checkpoint or not client.client.closed:
        raise RuntimeError("missing synthetic fixture")
    return checkpoint


def response(messages, *, force_history=False, **kwargs):
    frame = public_context(messages)
    goal = frame["public_task"]["prompt"]
    split = "totals and counts" in goal
    terms = [dict(column="region",operator="eq",value="north")]
    terms += [dict(column=k,operator="gte",value=v) for k,v in re.findall(r"(value|units) >= (\d+)",goal)]
    steps,keep = [],[]
    if frame["historical_execution_and_credit"] or force_history:
        keep = [e["evidence_id"] for e in frame["evidence"]["current"] if e["status"] != "ERROR_ONLY"]
        parent = keep[-1]
    else:
        parent = "S1"
        steps.append(dict(step_id=parent,operation="read_csv",source="data/a.csv",expected_output_type="array"))
    region = parent
    for term in terms[max(0,len(keep)-1):]:
        steps.append(dict(step_id=f"S{len(steps)+1}",operation="filter_records",depends_on=[parent],
                          predicates=[term],expected_output_type="array"))
        parent = steps[-1]["step_id"]
        if term["column"] == "region":
            region = parent
    for metric in (["sum","row_count"] if split else ["sum"]):
        steps.append(dict(step_id=f"S{len(steps)+1}",operation="aggregate_records",group_by="group",column="value",
                          metric_semantics=metric,depends_on=[region if split and metric=="sum" else parent],
                          expected_output_type="object"))
    n = len(steps)
    proposal = dict(plan_id="fixture",checkpoint_id=frame["evidence"]["checkpoint_id"],
                    public_view_hash=frame["public_view"]["view_hash"],budget_ledger_id=frame["budget"]["ledger_id"],
                    consumed_budget=frame["budget"]["consumed"],preserved_evidence_ids=keep,
                    addressed_obligation_ids=frame["obligation_ids"],steps=steps,
                    budget_estimate=dict(joint_tokens=0,model_requests=0,tool_attempts=n,agent_steps=n,wall_seconds=n))
    return tool_message("epr_candidate_plan",dict(candidate=proposal),"fixture-candidate")


def answer(messages,**kwargs):
    text = next(t for t in texts(messages) if t.startswith("PUBLIC EXECUTION OBSERVATIONS\n"))
    frame = json.loads(text.split("\n",1)[1])
    results = {}
    metrics = {}
    for op in frame["operations"]:
        results[op["call_id"]] = results[op["result_ref"]] if "result_ref" in op else op.get("result")
        if not op["error"] and op["tool"] == "aggregate_records":
            metrics[op["arguments"]["operation"]] = results[op["call_id"]]
    value = dict(totals=metrics["sum"],counts=metrics["count"]) if "count" in metrics else metrics["sum"]
    return tool_message("final_answer",dict(answer=value),"fixture-final")


def baseline(goal):
    script = [tool_message("read_csv",{"path":"data/a.csv"},"baseline-read")]
    def selector(column,operator,value):
        return lambda messages,**kwargs:tool_message("filter_records",dict(records=observed_values(messages,list)[-1],
                column=column,operator=operator,value=value),"baseline-"+column)
    def metric(operation):
        return lambda messages,**kwargs:tool_message("aggregate_records",dict(records=observed_values(messages,list)[-1],
                group_by="group",value_column="value",operation=operation),"baseline-"+operation)
    script.append(selector("region","eq","north"))
    split = "totals and counts" in goal
    if split:
        script.append(metric("sum"))
    for term, value in re.findall(r"(value|units) >= (\d+)",goal):
        script.append(selector(term,"gte",value))
    script.append(metric("count" if split else "sum"))
    def finish(messages,**kwargs):
        outputs = observed_values(messages,dict)
        answer = dict(totals=outputs[-2],counts=outputs[-1]) if split else outputs[-1]
        return tool_message("final_answer",dict(answer=answer),"baseline-final")
    return OfflineScriptedModel([*script,finish])
