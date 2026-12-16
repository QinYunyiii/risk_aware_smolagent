"""Pre-registered D19 transport and readback tests. No remote calls or live ledger."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import time
import pytest

from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.model_backed_runner import publish_manifest, write_json
from risk_agent_epr.integration import d19_fixtures as scripts
from risk_agent_epr.live import pilot_delegation as delegation
from risk_agent_epr.live.c6_audit import accounting_receipt, audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import D18, D19, order_for
from risk_agent_epr.live.d19_reporting import verdict
from risk_agent_epr.live.d19_roster import ARMS, controls, time_check
from risk_agent_epr.live.pilot import checked_size
from risk_agent_epr.live.pilot_analysis import aggregate, extract_row
from risk_agent_epr.live.runner import SingleTaskRunner
import test_p2_d10c4_admission as original
from test_p2_d10c6_remote_r1 import ROOT, jobs, native_parent, no_network  # noqa: F401
from test_p2_d10c7 import ScriptedSDK
from test_p2_d11 import member
from test_p2_d15 import transport

pytestmark = pytest.mark.timeout(180)


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT,protocol=D19,code_freeze_commit="a"*40,
        run_id="p2_d19_20261216T000000Z_abcdef01",renderer_audit=read(ROOT/D18.manifest)["renderer_audit"])


class FixtureSDK(ScriptedSDK):
    def __call__(self,phase):
        return super().__call__("EPR" if phase in ARMS else phase)


def exercise(tmp_path,monkeypatch,jobs,batch,slot,case="full"):
    spec = member(batch,slot)
    transport(monkeypatch,spec)
    def ordinary(goal,**kwargs):
        model = scripts.baseline(goal)
        if case!="early" and "totals and counts" in goal and not called:
            model.script.pop(2)
        called.append(True)
        return model
    called = []
    monkeypatch.setattr(original,"ordinary_client",ordinary)
    monkeypatch.setattr(original,"fake_candidate",lambda messages,_:scripts.response(messages,force_history=case=="reuse"))
    monkeypatch.setattr(original,"final_from_observations",scripts.answer)
    parent,identity,cpu = native_parent(tmp_path,monkeypatch,jobs,protocol=D19)
    sdk = FixtureSDK(parent,cpu,mutation=case)
    runner = SingleTaskRunner(parent,fixture_provider=sdk)
    try:
        result = runner.run()
    finally:
        parent.renderer_lease.close()
    assert parent.closed and not parent.failed and len(identity.ssh)==2 and len(identity.gets)==len(cpu.processes)==1
    accounting = accounting_receipt(parent,runner)
    assert accounting["epr_receipt_error"] is None,accounting["epr_receipt_error"]
    assert accounting["cleanup_valid"] and accounting["real_qwen_calls"]==0
    assert accounting["valid"]==accounting["isolation_valid"]==runner.eligibility["eligible"]
    decision = verdict(result,eligibility=runner.eligibility,accounting_valid=accounting["valid"],
                       isolation_valid=accounting["isolation_valid"],cleanup_valid=True)
    for name,value in [("final_result",result),("accounting",accounting),("gate_verdict",decision),
                       ("renderer_release",parent.renderer_lease.receipt())]:
        write_json(parent.output/(name+".json"),value)
    publish_manifest(parent.output)
    audit = audit_run(parent.output,expected_protocol=D19)
    assert not audit["real_gate_pass"] and audit["verdict"]==decision
    row = extract_row(parent.output,spec,audit,protocol=D19)
    if slot==1:
        assert aggregate(batch,[row])["pending"]==23
    return row,result


@pytest.mark.parametrize("slot",[3,1,9,2,5,6,8,10,11,12,4,7,*range(13,25)])
def test_issued_phases_and_replay(tmp_path,monkeypatch,jobs,batch,slot):
    row,result = exercise(tmp_path,monkeypatch,jobs,batch,slot)
    spec = member(batch,slot)
    assert row["eligible"] and row["cohort"]==spec["cohort"]
    assert row["labels"]==dict.fromkeys(order_for(D19,spec),1)
    assert result["status"]=="D19_COMPLETE"


@pytest.mark.parametrize("case",["early","truncated","reuse"])
def test_missing_and_rejected(tmp_path,monkeypatch,jobs,batch,case):
    row,result = exercise(tmp_path,monkeypatch,jobs,batch,3,case)
    if case=="early":
        assert not row["eligible"] and not row["labels"] and not result["branches"]
    else:
        assert row["eligible"] and row["labels"]["EPR_D"] is None
        assert result["branches"][1]["tool_attempts"]==0


def test_controls(batch):
    assert controls(batch)==delegation.D19_CONTROLS_SHA256 and checked_size(batch)==24
    b = deepcopy(batch)
    delegation.bind(b,D19,"b"*64)
    assert b["entry"]["actual_TTY_confirmation_required"] is False
    validate_remote_manifest(ROOT,b,protocol=D19)


@pytest.mark.parametrize("field",["order","assignment","prompt","cpu","generation","plan","credit","cohort","cost"])
def test_decline_drift(batch,field):
    b = deepcopy(batch)
    row = b["roster"][2]
    if field=="order":row["execution_order"].reverse()
    if field=="assignment":row["filter_index"]=0
    if field=="prompt":row["prompt_hashes"]["epr_by_phase"]["EPR_D"]="d"*64
    if field=="cpu":b["batch_limits"]["cpu_rpc"]+=1
    if field=="generation":b["batch_limits"]["model_requests"]+=1
    if field=="plan":b["analysis_plan_sha256"]="f"*64
    if field=="credit":b["epr_request_contract"]["arms"]["D"]["reuse"]=True
    if field=="cohort":row["cohort"]="ABC"
    if field=="cost":row["budget"]["cohort_maximum"]["joint_tokens"]+=1
    with pytest.raises(LiveAdmissionDenied):
        delegation.bind(b,D19,"e"*64)
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT,b,protocol=D19)


@pytest.mark.parametrize("age,preflight,allow",[(10,True,True),(16020,True,False),(16020,False,True),(16920,False,False)])
def test_reserve(age,preflight,allow):
    scope = dict(issued_at=(datetime.now(timezone.utc)-timedelta(seconds=age)).isoformat(),
                 issued_monotonic_ns=time.monotonic_ns()-age*10**9)
    if allow:
        assert time_check(scope,preflight=preflight)>1080
    else:
        with pytest.raises(LiveAdmissionDenied):
            time_check(scope,preflight=preflight)


@pytest.mark.parametrize("slot,limit",[(1,21),(3,15)])
def test_meter_enforced_before_rpc(batch,slot,limit):
    from types import SimpleNamespace
    from risk_agent_epr.live.d19_roster import cap_meter
    calls = []
    meter = SimpleNamespace(lease=SimpleNamespace(live_count=limit-1),inspect=calls.append)
    cap_meter(meter,member(batch,slot))
    meter.inspect("last")
    meter.lease.live_count += 1
    with pytest.raises(LiveAdmissionDenied):
        meter.inspect("excess")
    assert calls==["last"]
