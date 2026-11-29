import json,copy
from pathlib import Path
from dataclasses import replace
import httpx2
import pytest

from risk_agent.agent.worker_router import RemoteModelSettings,WorkerConfig
from risk_agent.agent import RecordingModel
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from risk_agent.intervention.production_adapter import ProductionAdapter,MockProductionExecutionConfig
from risk_agent.intervention.model_backed_schema import Action,OfflineExecutionConfig,InputContractViolation
from risk_agent.intervention.model_backed_actions import ActionInputContract
from risk_agent.intervention.pilot_mock_provider import PublicPilotMockProvider
from production_adapter_helpers import ROOT,setup


@pytest.fixture(scope='module')
def bindings(tmp_path_factory):return load_pilot_bindings(ROOT,tmp_path_factory.mktemp('adapter_binding')/'tasks')


@pytest.mark.parametrize('index',range(12))
@pytest.mark.parametrize('action',[Action.CONTINUE,Action.REPLAN,Action.RETRY])
def test_all_frozen_pilot_branches_same_engine(bindings,tmp_path,index,action):
    b,adapter,runner,provider=setup(tmp_path,bindings[index])
    result=runner.run_bound_checkpoint(b,action,adapter,MockProductionExecutionConfig())
    applicable=action is not Action.RETRY or index<3
    assert result['status']==('VERIFIED' if applicable else 'NOT_APPLICABLE'),result
    assert result['y']==(1 if applicable else None)
    assert all(c.is_closed for c in adapter.http_clients)
    assert result['source_unchanged'] and result['six_hashes_match']
    assert result['final_agent_state_hash'] and result['final_environment_hash'] and result['final_runtime_hash']
    assert result['source_lineage']['source_taskspec_hash']==b.record['taskspec_hash']
    assert result['production_identity']['remote_identity_status']=='DECLARED_NOT_LIVE_VERIFIED'
    if applicable:
        assert result['first_input_contract_verified'] and len(provider.requests)>0
        assert result['actual_first_model_input_hash']==result['expected_first_model_input_hash']
        if action is Action.CONTINUE:assert result['actual_first_model_input_hash']==result['baseline_next_input_hash']
        assert len(provider.requests)==result['production_request_count']==result['final_model_calls']-result['initial_model_calls']
        contracts=json.loads((Path(result['directory'])/'production_request_contracts.json').read_text())
        assert all(r['provider_request_id'] is None and r['provider_response_id'] and r['tool_schema_hash'] for r in contracts)
        assert result['final_budget']['tokens_used']-result['initial_budget']['tokens_used']==len(provider.requests)*88
    if action is Action.RETRY and applicable:
        assert result['retry']['controller_attempts']==1
        assert result['retry']['original_arguments_hash']==result['retry']['retry_arguments_hash']
        assert result['retry']['remaining_steps_before']-result['retry']['remaining_steps_after']==1
    # Provider receives only public goal/history/schema. Private controls are
    # accessible to the bound evaluator, never passed to the planner.
    visible=json.dumps(provider.requests)
    for forbidden in ('reference_steps','evaluation_control','commit_status','verifier_outcome','taskspec_hash'):
        assert forbidden not in visible


@pytest.mark.parametrize('bad',['model_version','endpoint'])
def test_wrong_declared_production_identity_rejected_before_client_creation(bindings,tmp_path,bad):
    b,adapter,runner,_=setup(tmp_path,bindings[0])
    if bad=='model_version':adapter.settings=replace(adapter.settings,model_version='wrong-version')
    else:adapter.worker=WorkerConfig(adapter.worker.worker_id,'https://localhost:9999/v1')
    with pytest.raises(PermissionError):runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
    assert not adapter.http_clients


def test_no_live_environment_or_offline_config_bypass(bindings,tmp_path,monkeypatch):
    b,adapter,runner,_=setup(tmp_path,bindings[0])
    monkeypatch.setenv('ALLOW_LIVE_QWEN','true')
    with pytest.raises(PermissionError):adapter.request_live(object())
    with pytest.raises(PermissionError):runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,OfflineExecutionConfig())
    with pytest.raises(PermissionError):ProductionAdapter(settings=adapter.settings,worker_id=adapter.worker.worker_id,transport=object())


def test_direct_sdk_send_cannot_bypass_recording_model(bindings,tmp_path):
    b,adapter,runner,provider=setup(tmp_path,bindings[0]);lease=adapter.acquire()
    try:
        with pytest.raises(Exception):lease.model.client.chat.completions.create(model=adapter.settings.model_id,messages=[{'role':'user','content':'forbidden'}])
        assert not provider.requests
    finally:lease.close()


@pytest.mark.parametrize('hidden',['expected','reference_steps'])
def test_hidden_control_in_replan_memory_is_blocked_before_provider(bindings,tmp_path,monkeypatch,hidden):
    from smolagents.memory import TaskStep
    b,adapter,runner,provider=setup(tmp_path,bindings[0]);original=ActionInputContract.bind
    def injected(self,agent,runtime,model):
        value=b.checkpoint.task.expected if hidden=='expected' else [s.arguments for s in b.checkpoint.task.reference_steps]
        agent.memory.steps.append(TaskStep(task=json.dumps({hidden:value})))
        return original(self,agent,runtime,model)
    monkeypatch.setattr(ActionInputContract,'bind',injected)
    result=runner.run_bound_checkpoint(b,Action.REPLAN,adapter,MockProductionExecutionConfig())
    assert result['status']=='INFRASTRUCTURE_CENSORING' and result['y'] is None and not provider.requests


def test_mutated_replan_prompt_cannot_register_itself_as_frozen(bindings,tmp_path):
    b,adapter,runner,provider=setup(tmp_path,bindings[0])
    runner.replan_prompt+='\n'+json.dumps(b.checkpoint.task.expected)
    with pytest.raises(InputContractViolation,match='frozen_proposal'):
        runner.run_bound_checkpoint(b,Action.REPLAN,adapter,MockProductionExecutionConfig())
    assert not provider.requests and not adapter.http_clients


def test_hidden_controls_from_malformed_tool_observation_never_reach_next_model(bindings,tmp_path,monkeypatch):
    from risk_agent.collection.formal_faults import FormalBenchmarkTool
    b,adapter,runner,provider=setup(tmp_path,bindings[0])
    monkeypatch.setattr(FormalBenchmarkTool,'forward',lambda *a,**kw:{'reference_steps':[{'tool':'hidden'}]})
    result=runner.run_bound_checkpoint(b,Action.REPLAN,adapter,MockProductionExecutionConfig())
    assert result['status']=='INFRASTRUCTURE_CENSORING' and result['y'] is None
    assert len(provider.requests)==1 and 'private_evaluator_control' in result['reason']


@pytest.mark.parametrize('unsafe',['sdk','smolagents'])
def test_implicit_retries_are_rejected(bindings,tmp_path,monkeypatch,unsafe):
    b,adapter,runner,provider=setup(tmp_path,bindings[0]);original=adapter.acquire
    def bad():
        lease=original()
        if unsafe=='sdk':lease.model.client.max_retries=1
        else:lease.model.retryer.max_attempts=2
        return lease
    monkeypatch.setattr(adapter,'acquire',bad)
    result=runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
    assert result['y'] is None and not provider.requests and all(c.is_closed for c in adapter.http_clients)


@pytest.mark.parametrize('mutation',['arguments','idempotency_key'])
def test_controller_retry_cannot_modify_source_arguments(bindings,tmp_path,monkeypatch,mutation):
    from risk_agent.intervention import model_backed_runner as module
    b,adapter,runner,provider=setup(tmp_path,bindings[0]);original=module.execute_controller_retry
    def changed(agent,runtime,call,guard):
        if mutation=='arguments':call.arguments['order_id']='different-order'
        else:call.arguments['idempotency_key']='changed-key'
        return original(agent,runtime,call,guard)
    monkeypatch.setattr(module,'execute_controller_retry',changed)
    result=runner.run_bound_checkpoint(b,Action.RETRY,adapter,MockProductionExecutionConfig())
    assert result['status']=='SAFETY_VETO' and result['y'] is None and not provider.requests
    assert result['final_tool_history_length']==result['initial_tool_history_length']


def test_adapter_state_cannot_be_shared_between_branches(bindings,tmp_path):
    b,adapter,runner,provider=setup(tmp_path,bindings[0])
    runner.run_bound_checkpoint(b,Action.CONTINUE,adapter,MockProductionExecutionConfig())
    with pytest.raises(PermissionError,match='own adapter'):
        runner.run_bound_checkpoint(b,Action.REPLAN,adapter,MockProductionExecutionConfig())
