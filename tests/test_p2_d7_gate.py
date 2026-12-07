from pathlib import Path
from dataclasses import replace
from datetime import datetime,timedelta,timezone
import json,socket
import certifi,httpx2,pytest
from risk_agent.collection.saved_expansion_cases import load_saved_cases
from risk_agent.collection.exploratory_fixture import PublicTrajectoryFixture
from risk_agent.collection.d7_admission import open_offline_session,PRIMARY,BACKUP
from risk_agent.collection.d7_runner import D7Collector
from risk_agent.intervention.live_gate_authorization import NonceLedger,LiveAdmissionDenied
ROOT=Path(__file__).resolve().parents[1]
pytestmark=pytest.mark.timeout(90)

@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*a,**k):raise AssertionError('D7_OFFLINE_NO_NETWORK')
    monkeypatch.setattr(socket,'getaddrinfo',deny);monkeypatch.setattr(socket.socket,'connect',deny)
    monkeypatch.setenv('RISK_AGENT_API_KEY','d7-offline-test-only')
    monkeypatch.setenv('RISK_AGENT_CA_BUNDLE',certifi.where())

class Oracle(PublicTrajectoryFixture):
    """Test-only terminal-answer oracle, never included in a model prompt."""
    def __init__(self,answer,kind='valid'):
        super().__init__();self.answer=answer;self.kind=kind
    def transport(self,goal,worker,task_id):
        original=super().transport(goal,worker,task_id)
        def handle(request):
            body=json.loads(request.content)
            final=next(t['function']['parameters'] for t in body['tools'] if t['function']['name']=='final_answer')
            assert final['properties']['answer']['type']=='object' and final['additionalProperties'] is False
            response=original.handle_request(request);value=response.json()
            f=value['choices'][0]['message']['tool_calls'][0]['function']
            if self.kind in ('early_string','early_valid') or f['name']=='final_answer':
                answer=json.dumps(self.answer) if self.kind in ('string','early_string') else self.answer
                arguments={'answer':answer}
                if self.kind=='extra_argument':arguments['unexpected']=True
                f.update(name='final_answer',arguments=json.dumps(arguments))
            return httpx2.Response(200,json=value)
        return httpx2.MockTransport(handle)

def setup(tmp_path,task_id=PRIMARY,kind='valid',answer=None):
    cases=load_saved_cases(ROOT);case=next(c for c in cases if c.task.task_id==task_id)
    provider=Oracle(case.task.expected['result'] if answer is None else answer,kind)
    parent=open_offline_session(root=ROOT,output=tmp_path/'authorization',run_id='d7_fixture',task_id=task_id,
        ledger=NonceLedger(tmp_path/'nonce.sqlite3'))
    collector=D7Collector(batch=parent,directory=tmp_path/'collection',fixture_provider=provider)
    open_task=parent.open_task
    def aligned_fixture_identity(*args,**kwargs):
        binding,session=open_task(*args,**kwargs)
        proof=kwargs.get('prerequisites')
        if proof is not None:
            # Fixture identity and authorization must use the same logical UTC.
            # Independent datetime.now samples can diverge on this host when
            # UTC is corrected. This changes no production identity policy.
            now=session._utc_clock()
            proof['evidence']=replace(proof['evidence'],
                observed_at=(now-timedelta(seconds=1)).isoformat(),
                expires_at=(now+timedelta(hours=1)).isoformat())
        return binding,session
    parent.open_task=aligned_fixture_identity
    return collector,parent,provider

def test_positive_source_restore_continue(tmp_path):
    c,b,f=setup(tmp_path)
    result=c.run_single()
    assert result['status']=='OFFLINE_FIXTURE_POSITIVE',result
    assert result['verifier_passed'] and result['schema_valid']
    assert not result['research_dataset_eligible'] and not result['real_model_positive']
    assert result['checkpoint_count']==1 and result['resources_released']
    assert result['cost']['model_requests']==5
    assert b.closed and not b.failed and len(f.calls)==5
    handoff=json.loads((tmp_path/'authorization/budget_handoff.json').read_text())
    assert handoff['source_spent']['model_requests']==1
    assert handoff['continue_remaining']['model_requests']==9 and not handoff['budget_reset']
    assert all(result['component']['restore_hashes'].values()) and result['component']['first_input_exact']

@pytest.mark.parametrize('task_id',['iexp_file_manifest_report_crosscheck_001','iexp_logic_two_conversion_reconcile_001','iexp_api_inventory_order_route_001'])
def test_four_domain_mock_chains(tmp_path,task_id):
    c,b,f=setup(tmp_path,task_id)
    result=c.run_single()
    assert result['status']=='OFFLINE_FIXTURE_POSITIVE',result
    assert result['schema_valid'] and result['verifier_passed'] and result['source_restore_continue_wire_equal']
    assert result['resources_released'] and not result['research_dataset_eligible']

@pytest.mark.parametrize('kind',['string','early_string'])
def test_first_invalid_answer_stops_without_correction(tmp_path,kind):
    c,b,f=setup(tmp_path,kind=kind)
    result=c.run_single()
    assert result['status']=='STAGE3_FAILED' and result['primary_failure']=='OUTPUT_TYPE_ERROR',result
    assert result['first_invalid_final_stopped'] and result['resources_released']
    assert len(f.calls)==(1 if kind=='early_string' else 5)
    assert result['verifier_passed'] is False and not result['real_model_positive']


def test_correct_shape_wrong_value_fails_original_verifier(tmp_path):
    c,b,f=setup(tmp_path,answer={'wrong_public_group':999})
    result=c.run_single()
    assert result['schema_valid'] and result['verifier_passed'] is False
    assert result['primary_failure']=='OUTPUT_VALUE_ERROR' and result['status']=='STAGE3_FAILED'


def test_research_eligibility_cannot_be_enabled(tmp_path):
    c,b,f=setup(tmp_path);c.flags['research_dataset_eligible']=True
    with pytest.raises(ValueError,match='eligibility'):c.run_single()
    assert not f.calls


def test_live_open_requires_new_explicit_grant_before_state_or_network(tmp_path):
    from risk_agent.collection.d7_admission import open_live_session
    with pytest.raises(LiveAdmissionDenied,match='NEW_EXPLICIT'):
        open_live_session(root=ROOT,output=tmp_path/'live',run_id='d7_live',approval_reference='old-b2',
            approved_repository_commit='a'*40,approved_manifest_sha256='b'*64)
    assert not (tmp_path/'live').exists()

@pytest.mark.parametrize('answer',[
    {'first_m':'1','second_m':'2'},
    {'first_m':'1','second_m':'2','total_m':'3','extra':'x'},
    {'first_m':1,'second_m':'2','total_m':'3'},
    {'first_m':{'nested':'bad'},'second_m':'2','total_m':'3'},
    {'first_m':None,'second_m':'2','total_m':'3'},
])
def test_first_structural_error_is_terminal(tmp_path,answer):
    c,b,f=setup(tmp_path,'iexp_logic_two_conversion_reconcile_001',answer=answer)
    result=c.run_single()
    assert result['primary_failure']=='OUTPUT_SCHEMA_ERROR' and result['status']=='STAGE3_FAILED',result
    assert result['verifier_passed'] is False and not result['schema_valid']
    assert len(f.calls)==5 and result['resources_released']


def test_provider_failure_is_censored_and_never_retried(tmp_path):
    c,b,f=setup(tmp_path)
    calls=[]
    def transport(*args):
        def fail(request):calls.append(True);return httpx2.Response(503,json={'error':'fixture unavailable'})
        return httpx2.MockTransport(fail)
    f.transport=transport
    result=c.run_single()
    assert len(calls)==1 and result['primary_failure']=='INFRASTRUCTURE_CENSORING'
    assert result['resources_released'] and result['row']['y_continue'] is None
    assert b.failed and b.quota.receipt()['stopped']


def test_owned_client_release_failure_stops_gate(tmp_path,monkeypatch):
    from risk_agent.intervention.production_adapter import ResourceLease
    original=ResourceLease.close;leases=[]
    def fail(lease):
        if lease not in leases:leases.append(lease)
        lease.closed=True
        lease.errors.append({'resource':'provider_client','error_type':'InjectedCloseFailure'})
    monkeypatch.setattr(ResourceLease,'close',fail)
    c,b,f=setup(tmp_path)
    try:
        result=c.run_single()
        assert result['status']=='STAGE3_FAILED' and not result['resources_released'] and b.failed
    finally:
        for lease in leases:lease.model.client.close()


def test_d7_checkpoint_cannot_import_old_profile_id(tmp_path):
    c,b,f=setup(tmp_path)
    binding,s=b.open_task(b.bindings[0].case.task.task_id)
    old='cp_'+'a'*40
    with pytest.raises(LiveAdmissionDenied,match='checkpoint'):b.enter_continue(binding,s,old)
    assert b.failed and not f.calls


def test_source_finishes_without_checkpoint_cannot_be_called_restore_positive(tmp_path):
    c,b,f=setup(tmp_path,kind='early_valid');result=c.run_single()
    assert result['schema_valid'] and result['verifier_passed'] is True
    assert result['status']=='STAGE3_FAILED' and result['primary_failure']=='NO_ELIGIBLE_CHECKPOINT'
    assert result['checkpoint_count']==0 and len(f.calls)==1 and result['resources_released']


def test_extra_outer_argument_cannot_be_positive_even_when_inner_answer_is_correct(tmp_path):
    c,b,f=setup(tmp_path,kind='extra_argument');result=c.run_single()
    assert result['status']=='STAGE3_FAILED' and result['primary_failure']=='OUTPUT_SCHEMA_ERROR'
    assert result['first_invalid_final_stopped'] and not result['answer_contract_valid']
    assert not result['real_model_positive'] and len(f.calls)==5

@pytest.mark.parametrize('batch_size',[2,3])
def test_source_tool_batch_reservation_preserves_continue_minimum(tmp_path,batch_size):
    c,b,f=setup(tmp_path);original=f.transport
    def transport(*args):
        inner=original(*args)
        def handle(request):
            response=inner.handle_request(request);body=response.json()
            calls=body['choices'][0]['message']['tool_calls']
            if f.index[args[2]]==1:
                for i in range(1,batch_size):
                    calls.append({'id':f'source-extra-{i}','type':'function','function':{'name':'read_csv','arguments':json.dumps({'path':'data/b.csv'})}})
            return httpx2.Response(200,json=body)
        return httpx2.MockTransport(handle)
    f.transport=transport
    result=c.run_single()
    if batch_size==2:
        assert result['status']=='OFFLINE_FIXTURE_POSITIVE',result
        handoff=json.loads((tmp_path/'authorization/budget_handoff.json').read_text())
        assert handoff['source_spent']['tool_calls']==2 and handoff['continue_remaining']['tool_calls']==10
    else:
        assert result['status']=='STAGE3_FAILED' and result['primary_failure']=='SOURCE_PHASE_TOOL_LIMIT_EXHAUSTION',result
        assert len(f.calls)==1 and result['cost']['tool_calls']==0 and result['resources_released']
