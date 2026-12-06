"""Offline v3 regression: actual SDK wire contract and finite authorization time."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import httpx2
import pytest
from smolagents.default_tools import FinalAnswerTool
from smolagents.models import get_tool_json_schema

from risk_agent.collection.exploratory_clock import AuthorizationClock
from risk_agent.collection.exploratory_contract import load_contract
from risk_agent.collection.exploratory_fixture import PublicTrajectoryFixture
from risk_agent.collection.exploratory_restore import zero_send_model
from risk_agent.collection.exploratory_wire import assert_wire_profile, wire_tools
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from test_exploratory_trajectory import ROOT, setup, offline, patch_utc

pytestmark = pytest.mark.timeout(240)


def test_clock_backward_wall_and_forward_wall_do_not_extend_grant(tmp_path):
    mono = [100.0]
    utc = [datetime(2026, 12, 6, tzinfo=timezone.utc)]
    c = AuthorizationClock(tmp_path/'clock.jsonl', monotonic=lambda:mono[0], utc=lambda:utc[0])
    start = c()
    mono[0] += 2
    utc[0] -= timedelta(seconds=4)
    assert c() == start+timedelta(seconds=2)
    mono[0] += 898
    assert c() == start+timedelta(seconds=900)
    utc[0] = start+timedelta(seconds=2000)
    assert c() == utc[0]
    utc[0] = start
    mono[0] += 1
    assert c() == start+timedelta(seconds=2001)
    rows = [json.loads(s) for s in (tmp_path/'clock.jsonl').read_text().splitlines()]
    assert rows[1]['wall_correction_seconds'] == -6
    assert len(rows) == 5 and rows[-1]['sequence'] == 4


@pytest.mark.parametrize('failure', ['monotonic_regression','nonfinite','naive','audit_missing','audit_deleted','audit_truncated'])
def test_clock_invalid_samples_and_audit_failure_fail_closed(tmp_path,failure):
    mono=[100.0];utc=[datetime(2026,12,6,tzinfo=timezone.utc)];aborted=[]
    path=tmp_path/'clock.jsonl'
    c=AuthorizationClock(path,monotonic=lambda:mono[0],utc=lambda:utc[0],on_failure=lambda:aborted.append(True))
    c()
    if failure=='monotonic_regression':mono[0]-=1
    if failure=='nonfinite':mono[0]=float('nan')
    if failure=='naive':utc[0]=utc[0].replace(tzinfo=None)
    if failure=='audit_missing':path.unlink();path.mkdir()
    if failure=='audit_deleted':path.unlink()
    if failure=='audit_truncated':path.write_text('')
    with pytest.raises(LiveAdmissionDenied,match='clock_or_audit'):c()
    assert aborted == [True]


@pytest.mark.parametrize('expiry', ['monotonic','forward_utc','wall_budget'])
def test_actual_task_session_rollback_tolerated_but_expiry_stops_batch(tmp_path,expiry):
    _,b,_=setup(tmp_path)
    mono=[100.0];b.clock=lambda:mono[0];b.started=mono[0]
    binding,s=b.open_task(b.bindings[0].case.task.task_id)
    issued=datetime.fromisoformat(s.authorization.issued_at)
    s._utc_clock.utc=lambda:issued-timedelta(seconds=4)
    mono[0]+=2
    b.enter_continue(binding,s,binding.checkpoint_ids[0])
    assert not s.failed and not b.failed and s.model_requests==0
    if expiry=='monotonic':mono[0]=100+900
    elif expiry=='forward_utc':s._utc_clock.utc=lambda:issued+timedelta(seconds=900)
    else:s.clock=lambda:s.started+900
    with pytest.raises(LiveAdmissionDenied):s.check()
    assert b.failed and s.failed and s.model_requests==0
    grant=json.loads((b.output/'authorization_clocks/00.grant.json').read_text())
    assert grant['issued_at']==s.authorization.issued_at and grant['expires_at']==s.authorization.expires_at


def test_clock_failure_stops_actual_parent(tmp_path):
    _,b,_=setup(tmp_path)
    _,s=b.open_task(b.bindings[0].case.task.task_id)
    s._utc_clock.path.unlink();s._utc_clock.path.mkdir()
    with pytest.raises(LiveAdmissionDenied):s.check()
    assert b.failed and s.failed and s.model_requests==0


def test_clock_restart_cannot_overwrite_prior_evidence(tmp_path):
    path=tmp_path/'clock.jsonl'
    c=AuthorizationClock(path);c();before=path.read_bytes()
    with pytest.raises(FileExistsError):AuthorizationClock(path)
    assert path.read_bytes()==before


def test_actual_sdk_wire_json_any_and_no_global_sdk_patch(tmp_path):
    c,b,_=setup(tmp_path)
    final=FinalAnswerTool()
    legacy=get_tool_json_schema(final)
    assert legacy['function']['parameters']['properties']['answer']['type']=='string'
    model=zero_send_model(b.settings,b.settings.workers[0])
    try:
        body=model._prepare_completion_kwargs(messages=[{'role':'user','content':'fixture'}],tools_to_call_from=[final])
        assert body['tools']==wire_tools([final])
        answer_schema=body['tools'][0]['function']['parameters']['properties']['answer']
        assert 'type' not in answer_schema
        assert body['tools'][0]['function']['parameters']['required']==['answer']
        for native in ({'nested':[1,True,None]}, [1], 'text', 1, 1.2, True, None):
            assert final.forward(answer=native)==native
        assert get_tool_json_schema(final)==legacy
        assert_wire_profile(model)
        model._prepare_completion_kwargs=lambda **kwargs:{}
        with pytest.raises(LiveAdmissionDenied,match='wire_profile_changed'):assert_wire_profile(model)
    finally:model.client.close()


class TypedAnswerOracle(PublicTrajectoryFixture):
    """Test-only expected-value oracle, never a production planner or Qwen input.

    Reuses the public tool script. Only the terminal answer is supplied from
    saved expected values, to exercise the original Verifier's positive path.
    Neither expected values nor reference steps are inserted into messages.
    """
    def __init__(self, *, stringify=False):
        super().__init__()
        _,_,cases=load_contract(ROOT)
        self.answers={c.task.task_id:c.task.expected['result'] for c in cases}
        self.stringify=stringify
        self.native_final_calls=0

    def transport(self,goal,worker,task_id):
        inner=super().transport(goal,worker,task_id)
        def handle(request):
            outgoing=json.loads(request.content)
            final=[t for t in outgoing['tools'] if t['function']['name']=='final_answer']
            assert len(final)==1
            schema=final[0]['function']['parameters']
            assert schema['required']==['answer'] and 'type' not in schema['properties']['answer']
            response=inner.handle_request(request)
            body=response.json()
            function=body['choices'][0]['message']['tool_calls'][0]['function']
            if function['name']=='final_answer':
                answer=self.answers[task_id]
                if self.stringify:answer=json.dumps(answer)
                else:assert isinstance(answer,dict);self.native_final_calls+=1
                function['arguments']=json.dumps({'answer':answer})
            return httpx2.Response(200,json=body)
        return httpx2.MockTransport(handle)


def test_native_object_positive_and_string_negative_through_same_production_path(tmp_path):
    for stringify in (False,True):
        oracle=TypedAnswerOracle(stringify=stringify)
        c,b,_=setup(tmp_path/str(stringify),run='typed_'+str(stringify).lower(),provider=oracle)
        row=c.run_task(b.bindings[0].case.task.task_id)
        assert not row['batch_must_stop'],row
        assert row['y_continue']==(0 if stringify else 1),row
        assert row['resources_released'] and row['source_unchanged']
        assert all(row['component']['restore_hashes'].values())


def test_all48_wire_conforming_oracle_covers_four_domains_and_seven_faults(tmp_path):
    oracle=TypedAnswerOracle()
    c,b,_=setup(tmp_path,run='typed_all48',provider=oracle)
    result=c.run()
    assert result['status']=='PASS',result['tasks'][-1]
    rows=result['tasks']
    assert len(rows)==48 and result['independent_continue_rollouts']==48
    assert len({r['planned_fault_type'] for r in rows})==7
    assert {r['domain'] for r in rows if r['y_continue']==1}=={r['domain'] for r in rows}
    assert oracle.native_final_calls==48
    assert all(r['resources_released'] and not r['research_dataset_eligible'] for r in rows)
    assert all(r['component']['first_input_exact'] and all(r['component']['restore_hashes'].values()) for r in rows)
    assert result['template_clusters']==24
    # Store a test receipt beneath pytest's private directory, never public data.
    (tmp_path/'typed_oracle_summary.json').write_text(json.dumps({
        'source_attempts':48,'real_qwen_calls':0,'oracle_only':True,
        'verifier_passes':sum(r['y_continue']==1 for r in rows),
        'checkpoints':result['checkpoint_count'],'all_resources_released':True}))


def test_source_to_continue_survives_observed_wall_clock_rollback(tmp_path,monkeypatch):
    oracle=TypedAnswerOracle()
    c,b,_=setup(tmp_path,run='rollback_pipeline',provider=oracle)
    observe=c._observe
    def rollback(*args,**kwargs):
        result=observe(*args,**kwargs)
        if args[-1]=='source' and result is not None:
            clock=b.active['session']._utc_clock
            original=clock.utc
            clock.utc=lambda:original()-timedelta(seconds=6)
        return result
    monkeypatch.setattr(c,'_observe',rollback)
    row=c.run_task(b.bindings[0].case.task.task_id)
    assert row['y_continue']==1 and not row['batch_must_stop'],row
    assert row['component']['first_input_exact'] and row['resources_released']
    rows=[json.loads(s) for s in (b.output/'authorization_clocks/00.jsonl').read_text().splitlines()]
    assert any(r['wall_correction_seconds'] < -5 for r in rows)


def test_v2_checkpoint_cannot_enter_new_v3_branch(tmp_path):
    import hashlib
    _,b,_=setup(tmp_path)
    binding,s=b.open_task(b.bindings[0].case.task.task_id)
    old='cp_'+hashlib.sha256(f'{b.run_id}:{binding.case.task.task_id}:exploratory-v2:0'.encode()).hexdigest()[:40]
    assert old != binding.checkpoint_ids[0]
    with pytest.raises(LiveAdmissionDenied,match='primary_id_changed'):
        b.enter_continue(binding,s,old)
    assert b.failed and not s.requests


def test_other_tool_schemas_unchanged_and_unknown_final_contract_rejected():
    from types import SimpleNamespace
    tool=SimpleNamespace(name='read_csv',description='fixture',inputs={'path':{'type':'string','description':'path'}})
    assert wire_tools([tool])==[get_tool_json_schema(tool)]
    wrong=SimpleNamespace(name='final_answer',description='fixture',inputs={'answer':{'type':'object','description':'answer'}})
    with pytest.raises(LiveAdmissionDenied,match='unrecognized_final_answer'):wire_tools([wrong])


def test_wire_profile_tampering_is_censored_before_mock_send(tmp_path,monkeypatch):
    from risk_agent.collection.exploratory_provider import ExploratoryProviderAdapter
    original=ExploratoryProviderAdapter.acquire
    def tampered(adapter):
        lease=original(adapter)
        prepare=lease.model._prepare_completion_kwargs
        lease.model._prepare_completion_kwargs=lambda **kwargs:prepare(**kwargs)
        return lease
    monkeypatch.setattr(ExploratoryProviderAdapter,'acquire',tampered)
    c,b,f=setup(tmp_path,run='schema_tamper')
    row=c.run_task(b.bindings[0].case.task.task_id)
    assert b.failed and row['batch_must_stop'] and row['y_continue'] is None
    assert not f.calls and row['resources_released']
