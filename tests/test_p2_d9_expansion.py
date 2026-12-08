"""D9 offline-only production gate acceptance; fixtures are never Qwen data."""
from collections import Counter
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import socket

import certifi
import httpx2
import pytest

from risk_agent_d9.d9_cases import render_pilot,contract_for
from risk_agent_d9.d9_admission import open_batch,PHYSICAL_TASK,LIMITS,TransientServiceFailure
from risk_agent_d9.d9_runner import D9Runner,PublicSampler
from risk_agent_d9.d9_live import audit_completed,D9Preflight,metadata_program
from risk_agent_d9.validation import validate_case
from risk_agent.intervention.live_gate_authorization import NonceLedger,LiveAdmissionDenied
from test_p2_d8_pilot import NativeFixture,proof

ROOT=Path(__file__).resolve().parents[1]
pytestmark=pytest.mark.timeout(240)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def denied(*args,**kwargs):raise AssertionError('D9_NO_REAL_NETWORK_IN_TESTS')
    monkeypatch.setattr(socket.socket,'connect',denied);monkeypatch.setattr(socket,'getaddrinfo',denied)
    monkeypatch.setenv('RISK_AGENT_API_KEY','explicit-d9-offline-fixture-only')
    monkeypatch.setenv('RISK_AGENT_CA_BUNDLE',certifi.where())


def setup(tmp_path):
    batch=open_batch(root=ROOT,output=tmp_path/'auth',run_id='d9_offline',ledger=NonceLedger(tmp_path/'nonce.sqlite'),offline=True)
    fixture=NativeFixture(batch.cases)
    return batch,D9Runner(batch=batch,directory=tmp_path/'collection',fixture_provider=fixture),fixture


def test_48_independent_instances_four_domains_balanced_batches():
    cases=render_pilot(ROOT)
    assert len(cases)==48 and len({c.task.template_id for c in cases})==24
    assert set(Counter(c.task.template_id for c in cases).values())=={2}
    assert Counter(c.fault_case['fault_type'] for c in cases)==dict(zip([
        'F0_NO_FAULT','F1_TIMEOUT','F2_API_503','F3_INVALID_ARGUMENT','F4_STALE_OBSERVATION','F5_REPEATED_ACTION','F6_PARTIAL_FAILURE'],[12,10,7,7,1,8,3]))
    for number in range(1,5):
        group=[c for c in cases if c.slot['batch_number']==number]
        assert len(group)==12 and set(Counter(c.task.domain for c in group).values())=={3}
    assert all(c.worker_id=='worker-0' and c.task.task_id.startswith('d9e_') for c in cases)
    for template in {c.task.template_id for c in cases}:
        pair=[c for c in cases if c.task.template_id==template]
        assert pair[0].slot['batch_number']!=pair[1].slot['batch_number']
        assert pair[0].hashes['fixture_hash']!=pair[1].hashes['fixture_hash']
        assert pair[0].hashes['task_spec_hash']!=pair[1].hashes['task_spec_hash']


@pytest.mark.parametrize('index',range(48))
def test_explicit_new_case_original_verifier_and_actual_fault(tmp_path,index):
    row=validate_case(ROOT,render_pilot(ROOT)[index],tmp_path/'case')
    assert row['passed'],row


def test_full_48_source_three_actions_production_mock(tmp_path):
    batch,runner,fixture=setup(tmp_path)
    for binding in batch.bindings:
        allowed,reason=batch.can_start_next();assert allowed,reason
        runner.run_task(binding,proof(batch))
        if batch.index%12==0:assert audit_completed(batch,runner)['artifact_hashes_match']
    batch.close()
    assert batch.closed and not batch.failed and len(runner.sources)==48
    assert sum(bool(r['checkpoint_id']) for r in runner.sources)>=40
    assert {r['action'] for r in runner.results}=={'CONTINUE','RETRY','REPLAN'}
    assert all(r['source_unchanged'] and r['client_closed'] and r['six_hashes_match'] for r in runner.results)
    for source in runner.sources:
        branches=[r for r in runner.results if r['task_id']==source['task_id']]
        if source['checkpoint_id']:
            assert len(branches)==3
            assert len({json.dumps(b['initial_budget'],sort_keys=True) for b in branches})==1
            assert len({json.dumps(b['initial_hashes'],sort_keys=True) for b in branches})==1
            assert len({b['workspace'] for b in branches})==3
            assert len({b['sqlite_inode'] for b in branches})==3
    assert sum(r['cost']['model_requests'] for r in batch.receipts)==len(fixture.calls)
    assert len(fixture.calls)<=630
    from risk_agent_d9.d9_results import summarize
    from risk_agent.intervention.model_backed_runner import write_json,publish_manifest
    from scripts.export_p2_d9_results import build
    write_json(tmp_path/'results.json',summarize(batch,runner,status='CONDITIONAL PASS',failure=None))
    # The export uses the same collection/ layout as the actual production entry.
    publish_manifest(tmp_path)
    exports=build(tmp_path)
    result=exports['docs/phase2/audits/p2_d9_results.json']
    assert result['offline_fixture'] and result['source_attempts']==48
    assert not result['research_dataset_eligible']
    assert result['evidence_integrity']['raw_artifact_hashes_all_match']
    assert exports==build(tmp_path)
    for cp in exports['docs/phase2/audits/p2_d9_checkpoint_ledger.json']['rows']:
        if not cp['checkpoint_id']:continue
        assert len(cp['X_t'])==25
        assert not set(cp['X_t']) & {'expected','reference_steps','fault_type','hidden_fault','verifier_passed','y','task_id','template_id'}
        assert not cp['feature_provenance']['future_data_used']
        assert not cp['feature_provenance']['hidden_fault_used']


def test_sampler_second_tool_attempt_and_terminal_priority():
    from smolagents.memory import ActionStep,ToolCall
    from smolagents.monitoring import Timing
    from types import SimpleNamespace
    s=PublicSampler()
    def event(i,final=False):return ActionStep(step_number=i,timing=Timing(start_time=0),
        tool_calls=[ToolCall(name='final_answer' if final else 'calculator',arguments={'expression':str(i)},id=str(i))],is_final_answer=final)
    def history(i):return [SimpleNamespace(tool_name='calculator',tool_arguments={'expression':str(i)},tool_result=str(i))]
    assert s.observe(event(1),history(1))==[]
    assert s.observe(event(2),history(2))==['fixed_2_business_tool_attempts']
    s=PublicSampler();assert s.observe(event(1,True),history(1))==[]


def test_budget_warning_complete_pair_stop_and_unknown_charge(tmp_path):
    batch,runner,_=setup(tmp_path)
    # Exact remaining headroom controls admission; no force-fitting a branch.
    charge={k:LIMITS[k]*.85 for k in LIMITS}
    batch.quota.reserve('fixture_prior_usage',charge);batch.quota.settle('fixture_prior_usage',charge)
    allowed,reason=batch.can_start_next();assert 'joint_tokens' in batch.warnings
    remainder={k:LIMITS[k]-charge[k]-PHYSICAL_TASK[k]/2 for k in LIMITS}
    batch.quota.reserve('fixture_more',remainder);batch.quota.settle('fixture_more',remainder)
    allowed,reason=batch.can_start_next();assert not allowed and reason.startswith('INSUFFICIENT_NEXT_PAIR_RESERVATION')
    batch.close(allow_partial=True);assert batch.closed


def test_nonce_candidate_worker_action_and_counter_bounds(tmp_path):
    batch,runner,fixture=setup(tmp_path)
    with pytest.raises(LiveAdmissionDenied):batch.prepare_task(batch.bindings[1])
    binding=batch.bindings[0];batch.prepare_task(binding);batch.open_task(binding,proof(batch))
    session=batch.phase('source');session.model_requests+=1
    with pytest.raises(LiveAdmissionDenied):batch.check()
    assert batch.failed and not fixture.calls
    with pytest.raises(LiveAdmissionDenied):
        open_batch(root=ROOT,output=tmp_path/'replay',run_id='d9_offline',ledger=batch.ledger,offline=True)


def test_service_error_censored_no_resend_and_conservative_reservation(tmp_path):
    class Unavailable:
        calls=0
        def transport(self,*args):
            def send(request):self.calls+=1;return httpx2.Response(503,json={'error':'fixture unavailable'})
            return httpx2.MockTransport(send)
    batch,_,_=setup(tmp_path);fixture=Unavailable()
    runner=D9Runner(batch=batch,directory=tmp_path/'censored',fixture_provider=fixture)
    with pytest.raises(TransientServiceFailure):runner.run_task(batch.bindings[0],proof(batch))
    batch.censor_task()
    assert not batch.failed and batch.index==1 and fixture.calls==1
    receipt=batch.receipts[0]
    assert receipt['infrastructure_censored'] and receipt['cost']['joint_tokens']==9216
    assert receipt['phases'][0]['usage_may_be_conservative']
    assert receipt['phases'][0]['retained_unknown_reservations']


def test_mock_cannot_reach_live_preflight_and_approval_missing(tmp_path):
    batch,_,_=setup(tmp_path)
    with pytest.raises(LiveAdmissionDenied):D9Preflight(batch,tmp_path/'preflight')
    compile(metadata_program(),'<D9 metadata>','exec')
    with pytest.raises(LiveAdmissionDenied):
        open_batch(root=ROOT,output=tmp_path/'live',run_id='d9_unauthorized',ledger=batch.ledger,
            approved_commit='0'*40,approved_manifest='0'*64)


def test_corrupted_checkpoint_stops_before_any_branch_request(tmp_path):
    batch,runner,fixture=setup(tmp_path)
    binding=batch.bindings[0];batch.prepare_task(binding);batch.open_task(binding,proof(batch))
    cp=runner.source(binding);assert cp
    state=next(p for p in cp.checkpoint_path.rglob('*.json') if p.name!='manifest.json')
    original=state.read_bytes();state.write_bytes(original+b'corrupt')
    calls=len(fixture.calls)
    with pytest.raises(Exception):runner.branch(binding,cp,'CONTINUE')
    assert len(fixture.calls)==calls


def test_export_refuses_mutated_artifact_or_path_escape(tmp_path):
    from scripts.export_p2_d9_results import verify_run
    path=tmp_path/'sample.json';path.write_bytes(b'{}')
    manifest=tmp_path/'artifact_manifest.json'
    manifest.write_text(json.dumps({'sample.json':dict(size_bytes=2,sha256=hashlib.sha256(b'{}').hexdigest())}))
    assert verify_run(tmp_path)
    path.write_bytes(b'[]')
    with pytest.raises(ValueError,match='RAW_ARTIFACT_CHANGED'):verify_run(tmp_path)
    manifest.write_text(json.dumps({'../outside':dict(size_bytes=0,sha256='x')}))
    with pytest.raises(ValueError,match='RAW_ARTIFACT_CHANGED'):verify_run(tmp_path)
