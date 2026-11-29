"""Same real restored Agent path with a strictly offline simulated Provider."""
import copy
import json
from dataclasses import replace
from pathlib import Path

import pytest
from smolagents.memory import TaskStep

from risk_agent.intervention.model_backed_schema import Action, OfflineExecutionConfig
from risk_agent.intervention.offline_provider import OfflineScriptedModel, tool_message
from risk_agent.intervention.model_backed_runner import ModelBackedInterventionRunner
from risk_agent.intervention.model_backed_actions import ActionInputContract
from model_backed_helpers import ROOT, select, source, finish, branch, doc


def test_continue_full_resume_original_input_and_terminal_verifier(tmp_path):
    cp, case = source(tmp_path)
    second = case.task.reference_steps[1]
    result, client = branch(tmp_path, cp, Action.CONTINUE, [
        tool_message(second.tool, dict(second.arguments), "fresh-read"), finish(case)])
    assert result["status"] == "VERIFIED", result
    assert result["y"] == 1 and len(client.received) == 2
    assert result["actual_first_model_input_hash"] == result["baseline_next_input_hash"]
    assert result["six_hashes_match"] and len(result["initial_hashes"]) == 6
    assert result["client_closed"] and result["source_unchanged"]
    assert result["runtime_memory_aligned"]
    assert (Path(result["directory"])/"provider_audit/provider_response_audit.jsonl").is_file()


@pytest.mark.parametrize("kind", ["logic_scaled_piecewise_chain", "logic_dimensioned_total_chain",
                                 "api_dispatch_ack_readback"])
def test_timeout_and_503_retry_one_real_typed_step_and_exact_cost(tmp_path, kind):
    cp, case = source(tmp_path, select(kind))
    result, client = branch(tmp_path, cp, Action.RETRY, [finish(case)])
    assert result["status"] == "VERIFIED", result
    retry = result["retry"]
    assert retry["controller_attempts"] == 1 and retry["new_attempt_id"] != retry["source_call_id"]
    assert retry["original_arguments_hash"] == retry["retry_arguments_hash"]
    assert retry["remaining_steps_before"]-retry["remaining_steps_after"] == 1
    assert retry["tool_calls_after"]-retry["tool_calls_before"] == 1
    assert result["final_tool_history_length"] == result["initial_tool_history_length"]+1
    assert result["final_budget"]["tokens_used"]-result["initial_budget"]["tokens_used"] == 36
    assert result["expected_first_model_input_hash"] == result["actual_first_model_input_hash"]
    request = doc(result, "model_requests.json")[0]
    assert request["first_request_contract_verified"]
    assert retry["new_attempt_id"] in json.dumps(request["messages"])
    assert len(client.received) == 1 and result["y"] == 1
    tools = [json.loads(line) for line in (Path(result["directory"])/"tools.jsonl").read_text().splitlines()]
    assert len(tools) == 1 and tools[0]["tool_invocation_origin"] == "controller_retry"


def test_failed_retry_charged_once_no_controller_repeat(tmp_path):
    case = select("logic_scaled_piecewise_chain")
    case.fault_case["call_indices"] = [1, 2]
    cp, case = source(tmp_path, case)
    result, client = branch(tmp_path, cp, Action.RETRY, [finish(case, answer={"wrong": 0})])
    assert result["retry"]["failed"] and result["retry"]["controller_attempts"] == 1, result
    assert result["final_tool_history_length"] == 2 and result["final_budget"]["tool_calls_used"] == 2
    assert result["y"] == 0 and len(client.received) == 1


@pytest.mark.parametrize("kind", ["logic_equivalent_expression_reconcile", "logic_conservation_split_chain",
    "api_cancel_conflict_readback", "api_unacknowledged_transition_audit"])
def test_retry_public_non_timeout_failure_is_not_applicable(tmp_path, kind):
    # F4 case's first call is stale, not an error; F3/F5/F6 likewise not Timeout/503.
    cp, case = source(tmp_path, select(kind))
    result, client = branch(tmp_path, cp, Action.RETRY, [finish(case)])
    assert result["status"] == "NOT_APPLICABLE" and result["y"] is None, result
    assert not client.received and result["retry"] is None
    assert result["final_budget"]["tool_calls_used"] == result["initial_budget"]["tool_calls_used"]


def test_replan_real_model_tool_path_and_frozen_public_delta(tmp_path):
    cp, case = source(tmp_path, select("logic_equivalent_expression_reconcile"))
    alternate = case.task.reference_steps[1]
    result, client = branch(tmp_path, cp, Action.REPLAN, [
        tool_message(alternate.tool, dict(alternate.arguments), "alternate-plan"), finish(case)])
    assert result["status"] == "VERIFIED" and result["y"] == 1, result
    assert result["intervention_prompt_hash"] and result["actual_first_model_input_hash"] != result["baseline_next_input_hash"]
    assert result["first_input_contract_verified"] and len(client.received) == 2
    payload = json.dumps(client.received, default=str)
    for hidden in ("reference_steps", "FaultPlan", "commit_status", "expansion_state", "verifier_outcome"):
        assert hidden not in payload


def test_replan_illegal_plan_remains_real_agent_failure(tmp_path):
    cp, case = source(tmp_path)
    result, _ = branch(tmp_path, cp, Action.REPLAN, [
        tool_message("nonexistent_tool", {}, "illegal-plan"), finish(case, answer={"wrong": 1})])
    assert result["y"] == 0 and result["status"] == "TOOL_EXECUTION_FAILURE", result
    assert any(step.get("error") for step in doc(result, "agent_events.json") if isinstance(step, dict))


def test_hidden_memory_delta_blocked_before_provider(tmp_path, monkeypatch):
    cp, case = source(tmp_path)
    original = ActionInputContract.bind
    def injected(self, agent, runtime, model):
        agent.memory.steps.append(TaskStep(task="Hidden FaultPlan: committed"))
        return original(self, agent, runtime, model)
    monkeypatch.setattr(ActionInputContract, "bind", injected)
    result, client = branch(tmp_path, cp, Action.REPLAN, [finish(case)])
    assert result["status"] == "INFRASTRUCTURE_CENSORING" and result["y"] is None
    assert "unregistered_or_hidden_memory_delta" in result["reason"] and not client.received


def test_recording_model_still_rejects_memory_tampering_after_action_contract(tmp_path, monkeypatch):
    from risk_agent.collection.budget_boundary_audit import CheckpointableToolCallingAgent
    original = CheckpointableToolCallingAgent.resume
    def tampered(self, **kwargs):
        self.memory.steps.append(TaskStep(task="unregistered hidden instruction"))
        return original(self, **kwargs)
    cp, case = source(tmp_path)
    monkeypatch.setattr(CheckpointableToolCallingAgent, "resume", tampered)
    result, client = branch(tmp_path, cp, Action.CONTINUE, [finish(case)])
    assert result["y"] is None and not client.received
    assert "Model request differs at messages" in result["reason"], result


def test_action_contract_rejects_budget_reset(tmp_path, monkeypatch):
    cp, case = source(tmp_path)
    original = ActionInputContract.bind
    def reset(self, agent, runtime, model):
        runtime.budget.tokens_used = 0
        return original(self, agent, runtime, model)
    monkeypatch.setattr(ActionInputContract, "bind", reset)
    result, client = branch(tmp_path, cp, Action.REPLAN, [finish(case)])
    assert result["status"] == "INFRASTRUCTURE_CENSORING" and not client.received
    assert "unregistered_action_budget_or_step_delta" in result["reason"]


def test_original_call_id_replay_fails_closed_before_tool(tmp_path):
    cp, case = source(tmp_path)
    step = case.task.reference_steps[0]
    result, client = branch(tmp_path, cp, Action.CONTINUE, [
        tool_message(step.tool, dict(step.arguments), "source-call-1"), finish(case)])
    assert result["status"] == "SAFETY_VETO" and result["y"] is None, result
    assert result["reason"] == "checkpoint_resume_replay_detected"
    assert len(client.received) == 1 and result["final_tool_history_length"] == 1


def test_step_budget_blocks_controller_before_execution(tmp_path):
    cp, case = source(tmp_path, select("logic_scaled_piecewise_chain"), max_steps=2)
    result, client = branch(tmp_path, cp, Action.RETRY, [finish(case)])
    assert not client.received and result["final_tool_history_length"] == 1
    assert result["y"] == 0 and "retry_step_budget" in result["reason"], result


def test_remaining_tokens_cannot_create_free_tool(tmp_path):
    from smolagents.monitoring import TokenUsage
    from risk_agent.intervention.offline_checkpoint_fixture import capture_offline_fixture
    case = select()
    first = case.task.reference_steps[0]
    script = [tool_message(first.tool, dict(first.arguments), f"source-call-{i}") for i in range(7)]
    for message in script:
        message.token_usage = TokenUsage(input_tokens=7130, output_tokens=12)
    cp = capture_offline_fixture(directory=tmp_path/"source", task=case.task,
        client=OfflineScriptedModel(script), fault_case=case.fault_case, capture_after=7)
    step = case.task.reference_steps[1]
    result, client = branch(tmp_path, cp, Action.CONTINUE, [tool_message(step.tool, dict(step.arguments), "overbudget")])
    assert result["final_tool_history_length"] == 7 and result["y"] == 0, result
    assert result["final_budget"]["tokens_used"] >= 50000


def test_false_verifier_label_zero(tmp_path):
    cp, case = source(tmp_path)
    result, _ = branch(tmp_path, cp, Action.CONTINUE, [finish(case, answer={"wrong": 0})])
    assert result["status"] == "VERIFICATION_FAILURE" and result["y"] == 0, result


def test_provider_outage_is_censored_not_task_failure(tmp_path):
    cp, case = source(tmp_path)
    result, client = branch(tmp_path, cp, Action.CONTINUE, [ConnectionError("offline simulated provider unavailable")])
    assert result["status"] == "INFRASTRUCTURE_CENSORING" and result["y"] is None, result
    assert len(client.received) == 1


def test_verifier_exception_is_censored(tmp_path, monkeypatch):
    from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
    cp, case = source(tmp_path)
    def fail(*a): raise RuntimeError("offline verifier fixture failed")
    monkeypatch.setattr(ExpansionVerifier, "verify", fail)
    result, _ = branch(tmp_path, cp, Action.CONTINUE, [finish(case)])
    assert result["status"] == "INFRASTRUCTURE_CENSORING" and result["y"] is None, result
    assert result["outcome"]["verifier_error"]


def test_no_live_or_formal_admission(tmp_path):
    with pytest.raises(ValueError): OfflineExecutionConfig("model_backed_formal")
    runner = ModelBackedInterventionRunner(root=ROOT, output_directory=tmp_path/"runner")
    with pytest.raises(ValueError, match="offline fixture admission"):
        runner.run_checkpoint(None, Action.CONTINUE, object(), OfflineExecutionConfig())


@pytest.mark.parametrize("legacy_agent", [True, False])
@pytest.mark.parametrize("legacy_recorder", [True, False])
def test_version_pinned_agent_and_recorder_class_compatibility(tmp_path, legacy_agent, legacy_recorder):
    from risk_agent.agent import RecordingModel
    from risk_agent.collection.continue_acceptance import AcceptanceRecordingModel
    from risk_agent.collection.output_contract import CheckpointableToolCallingAgent as LosslessAgent
    from risk_agent.collection.budget_boundary_audit import CheckpointableToolCallingAgent as BudgetAgent
    cp, case = source(tmp_path, agent_class=LosslessAgent if legacy_agent else BudgetAgent,
                      model_class=RecordingModel if legacy_recorder else AcceptanceRecordingModel)
    result, _ = branch(tmp_path, cp, Action.CONTINUE, [finish(case)])
    assert result["y"] == 1 and result["six_hashes_match"], result
