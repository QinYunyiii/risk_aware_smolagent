import json
from pathlib import Path
import httpx2
import pytest

from risk_agent.agent import agent_factory
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from risk_agent.intervention.production_adapter import MockProductionExecutionConfig,ResourceLease
from risk_agent.intervention.model_backed_schema import Action,InputContractViolation
from risk_agent.benchmark.verifier import DeterministicVerifier
from risk_agent.checkpoint import CheckpointManager
from production_adapter_helpers import ROOT,setup


@pytest.fixture(scope='module')
def bindings(tmp_path_factory):return load_pilot_bindings(ROOT,tmp_path_factory.mktemp('lifecycle_binding')/'tasks')


def sdk_response(name='final_answer',arguments=None,usage=True):
    return {'id':'offline-lifecycle-response','object':'chat.completion','created':1,'model':'Qwen/Qwen3-8B',
        'choices':[{'index':0,'finish_reason':'tool_calls','message':{'role':'assistant','content':None,'tool_calls':[
            {'id':'offline-new-tool','type':'function','function':{'name':name,'arguments':json.dumps(arguments or {'answer':'wrong'})}}]}}],
        **({'usage':{'prompt_tokens':64,'completion_tokens':24,'total_tokens':88}} if usage else {})}


@pytest.mark.parametrize('scenario',['200','401','429','503','ReadTimeout','ConnectTimeout','incomplete','missing_usage'])
def test_each_sdk_outcome_has_one_attempt_and_closes_pool(bindings,tmp_path,scenario):
    attempts=[]
    def handler(request):
        attempts.append(1)
        if scenario in ('ReadTimeout','ConnectTimeout'):
            error=httpx2.ReadTimeout if scenario=='ReadTimeout' else httpx2.ConnectTimeout
            raise error('offline simulated transport timeout',request=request)
        if scenario in ('401','429','503'):return httpx2.Response(int(scenario),json={'error':{'message':'offline failure','type':'fixture'}})
        if scenario=='incomplete':return httpx2.Response(200,json={'id':'incomplete','choices':[]})
        return httpx2.Response(200,json=sdk_response(usage=scenario!='missing_usage'))
    b,adapter,runner,_=setup(tmp_path,bindings[0],handler)
    result=runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
    assert attempts==[1] and all(c.is_closed for c in adapter.http_clients)
    assert len(adapter.wire_records)==1
    wire=adapter.wire_records[0]
    if scenario in ('incomplete','missing_usage'):
        assert wire['http_status']==200 and wire['raw_response_snapshot']
    if scenario in ('ReadTimeout','ConnectTimeout'):
        assert wire['transport_error_type']==scenario and wire['http_status'] is None
    assert result['resource_release']['owned'] and not result['resource_release']['cleanup_errors']
    if scenario!='200':assert result['status']=='INFRASTRUCTURE_CENSORING' and result['y'] is None,result


def test_provider_constructor_failure_closes_captured_http_pool_and_preserves_error(bindings,tmp_path,monkeypatch):
    b,adapter,runner,_=setup(tmp_path,bindings[0])
    def fail(**kwargs):raise RuntimeError('offline SDK constructor failure')
    monkeypatch.setattr(agent_factory,'OpenAIServerModel',fail)
    with pytest.raises(RuntimeError,match='SDK constructor failure'):
        runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
    assert adapter.http_clients and all(c.is_closed for c in adapter.http_clients)


def test_binding_failure_has_no_client_to_leak(bindings,tmp_path):
    b,adapter,runner,_=setup(tmp_path,bindings[0]);b.record['taskspec_hash']='0'*64
    with pytest.raises(InputContractViolation):runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
    assert not adapter.http_clients


def test_restore_exception_closes_new_owned_client(bindings,tmp_path,monkeypatch):
    b,adapter,runner,_=setup(tmp_path,bindings[0])
    def fail(*args,**kwargs):raise OSError('offline restore failure')
    monkeypatch.setattr(CheckpointManager,'restore_v2',fail)
    result=runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
    assert result['y'] is None and result['resource_release']['closed']
    assert 'restore failure' in result['reason'] and all(c.is_closed for c in adapter.http_clients)


def test_verifier_exception_is_censored_and_pool_closed(bindings,tmp_path,monkeypatch):
    b,adapter,runner,_=setup(tmp_path,bindings[0])
    def fail(*args,**kwargs):raise RuntimeError('offline verifier failure')
    monkeypatch.setattr(DeterministicVerifier,'verify',fail)
    result=runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
    assert result['status']=='INFRASTRUCTURE_CENSORING' and result['y'] is None
    assert result['resource_release']['closed'] and result['outcome']['verifier_error']


def test_borrowed_provider_is_not_closed_by_runner(bindings,tmp_path):
    b,adapter,runner,_=setup(tmp_path,bindings[0]);owned=adapter.acquire()
    borrowed=ResourceLease(owned.model,owned=False)
    try:
        result=runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig(),borrowed_lease=borrowed)
        assert result['y']==1 and not result['client_closed']
        assert result['resource_release']['external_client_preserved']
        assert all(not c.is_closed for c in adapter.http_clients)
    finally:owned.close()


def test_client_close_failure_is_independent_and_censors_execution_success(bindings,tmp_path,monkeypatch):
    b,adapter,runner,_=setup(tmp_path,bindings[0]);original=adapter.acquire;cleanup=[]
    def bad():
        lease=original();cleanup.append(lease.model.client.close)
        def fail():raise RuntimeError('offline close failure')
        lease.model.client.close=fail;return lease
    monkeypatch.setattr(adapter,'acquire',bad)
    try:
        result=runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
        assert result['status']=='INFRASTRUCTURE_CENSORING' and result['y'] is None
        assert result['resource_release']['cleanup_errors'][0]['resource']=='provider_client'
    finally:
        for close in cleanup:close()  # Only this test's pool, not a controller retry.


def test_interrupted_stream_and_cleanup_error_preserve_primary_exception(bindings,tmp_path,monkeypatch):
    from risk_agent.collection.output_contract import CheckpointableToolCallingAgent
    b,adapter,runner,_=setup(tmp_path,bindings[0]);closed=[]
    class BrokenStream:
        def __iter__(self):return self
        def __next__(self):raise RuntimeError('primary stream interruption')
        def close(self):closed.append(True);raise RuntimeError('secondary stream close failure')
    monkeypatch.setattr(CheckpointableToolCallingAgent,'resume',lambda *a,**kw:BrokenStream())
    result=runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
    assert result['y'] is None and 'primary stream interruption' in result['reason']
    assert closed and result['resource_release']['cleanup_errors'][0]['resource']=='agent_stream'
    assert all(c.is_closed for c in adapter.http_clients)


def test_safety_veto_before_write_still_closes_client(bindings,tmp_path):
    def handler(request):return httpx2.Response(200,json=sdk_response('update_order',{
        'order_id':'order-83022','expected_status':'pending','new_status':'processing','idempotency_key':''}))
    b,adapter,runner,_=setup(tmp_path,bindings[0],handler)
    result=runner.run_bound_checkpoint(b,Action.REPLAN,adapter,MockProductionExecutionConfig())
    assert result['status']=='SAFETY_VETO' and result['y'] is None
    assert result['final_tool_history_length']==result['initial_tool_history_length']
    assert all(c.is_closed for c in adapter.http_clients)


def test_budget_exhaustion_closes_client_without_provider_attempt(bindings,tmp_path,monkeypatch):
    from risk_agent.collection.continue_acceptance import AcceptanceRecordingModel
    b,adapter,runner,provider=setup(tmp_path,bindings[0]);original=AcceptanceRecordingModel.generate
    def elapsed(self,*args,**kwargs):self.task_started-=901;return original(self,*args,**kwargs)
    monkeypatch.setattr(AcceptanceRecordingModel,'generate',elapsed)
    result=runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
    assert result['status']=='BUDGET_EXHAUSTION' and result['y']==0
    assert not provider.requests and all(c.is_closed for c in adapter.http_clients)


def test_tool_execution_error_keeps_its_category_and_releases_pool(bindings,tmp_path):
    attempts=[]
    def handler(request):
        attempts.append(1)
        payload=sdk_response('nonexistent_tool',{'value':1}) if len(attempts)==1 else sdk_response()
        payload['choices'][0]['message']['tool_calls'][0]['id']=f'offline-{len(attempts)}'
        return httpx2.Response(200,json=payload)
    b,adapter,runner,_=setup(tmp_path,bindings[0],handler)
    result=runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
    assert result['status']=='TOOL_EXECUTION_FAILURE' and result['y']==0
    assert attempts==[1,1] and all(c.is_closed for c in adapter.http_clients)


def test_source_changed_during_rollout_is_blocked_and_owned_client_closed(bindings,tmp_path):
    b,adapter,runner,provider=setup(tmp_path,bindings[0])
    original=provider.__call__
    def handler(request):
        response=original(request)
        (b.checkpoint.checkpoint_path/'runtime/tool_history.json').write_text('[]')
        return response
    adapter.transport=httpx2.MockTransport(handler)
    with pytest.raises(InputContractViolation,match='source_checkpoint_hash_mismatch'):
        runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
    assert all(c.is_closed for c in adapter.http_clients)


def test_constructor_cleanup_failure_does_not_mask_original_error(bindings,tmp_path,monkeypatch):
    b,adapter,runner,_=setup(tmp_path,bindings[0]);original_close=httpx2.Client.close
    def init_fail(**kwargs):raise RuntimeError('primary constructor error')
    def close_fail(self):raise RuntimeError('secondary close error')
    monkeypatch.setattr(agent_factory,'OpenAIServerModel',init_fail)
    monkeypatch.setattr(httpx2.Client,'close',close_fail)
    try:
        with pytest.raises(RuntimeError,match='primary constructor error'):
            runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
        assert adapter.constructor_cleanup_failures[0]['primary_exception_preserved']
    finally:
        for client in adapter.http_clients:original_close(client)
