"""Final status, termination and label must agree without changing success rules."""
import pytest

from risk_agent.agent import ModelRequestRejected
from risk_agent.collection.continue_acceptance import AcceptanceRecordingModel
from risk_agent.intervention.model_backed_runner import budget_rejection
from risk_agent.intervention.model_backed_schema import Action
from risk_agent.intervention.offline_provider import OfflineScriptedModel, tool_message
from risk_agent.intervention.offline_checkpoint_fixture import capture_offline_fixture
from smolagents.monitoring import TokenUsage
from model_backed_helpers import source, select, branch, finish


def assert_budget(result):
    assert result['status']=='BUDGET_EXHAUSTION',result
    assert result['termination']=='budget_exhaustion' and result['y']==0,result
    assert result['outcome']['failure_category']=='budget_exhaustion',result


def test_retry_step_budget_not_overwritten_by_verifier(tmp_path):
    cp,case=source(tmp_path,select('logic_scaled_piecewise_chain'),max_steps=2)
    result,client=branch(tmp_path,cp,Action.RETRY,[finish(case)])
    assert_budget(result)
    assert not client.received and result['final_tool_history_length']==1


def test_token_exhaustion_during_agent_execution_is_budget_failure(tmp_path):
    case=select();step=case.task.reference_steps[0]
    script=[tool_message(step.tool,dict(step.arguments),f'source-{i}') for i in range(7)]
    for message in script:message.token_usage=TokenUsage(input_tokens=7130,output_tokens=12)
    cp=capture_offline_fixture(directory=tmp_path/'source',task=case.task,
        client=OfflineScriptedModel(script),fault_case=case.fault_case,capture_after=7)
    result,client=branch(tmp_path,cp,Action.CONTINUE,[tool_message(step.tool,dict(step.arguments),'new-id')])
    assert_budget(result)
    assert result['final_budget']['tokens_used']>=50000 and result['final_tool_history_length']==7


def test_latency_exhaustion_is_not_provider_outage(tmp_path,monkeypatch):
    cp,case=source(tmp_path)
    original=AcceptanceRecordingModel.generate
    def elapsed(self,*args,**kwargs):
        self.task_started-=901
        return original(self,*args,**kwargs)
    monkeypatch.setattr(AcceptanceRecordingModel,'generate',elapsed)
    result,client=branch(tmp_path,cp,Action.REPLAN,[finish(case)])
    assert_budget(result)
    assert result['budget_exhaustion_reason']=='task_wall_clock_budget' and not client.received


def test_normal_verifier_failure_is_distinct(tmp_path):
    cp,case=source(tmp_path)
    result,_=branch(tmp_path,cp,Action.CONTINUE,[finish(case,answer={'wrong':1})])
    assert (result['status'],result['termination'],result['y'])==('VERIFICATION_FAILURE','final_answer',0)


def test_agent_running_out_of_steps_preserves_budget_status(tmp_path):
    cp,case=source(tmp_path,max_steps=2)
    step=case.task.reference_steps[1]
    result,client=branch(tmp_path,cp,Action.CONTINUE,[tool_message(step.tool,dict(step.arguments),'last-step')])
    assert_budget(result)
    assert len(client.received)==1


def test_tool_failure_is_distinct(tmp_path):
    cp,case=source(tmp_path)
    result,_=branch(tmp_path,cp,Action.REPLAN,[tool_message('nonexistent_tool',{},'invalid'),
                                              finish(case,answer={'wrong':1})])
    assert (result['status'],result['termination'],result['y'])==('TOOL_EXECUTION_FAILURE','final_answer',0)


@pytest.mark.parametrize('error',[TimeoutError('simulated provider timeout'),
    ModelRequestRejected('token_usage_unavailable'), ModelRequestRejected('Model request differs at messages')])
def test_unknown_usage_or_provider_failure_is_not_resource_exhaustion(error):
    assert budget_rejection(error) is None
