"""Paired local diagnostics. Supply a prequalified CP once, with no real client."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.collection.answer_contracts import validate_answer
from risk_agent.collection.day5_gate import checkpoint_inventory
from risk_agent.intervention.offline_provider import OfflineScriptedModel
from risk_agent.intervention.production_adapter import ResourceLease
from risk_agent_epr.candidate import parse_candidate
from risk_agent_epr.live.contracts import require, sha
from risk_agent_epr.models import canonical, digest
from .d19_branch import Planner, context_for, request
from .d19_diagnostics import seal
from .d19_provenance import Executor, Policy, Updater, admission, opportunities
from .d19_public_input import WORKER
from .harness import restore_branch
from .recorder import ResultRecorder


def packets(context, ledger):
    frame,_ = request(context, Policy("G1","projection"))
    return dict(G1=dict(plan_constraints=frame["plan_constraints"],obligation_ids=frame["obligation_ids"],
                        evidence=frame["evidence"]["current"],source=context.view.obligations[0].required_source[0]),
                G2=dict(goal=context.view.public_goal,tools=json.loads(context.view.public_tool_contracts_json),
                        events=[dict(tool=e.tool,arguments=e.arguments,result=e.result,error=e.error,
                                     evidence_id=f"E{e.sequence:04d}") for e in ledger.events]))


def construct(group, packet, context):
    require(group in ("G1","G2"),"d19_unknown_control")
    file = Path(__file__).with_name("d19_new_"+group.lower()+".py")
    result = json.loads(subprocess.check_output([sys.executable,"-ISB","-c",WORKER],env={},timeout=15,
                        input=canonical(dict(input=packet,module=file.read_text())).encode()))
    if "plan" in result:
        raw = result["plan"]
        n = len(raw["steps"])
        raw.update(plan_id=group+"_"+digest(packet)[:16],checkpoint_id=context.body["evidence"]["checkpoint_id"],
                   public_view_hash=context.view.view_hash,budget_ledger_id=context.body["budget"]["ledger_id"],
                   consumed_budget=context.body["budget"]["consumed"],
                   budget_estimate=dict(tool_attempts=n,agent_steps=n,joint_tokens=0,model_requests=0,wall_seconds=n))
    return dict(**result,input_sha256=digest(packet),module_sha256=sha(file))


def paired(root, directory, checkpoint, contract):
    directory.mkdir(parents=True,exist_ok=False,mode=0o700)
    before = checkpoint_inventory(checkpoint.checkpoint_path)
    leases, states, planned, results = [], {}, {}, {}
    try:
        for arm in ("G1","G2"):
            output = directory/arm
            output.mkdir(mode=0o700)
            client = OfflineScriptedModel([])
            leases.append(ResourceLease(client,owned=True))
            state = restore_branch(checkpoint,contract,client,output,root)
            leases[-1] = state.lease
            frame = state.budget.frame(final=False)
            policy = Policy(arm,digest([checkpoint.checkpoint_id,str(output.resolve())]))
            context,ledger,obligations = context_for(policy)(public_task=contract.public_task,agent=state.agent,
                runtime=state.runtime,tools=list(state.agent.tools.values()),checkpoint_id=checkpoint.checkpoint_id,budget=frame)
            require(context.hashes["source_prefix_hash"] == state.baseline.next_model_input_hash, "d19_prefix_mismatch")
            states[arm] = (state,context,ledger,obligations,policy,frame)
            planned[arm] = construct(arm,packets(context,ledger)[arm],context)
        a,b = (s[0] for s in states.values())
        require(a.hashes == b.hashes and a.environment.workspace != b.environment.workspace and
                not a.environment.database_path.samefile(b.environment.database_path),"d19_pair_isolation")
        opportunity = opportunities(states["G1"][2], states["G1"][5])
        seal(directory/"opportunities.json",opportunity)
        plan_hash = seal(directory/"plans.json",planned)
        for arm,(state,context,ledger,obligations,policy,frame) in states.items():
            rec = ResultRecorder(directory/arm)
            item = planned[arm]
            row = dict(generated="plan" in item,valid=False,executed=False,full=False,status=item["status"])
            results[arm] = row
            if "plan" not in item:
                continue
            raw = item["plan"]
            planner = Planner(root,policy)
            try:
                planner.check_candidate(raw,planner.bound_schema(context))
                plan = parse_candidate(raw)
            except (ValueError,TypeError,KeyError):
                row.update(status="INVALID_PLAN")
                continue
            decision = admission(context.view,ledger,plan,frame,at_step=state.agent.step_number,obligations=obligations)
            row.update(valid=decision.decision=="ACCEPT",status=decision.decision)
            if row["valid"]:
                executor = Executor(agent=state.agent,model=state.model,runtime=state.runtime,environment=state.environment,
                                    injector=state.injector,updater=Updater(ledger),budget=state.budget,recorder=rec)
                status = executor.execute(plan,admission_decision=decision)
                row.update(status=status,executed=status=="EXECUTED")
                if row["executed"]:
                    metrics = {e.metric_semantics:e.payload for e in ledger.current.values()
                               if e.event_sequence > ledger.cutoff and e.metric_semantics in ("sum","row_count")}
                    answer = (dict(totals=metrics["sum"],counts=metrics["row_count"])
                              if "totals and counts" in context.view.public_goal else metrics["sum"])
                    verdict = ExpansionVerifier().verify(checkpoint.task,state.environment,answer)
                    row.update(full=verdict.passed and validate_answer(answer,contract.schema).valid,
                               checks=verdict.checks,answer_hash=digest(answer))
                    row["status"] = "VERIFIED" if row["full"] else "VERIFICATION_FAILURE"
        for arm,(state,*_) in states.items():
            receipt = state.budget.receipt()
            cost = receipt["branch_cost"]
            require(not state.model.requests and not state.model.underlying.received and receipt["steps_verified"]
                    and cost["joint_tokens"] == cost["model_requests"] == 0
                    and cost["tool_attempts"] == cost["agent_steps"] <= 5, "d19_pair_cost")
            results[arm].update(cost=cost,initial_hashes=state.hashes)
        require(sha(directory/"plans.json") == plan_hash, "d19_plan_mutation")
    finally:
        for lease in leases:
            lease.close()
        require(all(x.receipt()["closed"] and not x.receipt()["cleanup_errors"] for x in leases)
                and checkpoint_inventory(checkpoint.checkpoint_path)==before, "d19_pair_cleanup")
    seal(directory/"diagnostic.json", dict(plans_sha256=plan_hash,results=results,
         release=[lease.receipt() for lease in leases],research_dataset_eligible=False))
    return results
