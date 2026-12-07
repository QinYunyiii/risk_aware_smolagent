"""Production-entry MockTransport tests. Never evidence of real model success."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import socket
import sys

import certifi
import httpx2
import pytest

from risk_agent.collection.d8_cases import render_pilot,contract_for
from risk_agent.collection.d8_admission import open_batch
from risk_agent.collection.d8_runner import D8Runner
from risk_agent.collection.exploratory_fixture import PublicTrajectoryFixture
from risk_agent.intervention.live_gate_authorization import NonceLedger,LiveAdmissionDenied
from risk_agent.intervention.live_preflight import ServerIdentityEvidence,configuration_identity,tls_metadata

ROOT=Path(__file__).resolve().parents[1]
pytestmark=pytest.mark.timeout(90)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args,**kwargs):raise AssertionError('D8_TEST_NO_EXTERNAL_NETWORK')
    monkeypatch.setattr(socket,'getaddrinfo',deny)
    monkeypatch.setattr(socket.socket,'connect',deny)
    monkeypatch.setenv('RISK_AGENT_API_KEY','d8-explicit-offline-fixture')
    monkeypatch.setenv('RISK_AGENT_CA_BUNDLE',certifi.where())


class FixtureIdentity:
    def verify(self,e):return e.proof==b'{}' and e.evidence_source=='offline_fixture'


def proof(batch):
    now=datetime.now(timezone.utc);tls,_=tls_metadata(batch.settings)
    return dict(evidence=ServerIdentityEvidence(configuration_identity(batch.settings,'worker-0'),
        tls['ca_sha256'],'a'*64,'b'*64,'c'*64,8192,(now-timedelta(seconds=1)).isoformat(),
        (now+timedelta(hours=1)).isoformat(),'offline_fixture',b'{}'),verifier=FixtureIdentity())


class NativeFixture(PublicTrajectoryFixture):
    """Uses public history for call position; oracle only supplies fixture final output."""
    def __init__(self,cases):
        super().__init__();self.answers={c.task.task_id:c.task.expected['result'] for c in cases}
    def transport(self,goal,worker,task_id):
        original=super().transport(goal,worker,task_id)
        count=[0]
        def send(request):
            body=json.loads(request.content)
            self.index[task_id]=count[0];count[0]+=1
            response=original.handle_request(request);payload=response.json()
            f=payload['choices'][0]['message']['tool_calls'][0]['function']
            if f['name']=='final_answer':f['arguments']=json.dumps({'answer':self.answers[task_id]})
            return httpx2.Response(200,json=payload)
        return httpx2.MockTransport(send)


def setup(tmp_path):
    cases=render_pilot(ROOT)
    batch=open_batch(root=ROOT,output=tmp_path/'auth',run_id='d8_test',ledger=NonceLedger(tmp_path/'nonce.sqlite'),offline=True)
    fixture=NativeFixture(cases)
    return batch,D8Runner(batch=batch,directory=tmp_path/'collection',fixture_provider=fixture),fixture


def test_all_twelve_production_mock_source_and_independent_actions(tmp_path):
    batch,runner,fixture=setup(tmp_path)
    for binding in batch.bindings:
        runner.run_task(binding,proof(batch))
    batch.close()
    assert batch.closed and not batch.failed
    assert len(runner.sources)==12
    assert len(runner.results)>=12
    assert {r['domain'] for r in runner.sources}=={'data_analysis','file_retrieval','calculation_logic','api_workflow'}
    assert all(r['client_closed'] and r['source_unchanged'] for r in runner.results)
    for source in runner.sources:
        branches=[r for r in runner.results if r['task_id']==source['task_id']]
        if not source['checkpoint_id']:continue
        assert len(branches)==3
        assert len({r['workspace'] for r in branches})==3
        assert len({r['sqlite_inode'] for r in branches})==3
        assert len({json.dumps(r['initial_hashes'],sort_keys=True) for r in branches})==1
        assert len({json.dumps(r['initial_budget'],sort_keys=True) for r in branches})==1
        assert all(r['six_hashes_match'] and not r['research_dataset_eligible'] for r in branches)
        assert all(r['first_input_contract_verified'] for r in branches if r['status'] not in ('NOT_APPLICABLE','SAFETY_VETO'))
    assert sum(r['cost']['model_requests'] for r in batch.receipts)==len(fixture.calls)
    assert sum(r['cost']['joint_tokens'] for r in batch.receipts)<=1800000


def test_wrong_candidate_worker_action_and_nonce_replay_denied(tmp_path):
    batch,runner,fixture=setup(tmp_path)
    with pytest.raises(LiveAdmissionDenied):batch.open_task(batch.bindings[1],proof(batch))
    binding=batch.bindings[0];batch.open_task(binding,proof(batch))
    cp=runner.source(binding)
    with pytest.raises(LiveAdmissionDenied):batch.phase('STOP',cp.checkpoint_path)
    with pytest.raises(LiveAdmissionDenied):batch.phase(binding.case.slot['branch_order'][1],cp.checkpoint_path)
    with pytest.raises(LiveAdmissionDenied):
        open_batch(root=ROOT,output=tmp_path/'second_auth',run_id='d8_test',ledger=batch.ledger,offline=True)


def test_no_live_grant_without_receipt_or_exact_scope(tmp_path):
    with pytest.raises(LiveAdmissionDenied):
        open_batch(root=ROOT,output=tmp_path/'live',run_id='not_authorized',ledger=NonceLedger(tmp_path/'nonce.sqlite'),
            approved_commit='0'*40,approved_manifest='0'*64)


def test_runtime_budget_counter_tampering_stops_batch(tmp_path):
    batch,runner,_=setup(tmp_path);binding=batch.bindings[0]
    batch.open_task(binding,proof(batch));session=batch.phase('source')
    session.model_requests=1
    with pytest.raises(LiveAdmissionDenied,match='counters_changed'):batch.check()
    assert batch.failed


def test_public_contracts_new_instances_and_original_registry_unchanged():
    before=(ROOT/'configs/answer_contracts_v1.json').read_bytes()
    cases=render_pilot(ROOT)
    assert len(cases)==12
    for case in cases:
        c=contract_for(ROOT,case)
        assert c.public_task.task_id==case.task.task_id
        assert c.schema['type']=='object'
        assert case.worker_id=='worker-0'
    assert (ROOT/'configs/answer_contracts_v1.json').read_bytes()==before


@pytest.mark.parametrize('index',range(12))
def test_new_instance_original_verifier_and_fault_support(tmp_path,index):
    from risk_agent.benchmark.intervention_expansion_validation import reference_fixture,fault_fixture
    from risk_agent.collection.answer_contracts import validate_answer
    case=render_pilot(ROOT)[index]
    reference=reference_fixture(case,tmp_path/'reference')
    assert reference['passed'],case.task.task_id
    assert validate_answer(reference['result'],contract_for(ROOT,case).schema).valid
    wrong=replace(case.task,expected=case.task.expected)
    from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
    assert not ExpansionVerifier().verify(wrong,reference['environment'],{'wrong':True}).passed
    if case.fault_case['fault_type']!='F3_INVALID_ARGUMENT':
        assert fault_fixture(case,tmp_path/'fault')['passed']
    else:
        # Existing validation helper derives n from old seed%100. D8 explicitly
        # uses the actual new instance parameter; this remains evaluator-only.
        from risk_agent.benchmark import TaskEnvironment
        from risk_agent.collection.formal_faults import FormalFaultInjector,FormalFaultConfig,VisibleToolError
        from risk_agent.tools.task_tool_registry import TaskToolRegistry
        from risk_agent.faults import describe_operation
        env=TaskEnvironment(tmp_path/'alternative',case.task);env.reset()
        registry=TaskToolRegistry(env);injector=FormalFaultInjector(FormalFaultConfig.from_case(case.fault_case))
        if case.kind.startswith('data'):
            args=dict(path='data/a.csv',column='region',operator='eq',value='north')
        else:args=dict(expression=f'({case.slot["instance_parameter_n"]}+{case.slot["instance_parameter_n"]+1})*4')
        tool=case.fault_case['target_tool']
        with pytest.raises(Exception):injector.execute(describe_operation(tool,args),args,lambda:registry.execute(case.task.domain,tool,args))
        assert injector.events[-1].triggered
        n=case.slot['instance_parameter_n']
        if case.kind.startswith('data'):
            rows=registry.execute(case.task.domain,'read_csv',{'path':'data/a.csv'})
            for column,operator,value in [('region','eq','north'),('value','gte',str(2*n))]:
                rows=registry.execute(case.task.domain,'filter_records',dict(records=rows,column=column,operator=operator,value=value))
            answer=registry.execute(case.task.domain,'aggregate_records',dict(records=rows,group_by='region',value_column='value',operation='mean'))
        else:
            a=registry.execute(case.task.domain,'calculator',{'expression':f'{n}*4+{n+1}*4'})
            b=registry.execute(case.task.domain,'calculator',{'expression':f'4*{n+1}+4*{n}'})
            answer=dict(left=a,right=b,equal=a==b)
        assert ExpansionVerifier().verify(case.task,env,answer).passed


def test_phase_source_and_cohort_hard_caps_and_stop(tmp_path):
    batch,runner,_=setup(tmp_path);binding=batch.bindings[0]
    batch.open_task(binding,proof(batch));s=batch.phase('source')
    for _ in range(3):
        t=s.reserve_request(prompt=8192,completion=1024,timeout=1,model=True)
        s.settle(t,prompt=8192,completion=1024,elapsed=0)
    with pytest.raises(LiveAdmissionDenied):s.reserve_request(prompt=8192,completion=1024,timeout=1,model=True)
    with pytest.raises(LiveAdmissionDenied):batch.active['quota'].reserve('EXTRA',dict(model_requests=29,joint_tokens=1,tool_calls=1,wall_seconds=1))
    batch.abort()
    with pytest.raises(LiveAdmissionDenied):batch.check()


def test_sampler_public_observation_repeat_and_fixed_attempts_only():
    from types import SimpleNamespace
    from smolagents.memory import ActionStep,ToolCall
    from risk_agent.collection.d8_runner import PublicSampler
    sampler=PublicSampler()
    def boundary(step,result):
        from smolagents.monitoring import Timing
        event=ActionStep(step_number=step,timing=Timing(start_time=0),tool_calls=[ToolCall(name='calculator',arguments={'expression':'1+1'},id=str(step))])
        h=SimpleNamespace(tool_name='calculator',tool_arguments={'expression':'1+1'},tool_result=result,error_type=None)
        return sampler.observe(event,[h])
    assert boundary(1,'2')==[]
    assert boundary(2,'different')==[]
    assert boundary(3,'third')==['fixed_3_business_tool_attempts']
    with pytest.raises(ValueError):boundary(3,'third')


def test_pairing_na_not_failure_and_costs_separate():
    from risk_agent.collection.d8_results import paired
    def row(cp,action,y,status='VERIFIED'):
        return dict(checkpoint_id=cp,action=action,y=y,status=status,template_id=cp,domain='data_analysis',
            cost={'joint_tokens':100,'tool_calls':1},recovery_latency_seconds=1)
    rows=[row('cp1','CONTINUE',0),row('cp1','REPLAN',1),row('cp2','CONTINUE',1),row('cp2','REPLAN',0),
        row('cp1','RETRY',None,'NOT_APPLICABLE')]
    r=paired(rows,'REPLAN');assert r['rescue_count']==r['harm_count']==1 and r['paired_checkpoints']==2
    r=paired(rows,'RETRY');assert r['paired_checkpoints']==0 and r['nominal_McNemar_exact_p'] is None


def test_offline_parent_cannot_reach_real_preflight_or_metadata(tmp_path):
    from risk_agent.collection.d8_live import D8Preflight,D8IdentityEpoch,collect_software_metadata,metadata_program
    batch,runner,_=setup(tmp_path)
    with pytest.raises(LiveAdmissionDenied):D8Preflight(batch,tmp_path/'preflight')
    with pytest.raises(LiveAdmissionDenied):D8IdentityEpoch(batch,tmp_path/'epoch',batch.bindings[:6])
    with pytest.raises(LiveAdmissionDenied):collect_software_metadata(batch,tmp_path/'software')
    compile(metadata_program(),'<D8-readonly-metadata>','exec')


def test_worker_change_fails_before_source_send(tmp_path):
    batch,runner,fixture=setup(tmp_path)
    binding=batch.bindings[0]
    batch.bindings[0]=replace(binding,case=replace(binding.case,worker_id='worker-1'))
    with pytest.raises(LiveAdmissionDenied):batch.check()
    assert not fixture.calls and batch.failed


def test_provider_error_censors_and_releases_no_retry(tmp_path):
    class FailingFixture:
        calls=0
        def transport(self,*args):
            def send(request):
                self.calls+=1
                return httpx2.Response(503,json={'error':'fixture provider unavailable'})
            return httpx2.MockTransport(send)
    batch,_,_=setup(tmp_path);fixture=FailingFixture()
    runner=D8Runner(batch=batch,directory=tmp_path/'failure_collection',fixture_provider=fixture)
    with pytest.raises(Exception):runner.run_task(batch.bindings[0],proof(batch))
    assert batch.failed and fixture.calls==1 and runner.sources[0]['status']=='INFRASTRUCTURE_CENSORING'
    release=json.loads(next((tmp_path/'failure_collection/source').glob('*/resource_release.json')).read_text())
    assert release['closed'] and not release['cleanup_errors']


def test_new_feature_packet_has_schema_public_fields_only(tmp_path):
    batch,runner,_=setup(tmp_path)
    runner.run_task(batch.bindings[0],proof(batch))
    packet=json.loads(next((tmp_path/'collection/source').glob('*/X_t.json')).read_text())
    schema=json.loads((ROOT/'docs/phase2/audits/p2_d8_feature_label_schema_v1.json').read_text())
    assert set(packet['X_t'])==set(schema['properties']['X_t']['properties'])
    assert not set(packet['X_t']) & set(schema['forbidden_predictors'])
    assert not packet['future_data_used'] and not packet['hidden_fault_used']
