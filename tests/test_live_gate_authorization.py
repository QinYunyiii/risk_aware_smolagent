from dataclasses import replace
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
import pytest

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import (
    ApprovalEnvelope, AuthorizationSession, LiveAdmissionDenied, NonceLedger)
from risk_agent.intervention.live_preflight import admission_expectations
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from live_gate_helpers import ROOT, FakeApprovalVerifier, authorization, session, no_live_network


@pytest.fixture(scope="module")
def bound(tmp_path_factory):
    return load_pilot_bindings(ROOT,tmp_path_factory.mktemp("live_auth_bindings")/"tasks")[0]


@pytest.fixture
def settings(): return RemoteModelSettings.from_yaml(ROOT/"configs/remote_model_continue_v2_2.yaml")


def test_explicit_fake_positive_and_three_unique_branches(tmp_path,bound,settings):
    s=session(tmp_path,bound,settings)
    for action in ["CONTINUE","REPLAN","RETRY"]:s.begin_branch("pilot_day4_01",bound.checkpoint.checkpoint_id,action)
    assert len(s.branches)==3
    with pytest.raises(LiveAdmissionDenied):s.begin_branch("pilot_day4_01",bound.checkpoint.checkpoint_id,"RETRY")


@pytest.mark.parametrize("field,value",[("repository_commit","0"*40),("pilot_manifest_sha256","0"*64),
    ("model_id","other"),("model_version","other"),("endpoint","https://localhost:9999/v1"),
    ("endpoint_id","other"),("worker_id","unapproved-worker"),("prompt_version","other"),
    ("generation_config_hash","0"*64),("binding_hash","0"*64),
    ("candidate_ids",("pilot_day4_02",)),("checkpoint_ids",("different",)),
    ("sdk_version","other"),("smolagents_version","other")])
def test_identity_scope_mismatch(tmp_path,bound,settings,field,value):
    with pytest.raises(LiveAdmissionDenied):session(tmp_path,bound,settings,**{field:value})


def test_default_verifier_cannot_be_enabled_by_environment(tmp_path,bound,settings,monkeypatch):
    for name in ["ALLOW_LIVE_QWEN","LIVE_GATE_B_AUTHORIZED","REAL_EXECUTION_AUTHORIZED"]:monkeypatch.setenv(name,"true")
    a=authorization(bound,settings)
    with pytest.raises(LiveAdmissionDenied,match="BLOCKED_BY_OPERATOR_APPROVAL"):
        AuthorizationSession(ApprovalEnvelope(a,b"anything"),verifier=None,ledger=NonceLedger(tmp_path/"n"),
                             expected=admission_expectations(ROOT,bound,settings))


def test_proof_tampering_fails(tmp_path,bound,settings):
    a=authorization(bound,settings)
    for envelope in [ApprovalEnvelope(a,b"wrong"),ApprovalEnvelope(replace(a,maximum_model_requests=100),b"offline-proof-not-an-operator-approval")]:
        with pytest.raises(LiveAdmissionDenied):AuthorizationSession(envelope,verifier=FakeApprovalVerifier(a.digest),
            ledger=NonceLedger(tmp_path/"n"),expected=admission_expectations(ROOT,bound,settings))


@pytest.mark.parametrize("offset",[-20,20])
def test_expired_or_future_approval(tmp_path,bound,settings,offset):
    now=datetime.now(timezone.utc)
    with pytest.raises(LiveAdmissionDenied):session(tmp_path,bound,settings,
        issued_at=(now+timedelta(seconds=offset)).isoformat(),expires_at=(now+timedelta(seconds=offset+5)).isoformat())


@pytest.mark.parametrize("change",[
    {"candidate_ids":("pilot_day4_01","pilot_day4_02")},
    {"permitted_actions":("CONTINUE","CONTINUE")}, {"maximum_model_requests":True},
    {"maximum_wall_time":float("nan")}, {"maximum_compute_or_cost_budget":float("inf")},
    {"maximum_branch_count":4}, {"allowed_network_destinations":("https://evil:443",)},
    {"approval_scope":"ALL_PILOT"}, {"compute_budget_unit":"unspecified"}])
def test_invalid_or_expanded_contract_rejected(tmp_path,bound,settings,change):
    with pytest.raises(LiveAdmissionDenied):session(tmp_path,bound,settings,**change)


def test_nonce_is_durable_atomic_and_not_reset_after_close(tmp_path,bound,settings):
    a=authorization(bound,settings);expected=admission_expectations(ROOT,bound,settings)
    def attempt(_):
        try:
            s=AuthorizationSession(ApprovalEnvelope(a,b"offline-proof-not-an-operator-approval"),
                verifier=FakeApprovalVerifier(a.digest),ledger=NonceLedger(tmp_path/"shared.sqlite"),expected=expected)
            s.close();return True
        except LiveAdmissionDenied:return False
    with ThreadPoolExecutor(max_workers=4) as pool:assert sum(pool.map(attempt,range(8)))==1


@pytest.mark.parametrize("candidate,checkpoint,action",[("pilot_day4_02","x","CONTINUE"),
    ("pilot_day4_01","x","CONTINUE"),("pilot_day4_01",None,"STOP")])
def test_out_of_scope_branch(tmp_path,bound,settings,candidate,checkpoint,action):
    s=session(tmp_path,bound,settings)
    with pytest.raises(LiveAdmissionDenied):s.begin_branch(candidate,checkpoint or bound.checkpoint.checkpoint_id,action)


@pytest.mark.parametrize("constraint",["requests","prompt","completion","compute","wall"])
def test_authorization_budget_exhaustion(tmp_path,bound,settings,constraint):
    s=session(tmp_path,bound,settings,maximum_model_requests=1,maximum_network_requests=1,
              maximum_prompt_tokens=8,maximum_completion_tokens=3,maximum_compute_or_cost_budget=2,maximum_wall_time=3)
    kwargs={"prompt":1,"completion":1,"timeout":1.,"model":True}
    if constraint=="requests":s.reserve_request(**kwargs)
    elif constraint=="prompt":kwargs["prompt"]=9
    elif constraint=="completion":kwargs["completion"]=4
    elif constraint=="compute":kwargs["timeout"]=2.1
    else:s.started-=4
    with pytest.raises(LiveAdmissionDenied):s.reserve_request(**kwargs)


def test_unknown_or_excess_usage_poison_session(tmp_path,bound,settings):
    s=session(tmp_path,bound,settings);ticket=s.reserve_request(prompt=9,completion=3,timeout=2,model=True)
    with pytest.raises(LiveAdmissionDenied):s.settle(ticket,prompt=10,completion=1,elapsed=.1)
    with pytest.raises(LiveAdmissionDenied):s.check()


def test_verifier_exceptions_fail_closed(tmp_path,bound,settings):
    class Broken:
        def verify(self,envelope):raise RuntimeError("untrusted proof failure")
    a=authorization(bound,settings)
    with pytest.raises(LiveAdmissionDenied):AuthorizationSession(ApprovalEnvelope(a,b"x"),verifier=Broken(),
        ledger=NonceLedger(tmp_path/"n"),expected=admission_expectations(ROOT,bound,settings))
