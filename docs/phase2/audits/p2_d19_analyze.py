"""Local readback of a sealed D19 run. G1/G2 have exclusive, model-free output paths."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import product
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/"src"), str(ROOT/"scripts")]
from run_p2_d10c5_offline_tests import offline_guard
from risk_agent.intervention.model_backed_schema import CheckpointInput
from risk_agent_epr.integration.controller import frozen_binding
from risk_agent_epr.integration.d19_diagnostics import seal
from risk_agent_epr.integration.d19_new_diagnostics import paired as diagnose
from risk_agent_epr.integration.d19_view import view
from risk_agent_epr.integration.harness import scoped
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.contracts import D19, checkpoint_slot, require, sha
from risk_agent_epr.live.d19_reporting import CODES, ARMS, native
from risk_agent_epr.live.d19_statistics import coverage, flow, paired, recovery, outcome
from risk_agent_epr.live.d19_tasks import instance, schedule
from risk_agent_epr.live.pilot import select
from risk_agent_epr.live.pilot_analysis import review
from risk_agent_epr.models import digest

FIELDS = ("history_payload","new_step_transfer","verification_only","recomputation","path_acquisition")


def trial(directory, slot, member, output):
    task, contract, _ = instance(slot)
    cp_id = checkpoint_slot(member,protocol=D19)
    path = directory/"collection/source"/task.task_id/"checkpoints"/cp_id
    checkpoint = CheckpointInput(cp_id,path,task)
    binding = read(directory/"checkpoint_binding.json")
    require(scoped(frozen_binding,public_view=view)(checkpoint,contract)==binding,"d19_real_binding")
    controls = diagnose(ROOT,output,checkpoint,contract)
    require(all(r["initial_hashes"]==binding["six_hashes"] and
                r["cost"]["joint_tokens"]==r["cost"]["model_requests"]==0 for r in controls.values()),
            "d19_local_diagnostics")
    return controls,read(output/"opportunities.json")


def evidence(directory,phase):
    stream = directory/"collection"/phase/"epr_audit.jsonl"
    events = [json.loads(s) for s in stream.read_bytes().splitlines()]
    require(all(e["index"]==i and digest(e["value"])==e["value_hash"] for i,e in enumerate(events,1)),
            "d19_sidecar_changed")
    execution = [e["value"] for e in events if e["kind"]=="d19_execution"]
    candidate = [e["value"]["raw"]["steps"] for e in events if e["kind"]=="candidate"]
    require(len(execution)<=1 and len(candidate)<=1,"d19_epr_attempts")
    record = execution[0] if execution else {}
    receipts = record.get("receipts",[])
    result = {k:sum(bool(r[k]) for r in receipts) for k in FIELDS}
    result.update(historical_credit=sum(bool(v) for v in record.get("credit",{}).values()),
                  dispatches=len(receipts),executed=bool(execution))
    require(phase!="EPR_D" or not (result["history_payload"] or result["historical_credit"]),
            "d19_reuse_violation")
    return result,digest(candidate[0]) if candidate else None


def analyze_slot(row,member,directory,output):
    cost = read(directory/"accounting.json")
    remote = cost["remote_renderer"]
    require(remote["valid"] and remote["calibration_RPC"]==17 and cost["cleanup_valid"] and
            remote["total_RPC"]<=(38 if row["cohort"]=="ABC" else 32) and
            cost["preflight_wall_seconds"]<900 and cost["actual_task_wall_seconds"]<900,
            "d19_meter_or_wall")
    item = dict(slot=row["slot"],arms=row["cohort"],template=row["template"],position=row["filter_index"],
                fault=row["fault_type"],eligible=row["eligible"],integrity=True,source_started=True,
                source_integrity=True,triggered=row["triggered_matching_faults"]==1,reason=row["source_reason"],
                opportunity_payload=False,opportunity_credit=False,branches={},usage={},controls={},
                candidate_comparison={},total_rpc=remote["total_RPC"],requests=remote["HTTP_requests"],
                source_cost=row["cost"]["source"],inventory=row["root_sha256"])
    if not row["eligible"]:
        return item
    controls,opp = trial(directory,row["slot"],member,output)
    plans = read(output/"plans.json")
    item.update(controls=controls,opportunity_payload=bool(opp["payload"]),opportunity_credit=bool(opp["credit"]),
                diagnostic_sha256=sha(output/"diagnostic.json"),plans_sha256=sha(output/"plans.json"))
    for b in read(directory/"final_result.json")["branches"]:
        name = b["action"]
        code = CODES[name]
        branch = native(b)
        require(outcome(branch)["y"]==row["labels"][name],"d19_original_labels")
        item["branches"][code] = {k:branch[k] for k in ("action","status","y","verifier","outcome","validator","cost")
                                 if k in branch}
        if name in ARMS:
            usage,step_hash = evidence(directory,name)
            item["usage"][code] = usage
            if code=="C":
                for k,plan in plans.items():
                    item["candidate_comparison"][k] = dict(
                        same_steps=(step_hash==digest(plan["plan"]["steps"]) if step_hash and "plan" in plan else None),
                        same_answer=(b["final_answer_hash"]==controls[k]["answer_hash"]
                                     if "final_answer_hash" in b and "answer_hash" in controls[k] else None))
    require(set(item["branches"])==set(item["arms"]),"d19_analysis_cohort")
    return item


def metrics(rows):
    eligible = [r for r in rows if r["eligible"]]
    result = dict(n=len(rows),eligible=len(eligible),flow=flow(rows),arms={},deterministic={},evidence={})
    for name in ("G1","G2"):
        data = [r["controls"][name] for r in eligible]
        result["deterministic"][name] = dict(n=len(data),
            **{k:sum(d[k] for d in data) for k in ("generated","valid","executed","full")},
            **{k:sum(d["cost"][k] for d in data) for k in ("tool_attempts","agent_steps","model_requests","joint_tokens")},
            **{k:dict(Counter(str(r["candidate_comparison"][name][k]) for r in eligible))
               for k in ("same_steps","same_answer")})
    for code in "ABCDE":
        cases = [r["branches"][code] for r in eligible if code in r["arms"]]
        labels = [outcome(b) for b in cases]
        result["arms"][code] = dict(n=len(labels),assigned=sum(code in r["arms"] for r in rows),
            verified_binary=sum(l["y"] is not None for l in labels),delivered=sum(l["delivery"] for l in labels),
            statuses=dict(Counter(l["status"] for l in labels)))
        if code in "CDE":
            uses = [r["usage"][code] for r in eligible if code in r["arms"]]
            result["evidence"][code] = dict(n=len(uses),**{k:dict(events=sum(u[k] for u in uses),
                branches=sum(bool(u[k]) for u in uses)) for k in (*FIELDS,"historical_credit","dispatches")})
    result["system"] = {k:paired(rows,*k) for k in ("CA","CB","BA")}
    rr = recovery(rows)
    rr["patterns_ACB"] = {"".join(x):rr["patterns_ACB"].get("".join(x),0) for x in product("01",repeat=3)}
    result["recovery"] = rr
    cde = [r for r in rows if r["arms"]=="CDE"]
    rates = coverage(cde,"CDE")
    result["system_coverage"] = coverage([r for r in rows if r["arms"]=="ABC"],"C")
    result["mechanism"] = dict(CD=paired(cde,"C","D"),CE=paired(cde,"C","E"),coverage=rates,
        CE_coverage_delta=(rates["C"]["rate"]-rates["E"]["rate"] if rates["C"]["n"] else None),
        opportunities={k:paired([r for r in cde if r[k]],"C","D")
                       for k in ("opportunity_payload","opportunity_credit")})
    return result


def public_row(row):
    brief = dict(row)
    brief["branches"] = {k:dict(status=b["status"],y=b["y"],cost=b["cost"],
                               validator=b.get("validator",{}).get("decision"))
                         for k,b in row["branches"].items()}
    brief["controls"] = {k:{field:v for field,v in b.items() if field!="initial_hashes"}
                         for k,b in row["controls"].items()}
    return brief


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch",required=True)
    args = parser.parse_args()
    sys.addaudithook(offline_guard)
    os.umask(0o077)
    registration = read(ROOT/"docs/phase2/audits/p2_d19_public_registration.json")
    batch = read(ROOT/D19.manifest)
    require(args.batch==registration["batch_id"]==batch["batch_id"] and
            sha(Path(__file__))==registration["analysis_script_sha256"] and
            sha(ROOT/D19.manifest)==registration["manifest_sha256"] and
            sha(ROOT/D19.acceptance)==registration["acceptance_sha256"],"d19_registration")
    folder = ROOT/batch["private_output"]
    report = review(ROOT,protocol=D19)
    require(report["status"]=="COMPLETE" or (folder/"stopped.json").is_file(),"d19_open_session")
    closed = read(folder/"closed.json")
    require(closed["released"] and closed["proxy"]["released"] and not closed["automatic_retries"],
            "d19_release_unknown")
    destination = ROOT/"runs/phase2_p2_d19_audits"/args.batch
    destination.mkdir(mode=0o700,parents=True,exist_ok=False)
    seal(destination/"official.json",report)
    rows = []
    for s,r in zip(batch["roster"],report["rows"]):
        member = select(batch,s["run_id"])
        directory = ROOT/member["private_output"]
        require(read(directory/"accounting.json")["synthetic_fixture"] is False,"d19_actual_required")
        rows.append(analyze_slot(r,member,directory,destination/f"g_{s['slot']:02d}"))
    for s in schedule()[len(rows):]:
        rows.append(dict(slot=s.slot,template=s.template,position=s.position,arms=s.arms,fault=s.fault,
                    eligible=False,source_started=s.slot<=report["started"],source_integrity=False,integrity=False,
                    branches={},usage={},controls={},reason="CENSORED" if s.slot<=report["started"] else "NOT_STARTED"))
    require(digest(review(ROOT,protocol=D19))==digest(report),"d19_review_drift")
    audited = rows[:report["audited"]]
    generated = sum(r["requests"] for r in audited)
    rpc = sum(r["total_rpc"] for r in audited)
    limits = batch["batch_limits"]
    require(generated==report["totals"]["model_requests"]<=limits["model_requests"] and rpc<=limits["cpu_rpc"]
            and len(audited)*3+closed["forward_ssh"]<=limits["ssh_connections"],"d19_resources")
    evidence = dict(batch=args.batch,stage=D19.stage,status=report["status"],execution_head=report["execution_head"],
        manifest_sha256=report["manifest_sha256"],analysis_script_sha256=sha(Path(__file__)),
        official_sha256=sha(destination/"official.json"),closure_sha256=sha(folder/"closed.json"),
        audited=report["audited"],started=report["started"],unstarted=report["unstarted"],
        attempted_unaudited=report["attempted_unaudited"],audited_totals=report["totals"],
        audited_rpc=rpc,audited_http=len(audited)+generated,audited_ssh_including_forward=len(audited)*3+closed["forward_ssh"],
        private_report_sha256=sha(folder/"report.json") if report["status"]=="COMPLETE" else None,
        overall=metrics(rows),by_template={t:metrics([r for r in rows if r["template"]==t])
                                         for t in sorted({r["template"] for r in rows})},
        by_cohort={c:metrics([r for r in rows if r["arms"]==c]) for c in ("ABC","CDE")},
        rows=[public_row(r) for r in rows],automatic_retries=0,research_dataset_eligible=False)
    seal(destination/"report.json",evidence)
    print(json.dumps({k:evidence[k] for k in ("batch","status","audited","audited_totals","audited_rpc")}))


if __name__=="__main__":
    main()
