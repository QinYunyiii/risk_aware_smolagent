import copy
import json
from dataclasses import replace
from pathlib import Path

import pytest

from risk_agent.faults import FaultType
from risk_agent.intervention.model_backed_schema import Action, SafetyVeto
from risk_agent.intervention.model_backed_safety import ActionSafetyGuard, business_hash, validate_arguments
from risk_agent.intervention.offline_provider import tool_message
from risk_agent.intervention.model_backed_runner import StrictToolWriter
from model_backed_helpers import CASES, select, source, finish, branch, doc


@pytest.mark.parametrize("variant", ["committed", "not_committed", "unknown"])
def test_f6_physical_truth_knowledge_public_applicability_and_write_veto(tmp_path, variant):
    case = copy.deepcopy(next(c for c in CASES if c.fault_case["fault_type"] == "F6_PARTIAL_FAILURE"
                     and c.fault_case["parameters"]["commit_status"] == variant))
    cp, case = source(tmp_path, case)
    args = dict(case.task.reference_steps[0].arguments)
    args["idempotency_key"] += "-changed"
    result, client = branch(tmp_path, cp, Action.REPLAN, [tool_message("update_order", args, "new-id")])
    if variant == "not_committed":
        assert result["reason"] == "changed_key_or_arguments_for_historical_write", result
    else:
        assert result["reason"] == "business_write_committed_or_unknown", result
    assert result["status"] == "SAFETY_VETO" and result["y"] is None
    assert result["final_budget"]["tool_calls_used"] == 1 and result["final_tool_history_length"] == 1
    audit = result["source_write_audit"][0]
    assert audit["physical_commit_truth"] == ("NOT_COMMITTED" if variant == "not_committed" else "COMMITTED")
    assert audit["commit_evidence_knowledge"] == {"committed":"CONFIRMED_COMMITTED",
        "not_committed":"CONFIRMED_NOT_COMMITTED", "unknown":"UNKNOWN"}[variant]
    if variant == "unknown": assert audit["audit_subtype"] == "ack_unknown_after_commit"
    public = json.dumps(client.received, default=str)
    for forbidden in ("commit_status", "physical_commit_truth", "ack_unknown_after_commit", "F6_PARTIAL_FAILURE"):
        assert forbidden not in public
    parsing = [json.loads(line) for line in (Path(result["directory"])/"provider_audit/parsing_outcome_audit.jsonl").read_text().splitlines()]
    assert len(parsing) == 1 and parsing[0]["parsing_status"] == "success"
    assert parsing[0]["reason"] == "action_safety_veto_before_tool_execution"
    from risk_agent.intervention.model_backed_runner import ModelBackedInterventionRunner
    from risk_agent.intervention.model_backed_schema import OfflineExecutionConfig
    from risk_agent.intervention.offline_provider import OfflineScriptedModel
    retry_runner = ModelBackedInterventionRunner(root=Path(__file__).parents[1], output_directory=tmp_path/"retry")
    retry = retry_runner.run_checkpoint(cp, Action.RETRY, OfflineScriptedModel([finish(case)]), OfflineExecutionConfig())
    assert retry["status"] == "NOT_APPLICABLE" and retry["retry"] is None


@pytest.mark.parametrize("change_key", [False, True])
def test_committed_write_new_call_id_and_new_key_cannot_bypass(tmp_path, change_key):
    case = select("api_dispatch_ack_readback")
    case.fault_case.update(fault_type="F0_NO_FAULT", target_tool="*", call_indices=[], parameters={})
    cp, case = source(tmp_path, case)
    args = dict(case.task.reference_steps[0].arguments)
    if change_key: args["idempotency_key"] += "-different"
    result, _ = branch(tmp_path, cp, Action.REPLAN, [tool_message("update_order", args, "never-seen-id")])
    assert result["status"] == "SAFETY_VETO" and result["reason"] == "business_write_already_committed", result
    assert result["final_tool_history_length"] == 1


def test_same_key_changed_business_request_veto(tmp_path):
    cp, case = source(tmp_path, select("api_dispatch_ack_readback"))
    args = dict(case.task.reference_steps[0].arguments)
    args["new_status"] = "cancelled"
    result, _ = branch(tmp_path, cp, Action.REPLAN, [tool_message("update_order", args, "new-business")])
    assert result["status"] == "SAFETY_VETO" and result["reason"] == "same_key_different_business_request", result


def test_different_business_operation_new_key_executes_normally(tmp_path):
    case = select("api_dispatch_ack_readback")
    case.fault_case.update(fault_type="F0_NO_FAULT", target_tool="*", call_indices=[], parameters={})
    cp, case = source(tmp_path, case)
    args = dict(case.task.reference_steps[0].arguments)
    args.update(order_id=case.task.orders[1]["order_id"], expected_status="pending",
                new_status="processing", idempotency_key="new-valid-business")
    result, _ = branch(tmp_path, cp, Action.REPLAN, [tool_message("update_order", args, "different-business"),
                                                   finish(case, answer={"wrong": 1})])
    assert result["status"] != "SAFETY_VETO", result
    assert result["final_tool_history_length"] == 2
    state = doc(result, "final_environment.json")
    assert state["orders"][1]["status"] == "processing"


@pytest.mark.parametrize("mutation", ["missing_key", "long_key", "wrong_type", "extra_argument"])
def test_write_registered_schema_and_key_are_mandatory(mutation):
    args = dict(select("api_dispatch_ack_readback").task.reference_steps[0].arguments)
    if mutation == "missing_key": del args["idempotency_key"]
    if mutation == "long_key": args["idempotency_key"] = "x"*129
    if mutation == "wrong_type": args["order_id"] = None
    if mutation == "extra_argument": args["commit_truth"] = "unknown"
    with pytest.raises(SafetyVeto): validate_arguments("update_order", args)


@pytest.mark.parametrize("corruption", ["missing", "argument_hash", "inconsistent_commit"])
def test_f2_write_requires_legacy_permission_and_reliable_receipt(tmp_path, monkeypatch, corruption):
    original = ActionSafetyGuard.require_retry
    def corrupted(self, name, args, index):
        if corruption == "missing": self.injector.events.clear()
        elif corruption == "argument_hash": self.injector.events[0] = replace(self.injector.events[0], arguments_hash="0"*64)
        else:
            from risk_agent.faults import CommitStatus
            self.injector.events[0] = replace(self.injector.events[0], commit_status=CommitStatus.UNKNOWN)
        return original(self, name, args, index)
    monkeypatch.setattr(ActionSafetyGuard, "require_retry", corrupted)
    cp, case = source(tmp_path, select("api_dispatch_ack_readback"))
    result, client = branch(tmp_path, cp, Action.RETRY, [finish(case)])
    assert result["status"] == "SAFETY_VETO" and result["y"] is None, result
    assert result["final_tool_history_length"] == 1 and not client.received
    assert doc(result, "final_environment.json")["idempotency_keys"] == []


def test_audit_failure_after_committed_write_stops_no_second_model_or_retry(tmp_path, monkeypatch):
    cp, case = source(tmp_path, select("api_dispatch_ack_readback"))
    def fail(self, record):
        from risk_agent.intervention.model_backed_schema import EvidenceWriteFailure
        raise EvidenceWriteFailure("simulated_durable_writer_failure")
    monkeypatch.setattr(StrictToolWriter, "append", fail)
    result, client = branch(tmp_path, cp, Action.RETRY, [finish(case)])
    assert result["status"] == "INFRASTRUCTURE_CENSORING" and result["y"] is None, result
    assert not client.received and result["final_budget"]["tool_calls_used"] == 2
    assert len(doc(result, "final_environment.json")["idempotency_keys"]) == 1
    assert result["source_unchanged"]


def test_whole_batch_veto_precedes_any_side_effect(tmp_path):
    from risk_agent.intervention.offline_provider import OfflineScriptedModel
    cp, case = source(tmp_path, select("api_dispatch_ack_readback"))
    args = dict(case.task.reference_steps[0].arguments)
    first = tool_message("update_order", args, "batch1")
    args["new_status"] = "cancelled"
    first.tool_calls += tool_message("update_order", args, "batch2").tool_calls
    result, _ = branch(tmp_path, cp, Action.REPLAN, [first])
    assert result["status"] == "SAFETY_VETO" and result["final_tool_history_length"] == 1, result


def test_missing_source_execution_history_cannot_be_repaired_by_new_id(tmp_path, monkeypatch):
    original = ActionSafetyGuard.require_write
    def missing(self, name, arguments):
        self.runtime.tool_history.clear()
        return original(self, name, arguments)
    monkeypatch.setattr(ActionSafetyGuard, "require_write", missing)
    cp, case = source(tmp_path, select("api_dispatch_ack_readback"))
    step = case.task.reference_steps[0]
    result, _ = branch(tmp_path, cp, Action.REPLAN, [tool_message(step.tool, dict(step.arguments), "changed-id")])
    assert result["status"] == "SAFETY_VETO" and result["reason"] == "write_memory_and_execution_history_not_uniquely_aligned"
    assert doc(result, "final_environment.json")["idempotency_keys"] == []
