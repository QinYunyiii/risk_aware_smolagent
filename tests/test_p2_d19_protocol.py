"""Entirely synthetic branch and quota checks with native Agent, CP, Restore and tools."""
from dataclasses import replace
import json
from pathlib import Path
from functools import partial

import pytest

from risk_agent.collection.day5_gate import checkpoint_inventory
from risk_agent.intervention.offline_provider import OfflineScriptedModel
from risk_agent_epr.integration.context_budget import ContextMeter
from risk_agent_epr.integration.controller import frozen_binding
from risk_agent_epr.integration.d19_branch import run_offline
from risk_agent_epr.integration.d19_fixtures import answer, baseline, capture, response
from risk_agent_epr.integration.d19_new_diagnostics import paired
from risk_agent_epr.integration.d19_view import view
from risk_agent_epr.integration.harness import scoped,run_original
from risk_agent_epr.integration.outcomes import verified_label
from risk_agent_epr.live.d19_protocol import (OfflineParent, BATCH, SOURCE_LIMITS, CONTROL, branch_limit, budget,
                                             can_start, remaining)
from risk_agent_epr.live.d19_tasks import instance, schedule
from risk_agent_epr.models import digest

ROOT = Path(__file__).resolve().parents[1]
FIRST = next(s.slot for s in schedule() if s.arms=="ABC")
MECHANISM = next(s.slot for s in schedule() if s.arms=="CDE")


def audit(output):
    rows = [json.loads(line) for line in (output/"epr_audit.jsonl").read_text().splitlines()]
    for i,row in enumerate(rows,1):
        assert row["index"] == i and row["value_hash"] == digest(row["value"])
    return rows


def only(rows,kind):
    result, = [row["value"] for row in rows if row["kind"]==kind]
    return result


@pytest.mark.parametrize("slot",range(1,25))
def test_synthetic_checkpoint_matrix(tmp_path,slot):
    task,contract,fault = instance(slot)
    spec = schedule()[slot-1]
    parent = OfflineParent(slot)
    phase = parent.begin("source")
    cp = capture(ROOT,tmp_path/"source",task,contract,fault)
    binding = scoped(frozen_binding,public_view=view)(cp,contract)
    b = binding["source_budget"]
    cost = dict(model_requests=b["model_calls_used"],joint_tokens=b["prompt_tokens_used"]+b["completion_tokens_used"],
                tool_attempts=b["tool_calls_used"],agent_steps=b["model_calls_used"],wall_seconds=b["latency_seconds_used"])
    assert cost["tool_attempts"] == spec.position+1
    parent.finish(phase,cost,cp=cp.checkpoint_id)
    inventory = checkpoint_inventory(cp.checkpoint_path)
    outputs,inputs,retained = [],{},[]
    for arm in spec.arms + ("F" if spec.arms=="CDE" else ""):
        if arm != "F":
            phase = parent.begin(arm)
        directory = tmp_path/arm
        kwargs = dict(root=ROOT,directory=directory,checkpoint=cp,contract=contract)
        if arm in ("A","B"):
            client = baseline(task.prompt)
            result = run_original(action={"A":"CONTINUE","B":"REPLAN"}[arm],client=client,**kwargs)
            amount = result["branch_cost"]
        else:
            client = OfflineScriptedModel([response,answer])
            result = run_offline(arm=arm,client=client,**kwargs)
            assert result["status"]=="VERIFIED", (result["status"],result.get("reason"))
            assert result["candidate_requests"]==result["final_answer_requests"]==1
            assert result["budget"]["steps_verified"] and result["budget"]["final_dispatch_completed"]
            assert result["real_qwen_calls"]==0 and result["source_unchanged"] and len(client.received)==2
            assert result["resource_release"]["closed"] and not result["resource_release"]["cleanup_errors"]
            rows = audit(directory)
            context = only(rows,"context")
            assert context["hashes"]["public_task_view_hash"] == binding["public_task_view_hash"]
            assert sum(e["status"]=="ERROR_ONLY" for e in context["public"]["evidence"]["current"]) == 1
            inputs[arm] = req = only(rows,"d19_plan_request")["frame"]
            assert ("plan_constraints" in req) == ("obligations" in req) == (arm in "CD")
            assert req["historical_execution_and_credit"] == (arm in "CE")
            assert not set(req).intersection({"expected","candidate","reference_steps","fault","verifier","y","reusable_prefix"})
            usage = only(rows,"d19_execution")
            expected = 4-(spec.position-1) if arm in "CE" else 5
            assert (result["tool_attempts"] == len(usage["receipts"]) ==
                    sum(r["kind"]=="residual_validation" for r in rows) == expected)
            assert any(r["history_payload"] for r in usage["receipts"]) == (arm in "CE")
            assert any(usage["credit"].values()) == (arm in "CE" and spec.position==2)
            assert any(r["path_acquisition"] for r in usage["receipts"]) == (arm in "DF")
            assert any(r["new_step_transfer"] for r in usage["receipts"])
            if arm in "DF":
                assert usage["receipts"][0]["recomputation"]
                assert all(not r["parent"] or r["parent"]["origin"]=="new" for r in usage["receipts"])
            final = only(rows,"d19_final_request")["frame"]
            for e in final["evidence"]["current"]:
                assert final["evidence_payload_refs"][e["evidence_id"]] == "C"+str(e["event_sequence"])
            amount = result["budget"]["branch_cost"]
        assert result["initial_hashes"] == binding["six_hashes"] and verified_label(result)==1
        assert client.client.closed and checkpoint_inventory(cp.checkpoint_path)==inventory
        if arm!="F":
            parent.finish(phase,amount,cp=cp.checkpoint_id)
        retained.append(result)
        outputs.append(result["sqlite_inode"])
    assert len(outputs)==len(set(outputs)) and parent.closed and len(parent.receipts)==4
    for key in ("agent_id","runtime_id","budget_id","model_object_id","client_id","workspace"):
        assert len(set(r[key] for r in retained)) == len(retained)
    assert all(r["initial_budget"] == retained[0]["initial_budget"] and
               r["baseline_next_input_hash"] == binding["source_prefix_hash"] for r in retained)
    if spec.arms=="CDE":
        for left,right in ("CE","DF"):
            for key in ("public_task","evidence","operations","rows","obligation_ids","historical_execution_and_credit"):
                assert inputs[left][key]==inputs[right][key]
    diagnostic = paired(ROOT,tmp_path/"paired",cp,contract)
    opportunity = json.loads((tmp_path/"paired/opportunities.json").read_text())
    assert opportunity["payload"] and bool(opportunity["credit"]) == (spec.position==2)
    for r in diagnostic.values():
        assert r["valid"] and r["executed"] and r["full"] and r["cost"]["model_requests"]==0
        assert r["initial_hashes"] == binding["six_hashes"]
    assert diagnostic["G1"]["answer_hash"] == diagnostic["G2"]["answer_hash"]


@pytest.mark.parametrize("arm",["C","D","E","F"])
@pytest.mark.parametrize("blocked",[1,2])
def test_context_limit(tmp_path,arm,blocked):
    task,contract,fault = instance(FIRST)
    cp = capture(ROOT,tmp_path/"source",task,contract,fault)
    seen = []
    def count(wire):
        seen.append(wire)
        return 6657 if len(seen)==blocked else 2000
    client = OfflineScriptedModel([response,answer])
    r = run_offline(root=ROOT,arm=arm,directory=tmp_path/arm,checkpoint=cp,contract=contract,client=client,
                    context_meter=ContextMeter("SYNTHETIC",count))
    assert r["status"]=="BLOCKED_CONTEXT_BUDGET" and r["y"] is None and len(client.received)==blocked-1
    assert client.client.closed and not r["fallback_used"]


@pytest.mark.parametrize("arm",["D","F"])
def test_unauthorized_candidate(tmp_path,arm):
    task,contract,fault = instance(MECHANISM)
    cp = capture(ROOT,tmp_path/"source",task,contract,fault)
    client = OfflineScriptedModel([partial(response,force_history=True)])
    r = run_offline(root=ROOT,arm=arm,directory=tmp_path/arm,checkpoint=cp,contract=contract,client=client)
    assert r["y"] is None and not r["tool_attempts"] and len(client.received)==1
    assert not any(row["kind"]=="dispatch" for row in audit(tmp_path/arm))


@pytest.mark.parametrize("slot",[FIRST,MECHANISM])
def test_phase_order_and_once(slot):
    p = OfflineParent(slot)
    with pytest.raises(PermissionError):
        p.begin("F")
    phase = p.begin("source")
    with pytest.raises(PermissionError):
        p.begin("source")
    p.finish(phase,SOURCE_LIMITS,cp="cp")
    for arm in p.spec.arms:
        claim = p.begin(arm)
        p.finish(claim,claim.ceiling,cp="cp")
    assert p.closed and len(p.receipts)==4
    with pytest.raises(PermissionError):
        p.begin("source")


@pytest.mark.parametrize("problem",["id","dirty","cost","corrupt","duplicate","nonce","no_cp"])
def test_stop(problem):
    p = OfflineParent(MECHANISM)
    first = p.begin("source")
    p.finish(first,SOURCE_LIMITS,cp=None if problem=="no_cp" else "cp")
    if problem=="no_cp":
        with pytest.raises(PermissionError):
            p.begin("C")
        return
    claim = p.begin("C")
    if problem=="corrupt":
        p.receipts[0]["arm"]="unexpected"
    if problem=="duplicate":
        p.finish(claim,claim.ceiling,cp="cp")
    if problem=="nonce":
        claim = replace(claim,prefix="x")
    with pytest.raises(PermissionError):
        p.finish(claim,dict(CONTROL,model_requests=3 if problem=="cost" else 2),
                 cp="other" if problem=="id" else "cp",clean=problem!="dirty")
    assert p.closed


def test_costs_and_time():
    assert budget()==BATCH and branch_limit(SOURCE_LIMITS,"A")["tool_attempts"]==5
    assert branch_limit(SOURCE_LIMITS,"C")["model_requests"]==2
    assert remaining(utc_elapsed=0,monotonic_elapsed=0)==17992
    assert remaining(utc_elapsed=100,monotonic_elapsed=80)==17900
    assert not can_start(1980) and can_start(1981)
    assert not can_start(1080,preflight=False) and can_start(1081,preflight=False)
    for bad in (True,-1,float("inf"),float("nan")):
        with pytest.raises(ValueError):
            remaining(utc_elapsed=bad,monotonic_elapsed=0)
        with pytest.raises(ValueError):
            branch_limit(dict(SOURCE_LIMITS,agent_steps=bad),"C")
