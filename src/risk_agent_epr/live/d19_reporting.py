"""D19 integrity verdict, independent replay of extra arms and paired data extraction."""
from __future__ import annotations

import json
from types import SimpleNamespace

from risk_agent.agent.agent_state_adapter import deserialize_memory_step
from risk_agent_epr.integration.budget import BranchBudget, SOURCE_LIMITS
from risk_agent_epr.integration.outcomes import verified_label
from .c6_offline import read
from .contracts import ORDER, D19, require
from .d19_protocol import PARENT, DIMENSIONS, cost_valid, branch_limit
from .d19_roster import ARMS, MECHANISM, check
from .d19_statistics import outcome

CODES = {**ARMS,"CONTINUE":"A","REPLAN":"B"}


def native(branch):
    return dict(branch,action="EPR") if branch["action"] in ARMS else branch


def summary(branches):
    require(tuple(b["action"] for b in branches) in (ORDER,MECHANISM),"d19_order")
    for b in branches:
        require(outcome(native(b)) is not None,"d19_termination")
    return dict(status="D19_COMPLETE",execution_completed=True,
                all_labels_binary=all(b["y"] is not None for b in branches),research_dataset_eligible=False)


def verdict(result, *, eligibility, accounting_valid, isolation_valid, cleanup_valid):
    branches = result.get("branches",[])
    ok = (eligibility.get("eligible") is True and accounting_valid is True and isolation_valid is True
          and cleanup_valid is True and result.get("status")=="D19_COMPLETE"
          and tuple(b["action"] for b in branches) in (ORDER,MECHANISM)
          and all(not b.get("fatal_integrity") and b.get("y")==verified_label(native(b)) for b in branches))
    return dict(schema="p2_d19_integrity_v1",status="PASS" if ok else "BLOCKED",
                raw_status=result.get("status"),raw_labels={b["action"]:b["y"] for b in branches},
                research_dataset_eligible=False,independent_server_attestation=False)


def audit_arms(directory,branches,phases,accounting,grant):
    from .c7_audit import verify_epr_receipts
    source = phases[0]["parent_cost"]
    require(cost_valid(source,SOURCE_LIMITS) and [b["action"] for b in branches]==grant["execution_order"],
            "d19_order_or_source")
    for branch,p in zip(branches,phases[1:],strict=True):
        name = branch["action"]
        require(name==p["phase"] and cost_valid(p["parent_cost"],branch_limit(source,CODES[name])) and
                branch["cost"]==p["parent_cost"] and outcome(native(branch)) is not None,"d19_actual_limits")
        if name not in ("EPR_D","EPR_E"):
            continue
        verify_epr_receipts(directory,branch,phases,accounting["synthetic_fixture"],protocol=D19)
        path = directory/"collection"/name
        state = read(path/"final_agent_state.json")["payload"]
        requests = json.loads((path/"model_requests.json").read_bytes())
        require(type(requests) is list and len(requests)==p["model_requests"],"d19_request_count")
        data = branch["budget"]
        agent = SimpleNamespace(step_number=state["agent"]["step_number"],memory=SimpleNamespace(
            steps=[deserialize_memory_step(s) for s in state["memory"]["steps"]]))
        recovered = BranchBudget(agent=agent,runtime=None,model=SimpleNamespace(
            requests=[SimpleNamespace(**r) for r in requests]),checkpoint_id=branch["checkpoint_id"],
            source_consumed=data["source_consumed"],branch_started=0,steps=data["step_events"],
            final_dispatch_completed=data["final_dispatch_completed"])
        require(recovered.steps_verified() is True and data["steps_verified"] is True and
                len(data["step_events"])==p["parent_cost"]["agent_steps"],"d19_extra_native_steps")


def aggregate(batch,rows):
    check(batch)
    require(len(rows)<=24,"d19_prefix")
    for s,r in zip(batch["roster"],rows):
        require(r["slot"]==s["slot"] and r["task_id"]==s["task"]["task_id"] and
                r["template"]==s["task"]["template_id"] and r["cohort"]==s["cohort"],"d19_order")
        names = set(s["execution_order"]) if r["eligible"] else set()
        require(set(r["labels"])==set(r["statuses"])==names and set(r["cost"])==names|{"source"} and
                all(v is None or type(v) is int and v in (0,1) for v in r["labels"].values()),"d19_branch_set")
        costs = r["cost"]
        require(cost_valid(costs["source"],SOURCE_LIMITS) and
                all(cost_valid(costs[k],branch_limit(costs["source"],CODES[k])) for k in names) and
                cost_valid({k:sum(v[k] for v in costs.values()) for k in DIMENSIONS},PARENT[s["cohort"]]),"d19_cost")
    totals = {k:sum(p[k] for r in rows for p in r["cost"].values()) for k in DIMENSIONS}
    require(all(totals[k]<=batch["batch_limits"][k] for k in DIMENSIONS),"d19_totals")
    return dict(planned=24,audited=len(rows),pending=24-len(rows),coverage_at_least_five=sum(
        r["eligible"] for r in rows)>=5,totals=totals,rows=rows,research_dataset_eligible=False)
