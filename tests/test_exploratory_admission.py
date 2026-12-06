"""Negative E2E admission and shared-budget checks; all providers stay local."""
from dataclasses import replace
import json
from pathlib import Path

import httpx2
import pytest

from risk_agent.collection.exploratory_contract import load_contract
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from test_exploratory_trajectory import setup, offline, proof, ROOT

pytestmark=pytest.mark.timeout(60)


@pytest.mark.parametrize('action',['RETRY','REPLAN','STOP'])
def test_no_action_scope_expansion(tmp_path,action):
    _,b,_=setup(tmp_path)
    binding,s=b.open_task(b.bindings[0].case.task.task_id)
    with pytest.raises(LiveAdmissionDenied,match='outside'):
        s.begin_branch(binding.case.task.task_id,binding.checkpoint_ids[0],action)
    assert b.failed and s.failed and s.requests==0


def test_late_cp_cannot_get_an_independent_rollout(tmp_path):
    _,b,_=setup(tmp_path)
    binding,s=b.open_task(b.bindings[0].case.task.task_id)
    with pytest.raises(LiveAdmissionDenied,match='primary'):
        s.begin_branch(binding.case.task.task_id,binding.checkpoint_ids[1],'CONTINUE')
    assert b.failed and s.requests==0


def test_task_and_batch_nonce_are_not_reusable(tmp_path):
    _,b,_=setup(tmp_path)
    binding,s=b.open_task(b.bindings[0].case.task.task_id)
    with pytest.raises(LiveAdmissionDenied):b.open_task(binding.case.task.task_id)
    assert b.failed
    from risk_agent.collection.exploratory_admission import open_expansion_batch
    with pytest.raises(LiveAdmissionDenied):
        open_expansion_batch(root=ROOT,output=tmp_path/'another',run_id='new_run',settings=b.settings,
            approval_reference=b.reference,offline_ledger=b.ledger)


@pytest.mark.parametrize('mutation',['worker','order','joint'])
def test_mutated_worker_order_or_joint_budget_stops_parent(tmp_path,mutation):
    _,b,_=setup(tmp_path)
    binding,s=b.open_task(b.bindings[0].case.task.task_id)
    if mutation=='worker':
        b.bindings[0]=replace(binding,case=replace(binding.case,worker_id='worker-1'))
    elif mutation=='order':b.bindings.reverse()
    else:s.maximum_total_tokens=50001
    with pytest.raises(LiveAdmissionDenied):s.check()
    assert b.failed


def test_11th_request_is_rejected_before_provider_send(tmp_path):
    _,b,_=setup(tmp_path)
    _,s=b.open_task(b.bindings[0].case.task.task_id)
    for _ in range(10):
        t=s.reserve_request(prompt=1,completion=1,timeout=1,model=True)
        s.settle(t,prompt=1,completion=1,elapsed=0)
    with pytest.raises(LiveAdmissionDenied,match='budget_exhausted'):
        s.reserve_request(prompt=1,completion=1,timeout=1,model=True)
    assert s.model_requests==10 and b.failed


def test_joint_cap_is_shared_and_unknown_usage_remains_reserved(tmp_path):
    _,b,_=setup(tmp_path)
    _,s=b.open_task(b.bindings[0].case.task.task_id)
    t=s.reserve_request(prompt=40000,completion=10000,timeout=120,model=True)
    assert s.prompt_tokens+s.completion_tokens==50000
    with pytest.raises(LiveAdmissionDenied):s.reserve_request(prompt=1,completion=0,timeout=1,model=True)
    assert s.prompt_tokens+s.completion_tokens==50000
    assert 'actual' not in next(iter(b.quota.receipt()['claims'].values()))


def test_invalid_usage_censors_and_stops_parent(tmp_path):
    _,b,_=setup(tmp_path)
    _,s=b.open_task(b.bindings[0].case.task.task_id)
    t=s.reserve_request(prompt=40,completion=10,timeout=1,model=True)
    with pytest.raises(LiveAdmissionDenied):s.settle(t,prompt=41,completion=10,elapsed=0)
    assert s.failed and b.failed and s.prompt_tokens==40


def test_task_wall_is_not_renewed_at_continue(tmp_path):
    _,b,_=setup(tmp_path)
    binding,s=b.open_task(b.bindings[0].case.task.task_id)
    s.clock=lambda:s.started+900
    with pytest.raises(LiveAdmissionDenied):b.enter_continue(binding,s,binding.checkpoint_ids[0])
    assert b.failed and not s.requests


def test_cumulative_tool_overspend_is_not_a_task_failure(tmp_path):
    _,b,_=setup(tmp_path)
    _,s=b.open_task(b.bindings[0].case.task.task_id)
    with pytest.raises(LiveAdmissionDenied):b.finish_task(s,tool_calls=13,wall=1)
    assert b.failed
    assert 'actual' not in next(iter(b.quota.receipt()['claims'].values()))


def test_wrong_worker_proof_has_zero_provider_calls(tmp_path):
    c,b,f=setup(tmp_path)
    c.preflight=lambda binding,seconds:proof(b.settings,replace(binding,case=replace(binding.case,worker_id='worker-1')),seconds)
    row=c.run_task(b.bindings[0].case.task.task_id)
    assert row['batch_must_stop'] and row['y_continue'] is None
    assert row['resources_released'] and not f.calls


def test_capture_failure_cannot_be_converted_into_binary_task_failure(tmp_path,monkeypatch):
    c,b,f=setup(tmp_path)
    original=c._observe
    def broken(*args,**kwargs):
        if args[-1]=='reference_continue':raise ValueError('injected_evidence_failure')
        return original(*args,**kwargs)
    monkeypatch.setattr(c,'_observe',broken)
    row=c.run_task(b.bindings[0].case.task.task_id)
    assert row['batch_must_stop'] and row['y_continue'] is None and b.failed


def test_release_failure_stops_and_censors(tmp_path,monkeypatch):
    from risk_agent.intervention.production_adapter import ResourceLease
    original=ResourceLease.close
    def fail(lease):
        original(lease)
        if not lease.errors:lease.errors.append({'resource':'fixture','error_type':'InjectedReleaseFailure'})
    monkeypatch.setattr(ResourceLease,'close',fail)
    c,b,f=setup(tmp_path)
    row=c.run_task(b.bindings[0].case.task.task_id)
    assert row['batch_must_stop'] and not row['resources_released']
    assert row['y_continue'] is None and len(f.calls)==1


def test_preflight_exception_stops_before_session_and_source(tmp_path):
    c,b,f=setup(tmp_path)
    def denied(*args):raise LiveAdmissionDenied('fixture_preflight_failure')
    c.preflight=denied
    row=c.run_task(b.bindings[0].case.task.task_id)
    assert row['status']=='PREFLIGHT_CENSORING' and not f.calls and not b.active
    assert not b.quota.receipt()['claims']


def test_public_sampler_has_no_private_or_outcome_argument():
    import inspect
    from risk_agent.collection.exploratory_sampling import PublicBoundary,PublicDecisionSampler
    assert set(PublicBoundary.__dataclass_fields__)=={'step','calls','tool_error','explicit_no_progress','terminal'}
    assert list(inspect.signature(PublicDecisionSampler.observe).parameters)==['self','boundary']


class ChangedResponseFixture:
    """Byte-local test response mutation; no hidden task or fault controls."""
    def __init__(self,change):
        from risk_agent.collection.exploratory_fixture import PublicTrajectoryFixture
        self.base=PublicTrajectoryFixture();self.change=change
    @property
    def calls(self):return self.base.calls
    def transport(self,goal,worker,task_id):
        backend=self.base.transport(goal,worker,task_id)
        def handle(request):
            response=backend.handle_request(request)
            body=response.json();response.close()
            self.change(body,self.base.index[task_id]-1)
            return httpx2.Response(200,json=body)
        return httpx2.MockTransport(handle)


def test_four_actual_checkpoints_have_complete_zero_send_probes(tmp_path):
    def change(body,i):
        calls=[('read_csv',{'path':'data/a.csv'}),('read_csv',{'path':'data/missing.csv'}),
               ('read_csv',{'path':'data/b.csv'}),('read_csv',{'path':'data/a.csv'}),
               ('final_answer',{'answer':'fixture'})]
        name,args=calls[min(i,4)]
        body['choices'][0]['message']['tool_calls'][0]['function']={'name':name,'arguments':json.dumps(args)}
    provider=ChangedResponseFixture(change)
    c,b,f=setup(tmp_path,provider=provider)
    row=c.run_task(b.bindings[0].case.task.task_id)
    assert not row['batch_must_stop'],row
    assert [p['agent_step'] for p in row['checkpoints']]==[1,2,3,4]
    assert [p['trigger_reasons'] for p in row['checkpoints']]==[
        ('first_eligible',),('first_public_tool_error',),('fixed_tool_batch',),('first_repeat_or_no_progress',)]
    assert len(provider.calls)==5 and row['component']['model_requests_added']==4
    assert all(p['actual_next_input_exact'] for p in row['checkpoints'])


def test_terminal_source_does_not_force_checkpoint(tmp_path):
    def terminal(body,i):
        body['choices'][0]['message']['tool_calls'][0]['function']={'name':'final_answer','arguments':'{"answer":"fixture"}'}
    c,b,f=setup(tmp_path,provider=ChangedResponseFixture(terminal))
    row=c.run_task(b.bindings[0].case.task.task_id)
    assert not row['batch_must_stop'],row
    assert not row['checkpoints'] and row['y_continue'] is None and 'component' not in row
    assert row['status']=='NOT_APPLICABLE' and row['cost']['model_requests']==1


def test_fallback_does_not_create_an_11th_real_request(tmp_path):
    def forever(body,i):
        body['choices'][0]['message']['tool_calls'][0]['function']={'name':'read_csv','arguments':'{"path":"data/a.csv"}'}
    c,b,f=setup(tmp_path,provider=ChangedResponseFixture(forever))
    row=c.run_task(b.bindings[0].case.task.task_id)
    assert not row['batch_must_stop'],row
    assert len(f.calls)==row['cost']['model_requests']==10
    assert row['component']['termination']=='budget_exhaustion'
    assert row['y_continue']==0


def test_observer_does_not_change_model_inputs_or_tool_choices(tmp_path,monkeypatch):
    c,b,f=setup(tmp_path/'observed','observed')
    row=c.run_task(b.bindings[0].case.task.task_id)
    other,bb,ff=setup(tmp_path/'primary_only','primary_only')
    original=other._observe
    def primary_only(*args,**kw):
        return None if args[-1]=='reference_continue' else original(*args,**kw)
    monkeypatch.setattr(other,'_observe',primary_only)
    second=other.run_task(bb.bindings[0].case.task.task_id)
    assert not row['batch_must_stop'] and not second['batch_must_stop']
    assert [r['body'] for r in f.calls]==[r['body'] for r in ff.calls]
    assert len(row['checkpoints'])>len(second['checkpoints'])==1


def test_cumulative_batch_wall_stops_without_renewal(tmp_path):
    _,b,_=setup(tmp_path)
    b.clock=lambda:b.started+50700
    with pytest.raises(LiveAdmissionDenied):b.check()
    assert b.failed and b.quota.receipt()['stopped']
