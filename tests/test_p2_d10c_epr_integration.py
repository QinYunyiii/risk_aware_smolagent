"""Synthetic harness E2E and wire checks; never a real-model experiment."""
import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import socket
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))

from risk_agent.intervention.offline_provider import OfflineScriptedModel, tool_message
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.collection.day5_gate import checkpoint_inventory
from risk_agent_epr.models import PublicEvent, digest
from risk_agent_epr.integration import executor as execution_module
from risk_agent_epr.integration.harness import capture_fake_source, admit_offline
from risk_agent_epr.integration.fixtures import (fixture_task, epr_client, ordinary_client,
    MockToolRuntime, FakeClock, fake_candidate, final_from_observations)
from risk_agent_epr.integration.branch import run_epr
from risk_agent_epr.integration.controller import run_fake_pair
from risk_agent_epr.integration.planner import parse_response, candidate_schema, PlanGenerator
from risk_agent_epr.integration.budget import LIMITS, PROTOCOL_LIMITS, FINAL_RESERVE, PLANNING_RESERVE
from risk_agent_epr.integration.path_evidence import PathEvidenceLedger
from risk_agent_epr.integration.proposal import prospective_task, proposed_manifest, public_tools
from risk_agent_epr.integration.context import CONTEXT_FIELDS, public_view
from risk_agent_epr.integration.sdk_probe import probe_sdk
from risk_agent_epr.integration.approval import validate_approval_bindings


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("D10-C tests forbid external network")
    monkeypatch.setattr(socket, "create_connection", denied)
    monkeypatch.setattr(socket, "getaddrinfo", denied)
    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket.socket, "connect_ex", denied)


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    path = tmp_path_factory.mktemp("d10c_source")
    task, contract = fixture_task(ROOT)
    cp = capture_fake_source(root=ROOT, directory=path/"source", task=task, contract=contract,
        client=OfflineScriptedModel([tool_message("read_csv", {"path": "data/a.csv"}, "source-read")]))
    return cp, contract


def rows(result):
    return [json.loads(line) for line in (Path(result["directory"])/"epr_audit.jsonl").read_text().splitlines()]


def run(tmp_path, source, variant="valid", **options):
    cp, contract = source
    return run_epr(root=ROOT, directory=tmp_path/"branch", checkpoint=cp, contract=contract,
                   client=options.pop("client", epr_client(variant)), **options)


@pytest.mark.parametrize("variant,status,tools", [
    ("valid", "VERIFIED", 3), ("alternative", "VERIFIED", 3), ("reverse", "VERIFIED", 3),
    ("reread", "VERIFIED", 4), ("missing_evidence", "REJECT", 0), ("omission", "REJECT", 0),
    ("future", "REJECT", 0), ("source_swap", "REJECT", 0), ("semantic", "REJECT", 0),
    ("row_count", "REJECT", 0), ("wrong_value_column", "REJECT", 0), ("wrong_group_key", "REJECT", 0),
    ("unknown_tool", "REJECT", 0), ("bad_arguments", "REJECT", 0),
    ("underestimate", "BLOCKED_BUDGET", 0), ("unknown", "UNKNOWN", 0)])
def test_candidate_to_original_dispatch_or_fail_closed(tmp_path, source, variant, status, tools):
    result = run(tmp_path, source, variant)
    assert result["status"] == status, result.get("reason")
    assert result["tool_attempts"] == tools
    assert result["candidate_requests"] == 1
    assert result["model_requests"] == (2 if status == "VERIFIED" else 1)
    assert result["final_answer_requests"] == (1 if status == "VERIFIED" else 0)
    assert result["correction_requests"] == 0 and not result["fallback_used"]
    assert result["resource_release"]["closed"] and not result["resource_release"]["cleanup_errors"]
    assert result["source_unchanged"] and result["six_hashes_match"]
    if status == "VERIFIED":
        assert result["y"] == 1 and result["verifier"]["passed"]
    else:
        assert result["y"] is None


def test_all_context_hashes_and_no_hidden_fields(tmp_path, source):
    result = run(tmp_path, source)
    context = next(r["value"] for r in rows(result) if r["kind"] == "context")
    assert set(context["public"]) == CONTEXT_FIELDS
    assert context["hashes"]["context_hash"] == digest(context["public"])
    assert context["hashes"]["source_prefix_hash"] == result["baseline_next_input_hash"]
    assert all(key in context["hashes"] for key in ("public_task_view_hash", "evidence_ledger_hash", "obligation_ledger_hash", "budget_ledger_hash", "build_code_version"))
    forbidden = {"expected", "reference_steps", "hidden_fault", "fault_type", "verifier_outcome", "other_branch"}
    def check(value):
        if isinstance(value, dict):
            assert not forbidden.intersection(value)
            for child in value.values():
                check(child)
        elif isinstance(value, list):
            for child in value:
                check(child)
    check(context["public"])


def test_same_checkpoint_three_independent_branches_and_original_prompts(tmp_path, source):
    cp, contract = source
    result = run_fake_pair(root=ROOT, directory=tmp_path/"pair", checkpoint=cp, contract=contract,
        client_factory=lambda action: epr_client() if action == "EPR" else ordinary_client(cp.task.prompt))
    isolation = result["isolation"]
    for key in ("complete", "initial_state_equal", "source_unchanged", "unique_workspaces", "unique_sqlite", "unique_clients", "all_clients_closed", "unique_agents", "unique_runtimes", "unique_budgets", "unique_models", "generation_equal"):
        assert isolation[key], key
    assert isolation["branch_order"] == ["CONTINUE", "EPR", "REPLAN"]
    assert not isolation["original_replan_prompt_changed"]
    by_action = {r["action"]: r for r in result["branches"]}
    assert all(r["y"] == 1 for r in result["branches"])
    assert by_action["CONTINUE"]["actual_first_model_input_hash"] == result["binding"]["source_prefix_hash"]
    assert by_action["REPLAN"]["actual_first_model_input_hash"] != result["binding"]["source_prefix_hash"]
    assert by_action["EPR"]["actual_first_model_input_hash"] != result["binding"]["source_prefix_hash"]


def test_planning_and_final_requests_tokens_tools_steps_share_source_ledger(tmp_path, source):
    result = run(tmp_path, source)
    budget = result["budget"]
    assert budget["source_consumed"]["model_requests"] == 1
    assert budget["cumulative"]["model_requests"] == 3
    assert budget["branch_cost"]["model_requests"] == 2
    assert budget["branch_cost"]["joint_tokens"] == 72  # explicitly scripted provider usage
    assert budget["branch_cost"]["tool_attempts"] == 3
    assert budget["branch_cost"]["agent_steps"] == 5  # plan + 3 tools + final
    assert not budget["budget_reset"] and result["costs_include_all_phases"]
    initial = next(r["value"] for r in rows(result) if r["kind"] == "initial_validation")
    assert initial["context_budget"]["planning_reserved"] == PLANNING_RESERVE
    assert initial["actual_cumulative_budget"]["model_requests"] == 2
    assert result["context_build_latency_ns"] > 0 and result["validation_latency_ns"] > 0


def test_final_answer_string_is_not_reparsed_or_repaired(tmp_path, source):
    result = run(tmp_path, source, client=epr_client(bad_final=True))
    assert result["status"] == "FINAL_ANSWER_CONTRACT_FAILURE"
    assert result["y"] == 0 and not result["verifier"]["passed"]
    assert not result["final_answer_was_repaired"] and result["model_requests"] == 2


def test_new_observation_conflict_stops_before_next_step_and_final_request(tmp_path, source):
    def hook(state):
        MockToolRuntime(lambda name, args, result, count: args["records"] if name == "filter_records" else result).install(state.agent, state.runtime)
    result = run(tmp_path, source, runtime_hook=hook)
    assert result["status"] == "NEEDS_REFRESH"
    assert result["tool_attempts"] == result["rolling_update_count"] == 1
    assert result["model_requests"] == 1 and result["y"] is None


def test_runtime_obligation_omission_stops_residual_plan(tmp_path, source, monkeypatch):
    original = execution_module.residual
    count = 0
    def corrupt(*args, **kwargs):
        nonlocal count
        plan, budget = original(*args, **kwargs)
        count += 1
        if count == 2:
            plan = replace(plan, addressed_obligation_ids=("O001", "O003"))
        return plan, budget
    monkeypatch.setattr(execution_module, "residual", corrupt)
    result = run(tmp_path, source)
    assert result["status"] == "REJECT" and result["tool_attempts"] == 1
    assert result["model_requests"] == 1
    residual = [r["value"] for r in rows(result) if r["kind"] == "residual_validation"][-1]
    assert "UNFINISHED_OBLIGATION_OMITTED" in {i["violation_code"] for i in residual["result"]["issues"]}


def test_budget_exhaustion_during_execution_does_not_retry(tmp_path, source):
    clock = FakeClock()
    def advance(step, args):
        if step.step_id == "F2":
            clock.advance(301)
    result = run(tmp_path, source, clock=clock, before_dispatch=advance)
    assert result["status"] == "BLOCKED_BUDGET"
    assert result["tool_attempts"] == 1 and result["model_requests"] == 1
    assert result["synthetic_clock"] and result["resource_release"]["closed"]


def test_actual_arguments_cannot_drift_from_validated_plan(tmp_path, source):
    result = run(tmp_path, source, before_dispatch=lambda step, args: args.update(column="units"))
    assert result["status"] == "INFRASTRUCTURE_CENSORING" and result["fatal_integrity"] and result["tool_attempts"] == 0
    assert result["reason"] == "actual_arguments_differ_from_validated_binding"


@pytest.mark.parametrize("failure", ["phase_cap", "steps_underestimated"])
def test_epr_subbudget_cannot_exceed_prospective_parent_envelope(tmp_path, source, failure):
    def candidate(messages, **kwargs):
        message = fake_candidate(messages)
        value = message.tool_calls[0].function.arguments["candidate"]
        if failure == "phase_cap":
            for index in range(3):
                extra = copy.deepcopy(value["steps"][-1])
                extra.update(step_id="VERIFY"+str(index), reason="independent_verification", reason_evidence_ids=["E0001"])
                value["steps"].append(extra)
            value["budget_estimate"].update(tool_attempts=len(value["steps"]), agent_steps=len(value["steps"]))
        else:
            value["budget_estimate"]["agent_steps"] = 0
        return message
    result = run(tmp_path, source, client=OfflineScriptedModel([candidate]))
    assert result["status"] == "BLOCKED_BUDGET" and result["tool_attempts"] == 0
    assert result["model_requests"] == 1 and result["final_answer_requests"] == 0
    assert result["resource_release"]["closed"]


def test_stale_evidence_real_mock_checkpoint_returns_needs_refresh(tmp_path):
    task, contract = fixture_task(ROOT)
    def change(name, args, result, count):
        if name == "read_csv" and count == 2:
            result = copy.deepcopy(result)
            result[0]["value"] = "999"
        return result
    cp = capture_fake_source(root=ROOT, directory=tmp_path/"source", task=task, contract=contract,
        client=OfflineScriptedModel([tool_message("read_csv", {"path": "data/a.csv"}, "read1"),
                                    tool_message("read_csv", {"path": "data/a.csv"}, "read2")]),
        fixture_target_step=2, fixture_runtime_hook=MockToolRuntime(change).install)
    result = run(tmp_path, (cp, contract), "stale")
    assert result["status"] == "NEEDS_REFRESH" and result["tool_attempts"] == 0
    assert result["candidate_requests"] == 1 and result["resource_release"]["closed"]


@pytest.mark.parametrize("malformation", ["text", "nested_string", "extra_tool", "code", "hidden_field"])
def test_no_second_candidate_for_malformed_model_response(tmp_path, source, malformation):
    def response(messages, **kwargs):
        message = fake_candidate(messages)
        if malformation == "text":
            message.tool_calls = None
            message.content = "Here is my plan"
        elif malformation == "nested_string":
            message.tool_calls[0].function.arguments["candidate"] = json.dumps(message.tool_calls[0].function.arguments["candidate"])
        elif malformation == "extra_tool":
            message.tool_calls.append(copy.deepcopy(message.tool_calls[0]))
        elif malformation == "code":
            message.tool_calls[0].function.arguments["candidate"]["steps"][0]["operation"] = "python"
        else:
            message.tool_calls[0].function.arguments["candidate"]["expected"] = {"result": "not allowed"}
        return message
    client = OfflineScriptedModel([response, RuntimeError("must never request a correction")])
    result = run(tmp_path, source, client=client)
    expected = {"code": "REJECT", "hidden_field": "CANDIDATE_PARSE_FAILURE"}.get(
        malformation, "INVALID_CANDIDATE_RESPONSE")
    assert result["status"] == expected and result["tool_attempts"] == 0
    assert len(client.received) == 1 and result["correction_requests"] == 0


def test_sdk_wire_preserves_candidate_dynamic_schema_and_original_answer(tmp_path, source):
    result = run(tmp_path, source)
    candidate = next(r["value"]["raw"] for r in rows(result) if r["kind"] == "candidate")
    proof = probe_sdk(ROOT, tmp_path/"sdk", source[1], candidate)
    assert proof["candidate_schema_equal"] and proof["original_answer_schema_equal"]
    assert proof["native_candidate_object"] and proof["actual_sdk_send_count"] == 1
    assert proof["real_network_requests"] == 0 and proof["retries"] == 0


def test_original_verifier_remains_authority(tmp_path, source, monkeypatch):
    from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
    original = ExpansionVerifier.verify
    calls = []
    def verify(self, task, environment, result):
        calls.append((task.task_id, copy.deepcopy(result)))
        return original(self, task, environment, result)
    monkeypatch.setattr(ExpansionVerifier, "verify", verify)
    result = run(tmp_path, source)
    assert result["y"] == 1 and len(calls) == 1
    assert digest(calls[0][1]) == result["final_answer_hash"]


def test_provider_exception_is_censored_and_resources_closed(tmp_path, source):
    client = OfflineScriptedModel([ConnectionError("synthetic provider unavailable"), RuntimeError("no retry")])
    result = run(tmp_path, source, client=client)
    assert result["status"] == "INFRASTRUCTURE_CENSORING" and result["y"] is None
    assert len(client.received) == 1 and client.client.closed
    assert result["budget"]["branch_cost"]["joint_tokens"] is None
    assert result["budget"]["reserved_unknown_usage"]["joint_tokens"] == 9216


@pytest.mark.parametrize("reason", ["Model request differs at messages", "terminal_token_usage_unavailable"])
def test_input_or_unknown_usage_rejection_is_not_budget_exhaustion(tmp_path, source, reason):
    from risk_agent.agent import ModelRequestRejected
    client = OfflineScriptedModel([ModelRequestRejected(reason)])
    result = run(tmp_path, source, client=client)
    assert result["status"] == "INFRASTRUCTURE_CENSORING" and result["y"] is None
    assert result["tool_attempts"] == 0 and result["resource_release"]["closed"]


@pytest.mark.parametrize("failure,expected", [
    ("unknown_usage", "INFRASTRUCTURE_CENSORING"), ("audit", "INFRASTRUCTURE_CENSORING"),
    ("budget", "BLOCKED_BUDGET"), ("final_audit", "INFRASTRUCTURE_CENSORING")])
def test_dispatch_boundary_failure_keeps_serializable_state_and_original_exception(tmp_path, source, failure, expected):
    from risk_agent.agent import ModelRequestRejected
    from risk_agent.monitoring.provider_response_audit import AuditPersistenceError
    def inject(state):
        original = state.agent.process_tool_calls
        def dispatch(message, memory):
            final = message.tool_calls[0].function.name == "final_answer"
            if (failure == "final_audit") == final:
                if failure in ("audit", "final_audit"):
                    raise AuditPersistenceError("synthetic audit boundary failure")
                raise ModelRequestRejected("terminal_token_usage_unavailable" if failure == "unknown_usage" else "tool_call_budget")
            yield from original(message, memory)
        state.agent.process_tool_calls = dispatch
    result = run(tmp_path, source, runtime_hook=inject)
    assert result["status"] == expected and result["y"] is None
    assert result["tool_attempts"] == (3 if failure == "final_audit" else 0)
    assert result["resource_release"]["closed"] and not result.get("persistence_errors")
    assert (Path(result["directory"])/"final_agent_state.json").is_file()
    saved = json.loads((Path(result["directory"])/"result.json").read_text())
    assert saved["status"] == expected and saved["exception_chain"][0]["type"] in ("AuditPersistenceError", "ModelRequestRejected")


def test_invalid_provider_usage_stops_before_tools_without_masking_snapshot(tmp_path, source):
    from smolagents.monitoring import TokenUsage
    def response(messages, **kwargs):
        message = fake_candidate(messages)
        message.token_usage = TokenUsage(input_tokens=-1, output_tokens=12)
        return message
    result = run(tmp_path, source, client=OfflineScriptedModel([response]))
    assert result["status"] == "INFRASTRUCTURE_CENSORING" and result["y"] is None
    assert result["tool_attempts"] == 0 and result["resource_release"]["closed"]
    assert result["budget"]["branch_cost"]["joint_tokens"] is None
    assert (Path(result["directory"])/"result.json").is_file()


def test_final_snapshot_write_failure_is_censored_and_result_receipt_survives(tmp_path, source, monkeypatch):
    from risk_agent_epr.integration import branch as branch_module
    original = branch_module.write_json
    def write(path, value):
        if path.name == "final_agent_state.json":
            raise OSError("synthetic disk write failure")
        return original(path, value)
    monkeypatch.setattr(branch_module, "write_json", write)
    result = run(tmp_path, source)
    assert result["status"] == "INFRASTRUCTURE_CENSORING" and result["fatal_integrity"] and result["y"] is None
    assert result["persistence_errors"][0]["artifact"] == "final_agent_state.json"
    assert result["resource_release"]["closed"] and (Path(result["directory"])/"result.json").is_file()


def test_restore_identity_rejection_stops_pair_and_keeps_cleanup_evidence(tmp_path, source, monkeypatch):
    from risk_agent.intervention.model_backed_schema import InputContractViolation
    from risk_agent_epr.integration import branch as branch_module
    def denied(*args, **kwargs):
        raise InputContractViolation("synthetic restore identity mismatch")
    monkeypatch.setattr(branch_module, "restore_branch", denied)
    result = run_fake_pair(root=ROOT, directory=tmp_path/"pair", checkpoint=source[0], contract=source[1],
        client_factory=lambda action: epr_client() if action == "EPR" else ordinary_client(source[0].task.prompt))
    assert not result["isolation"]["complete"] and len(result["branches"]) == 2
    failed = result["branches"][-1]
    assert failed["status"] == "INFRASTRUCTURE_CENSORING" and failed["resource_release"]["closed"]
    assert failed["exception_chain"][0]["type"] == "InputContractViolation"


def test_offline_entry_cannot_accept_live_or_arbitrary_client(source):
    with pytest.raises(PermissionError):
        admit_offline(object(), source[0].task)


def test_source_and_native_protocol_limits_not_overwritten(tmp_path, source):
    manifest = json.loads((source[0].checkpoint_path/"manifest.json").read_text())
    limits = manifest["runtime_state"]["budget_state"]
    assert limits["max_model_calls"] == PROTOCOL_LIMITS["model_requests"] == 10
    assert LIMITS["model_requests"] == 9
    result = run(tmp_path, source)
    assert result["initial_budget"]["max_latency_seconds"] == 900
    assert result["budget"]["limits"]["wall_seconds"] == 300


def test_source_checkpoint_and_historical_ledgers_immutable(tmp_path, source):
    before = checkpoint_inventory(source[0].checkpoint_path)
    run(tmp_path, source)
    assert checkpoint_inventory(source[0].checkpoint_path) == before


def test_new_prospective_task_hash_contract_and_no_future_checkpoint():
    manifest = proposed_manifest(ROOT, frozen_code_commit="9"*40)
    assert manifest["task"]["task_id"] not in manifest["excluded_historical_task_ids"]
    assert manifest["task"]["template_id"] == "iexp_data_twostage_threshold_total"
    assert len(manifest["task"]["public_task_view_hash"]) == 64
    assert manifest["checkpoint"]["checkpoint_hash"] is None and manifest["checkpoint"]["six_hashes"] is None
    assert not manifest["approval_received"] and not manifest["run_created"]
    assert manifest["nonce"] is None and not manifest["research_dataset_eligible"]
    assert manifest["budget"]["cohort_maximum"]["model_requests"] == 19


def test_prospective_fault_restore_and_three_way_fake_pipeline(tmp_path):
    task, contract, fault, parameter = prospective_task(ROOT)
    cp = capture_fake_source(root=ROOT, directory=tmp_path/"source", task=task, contract=contract,
        client=OfflineScriptedModel([tool_message("read_csv", {"path": "data/a.csv"}, "prospective-fake-source")]), fault_case=fault)
    result = run_fake_pair(root=ROOT, directory=tmp_path/"pair", checkpoint=cp, contract=contract,
        client_factory=lambda action: epr_client() if action == "EPR" else ordinary_client(task.prompt, initial_read=True))
    assert result["isolation"]["complete"] and result["isolation"]["generation_equal"]
    assert all(r["y"] == 1 for r in result["branches"])
    epr = next(r for r in result["branches"] if r["action"] == "EPR")
    assert epr["tool_attempts"] == 5 and epr["model_requests"] == 2
    assert epr["initial_budget"]["tool_calls_used"] == 1


def test_proposal_approval_requires_exact_final_head_and_explicit_new_grant():
    manifest = proposed_manifest(ROOT, frozen_code_commit="9"*40)
    body = json.dumps(manifest).encode()
    with pytest.raises(PermissionError):
        validate_approval_bindings(manifest_bytes=body, approval={}, actual_head="a"*40)


def test_model_input_does_not_read_evaluator_sentinel(tmp_path):
    task, contract = fixture_task(ROOT)
    hidden = "D10C_EVALUATOR_ONLY_MUST_NEVER_ENTER_MODEL"
    task = replace(task, expected={**task.expected, "hidden_marker": hidden})
    cp = capture_fake_source(root=ROOT, directory=tmp_path/"source", task=task, contract=contract,
        client=OfflineScriptedModel([tool_message("read_csv", {"path": "data/a.csv"}, "source-read")]))
    client = epr_client()
    result = run(tmp_path, (cp, contract), client=client)
    assert result["y"] == 1
    assert hidden not in json.dumps(client.received, default=str)


def test_path_based_relation_has_explicit_proof_and_keeps_original_event(tmp_path, source):
    result = run(tmp_path, source, "alternative")
    observation = next(r["value"] for r in rows(result) if r["kind"] == "observation")
    assert observation["evidence"]["revision"] == 2
    assert observation["evidence"]["status"] == "PUBLIC_RELATION_CHECKED"
    assert "no current-file freshness" in observation["evidence"]["verification_scope"]


@pytest.mark.parametrize("dimension", ["tokens", "requests", "wall"])
def test_consumed_budget_cannot_be_refunded_above_source_floor(tmp_path, source, dimension):
    def reset(state):
        if dimension == "tokens":
            state.runtime.budget.tokens_used -= 1
        elif dimension == "requests":
            state.model.prior_model_calls -= 1
        else:
            state.runtime.budget.latency_seconds_used = state.budget.source_consumed["wall_seconds"]
    result = run(tmp_path, source, runtime_hook=reset)
    assert result["status"] == "INFRASTRUCTURE_CENSORING" and result["fatal_integrity"]
    assert result["tool_attempts"] == 0 and result["y"] is None
    assert result["budget"]["conservative_highwater_charge"]
    assert result["resource_release"]["closed"]


def test_context_specific_schema_constants_are_not_silent_candidate_repairs(tmp_path, source):
    result = run(tmp_path, source)
    requests = json.loads((Path(result["directory"])/"model_requests.json").read_text())
    schema = next(t["inputs"]["candidate"] for t in requests[0]["public_tool_schemas"] if t["name"] == "epr_candidate_plan")
    context = next(r["value"]["public"] for r in rows(result) if r["kind"] == "context")
    assert schema["properties"]["checkpoint_id"]["const"] == source[0].checkpoint_id
    assert schema["properties"]["consumed_budget"]["const"] == context["budget"]["consumed"]


def test_no_eligible_source_does_not_create_a_second_attempt(tmp_path):
    task, contract = fixture_task(ROOT)
    client = OfflineScriptedModel([tool_message("final_answer", {"answer": {"north": 0}}, "terminal-source")])
    result = capture_fake_source(root=ROOT, directory=tmp_path/"source", task=task, contract=contract, client=client)
    assert result is None and len(client.received) == 1 and client.client.closed


def test_future_observation_cannot_enter_context(tmp_path, source):
    from risk_agent_epr.integration.harness import restore_branch
    from risk_agent_epr.integration.context import build_context, prefix_ledger
    path = tmp_path/"restored"
    path.mkdir()
    client = epr_client()
    state = restore_branch(source[0], source[1], client, path, ROOT)
    try:
        view = public_view(source[1].public_task, list(state.agent.tools.values()), source[0].checkpoint_id)
        ledger = prefix_ledger(view, source[0].checkpoint_id, state.agent, state.runtime)
        ledger.append(PublicEvent.create("future", 2, 99, "read_csv", {"path": "data/a.csv"}, []))
        with pytest.raises(ValueError, match="time_mismatch"):
            build_context(public_task=source[1].public_task, agent=state.agent, runtime=state.runtime,
                tools=list(state.agent.tools.values()), checkpoint_id=source[0].checkpoint_id, budget=state.budget.frame(), ledger=ledger)
    finally:
        state.lease.close()


@pytest.mark.parametrize("reason,expected", [(False, "REJECT"), (True, "VERIFIED")])
def test_redundancy_rejected_but_publicly_justified_verification_allowed(tmp_path, source, reason, expected):
    def plan(messages, **kwargs):
        message = fake_candidate(messages)
        candidate = message.tool_calls[0].function.arguments["candidate"]
        extra = copy.deepcopy(candidate["steps"][-1])
        extra["step_id"] = "VERIFY"
        if reason:
            extra.update(reason="independent_verification", reason_evidence_ids=["E0001"])
        candidate["steps"].append(extra)
        candidate["budget_estimate"]["tool_attempts"] += 1
        candidate["budget_estimate"]["agent_steps"] += 1
        return message
    client = OfflineScriptedModel([plan, lambda messages, **kwargs: final_from_observations(messages)])
    result = run(tmp_path, source, client=client)
    assert result["status"] == expected
    assert result["tool_attempts"] == (4 if reason else 0)


def test_cleanup_failure_censors_and_stops_pair(tmp_path, source):
    clients = []
    def factory(action):
        client = ordinary_client(source[0].task.prompt)
        def fail():
            raise RuntimeError("synthetic owned client cleanup failure")
        client.client.close = fail
        clients.append(client)
        return client
    result = run_fake_pair(root=ROOT, directory=tmp_path/"pair", checkpoint=source[0], contract=source[1], client_factory=factory)
    assert not result["isolation"]["complete"] and len(clients) == 1
    assert result["branches"][0]["status"] == "INFRASTRUCTURE_CENSORING"


def test_readonly_entry_rejects_write_domain_before_execution(source):
    from risk_agent.benchmark.schema import Domain
    task = replace(source[0].task, domain=Domain.API_WORKFLOW)
    with pytest.raises(PermissionError):
        admit_offline(epr_client(), task)


def test_prospective_manifest_never_grants_live_authority_by_itself():
    manifest = proposed_manifest(ROOT, frozen_code_commit="9"*40)
    encoded = json.dumps(manifest).encode()
    approval = dict(final_head="a"*40, manifest_sha256=hashlib.sha256(encoded).hexdigest(),
        code_freeze_commit=manifest["code_freeze_commit"], task_id=manifest["task"]["task_id"], run_id=manifest["run_id"],
        worker_id=manifest["model"]["worker_id"], actions=manifest["actions"], task_spec_hash=manifest["task"]["task_spec_hash"],
        budget=manifest["budget"], reference="USER_CONFIRMED_P2_D10C_SINGLE_TASK_FAKE_SCOPE_TEST",
        nonce="FAKE_NOT_CLAIMED", trusted_user_confirmation_receipt="FAKE_NOT_PRODUCTION")
    result = validate_approval_bindings(manifest_bytes=encoded, approval=approval, actual_head="a"*40)
    assert result["static_scope_match"] and not result["live_execution_authorized_by_this_function"]


@pytest.fixture(scope="module")
def offline_documents(tmp_path_factory):
    from risk_agent_epr.integration.offline import build
    # Keep the module-scoped fixture itself offline, as function-scoped guards
    # have not yet been installed during its setup.
    with pytest.MonkeyPatch.context() as patch:
        def denied(*args, **kwargs):
            raise AssertionError("offline receipt fixture attempted a network operation")
        patch.setattr(socket, "create_connection", denied)
        patch.setattr(socket, "getaddrinfo", denied)
        patch.setattr(socket.socket, "connect", denied)
        patch.setattr(socket.socket, "connect_ex", denied)
        # The builder records a repo-relative private location; a local temporary
        # ROOT proxy is not appropriate for immutable dependency resolution.
        import uuid
        directory = ROOT/"runs/phase2_p2_d10c_epr_integration"/("pytest_fixture_"+uuid.uuid4().hex[:12])
        documents = build(ROOT, directory, frozen_code_commit=None)
    documents["manifest"] = proposed_manifest(ROOT, frozen_code_commit="9"*40)
    return documents


def test_generated_receipts_bind_code_and_exact_three_way_costs(offline_documents):
    from risk_agent_epr.integration.offline import validate_documents
    check = validate_documents(ROOT, offline_documents)
    assert check["status"] == "PASS" and check["independent_real_trials"] == 0
    for pair in offline_documents["isolation"]["pairs"]:
        assert len(pair["branches"]) == 3
        for branch in pair["branches"]:
            assert branch["expected_first_model_input_hash"] == branch["actual_first_model_input_hash"]
            assert branch["paired_budget_hash"] == pair["binding"]["paired_budget_hash"]
            assert branch["model_requests"] == branch["cost"]["model_requests"] > 0
            assert branch["tool_attempts"] == branch["cost"]["tool_attempts"] > 0
            if branch["action"] == "EPR":
                assert branch["intervention_prompt_hash"] == offline_documents["manifest"]["prompt_hash"]


@pytest.mark.parametrize("mutation", ["unrecorded_request", "code_hash", "network", "self_approval", "future_checkpoint"])
def test_acceptance_rejects_tampered_receipts_and_proposal(offline_documents, mutation):
    from risk_agent_epr.integration.offline import validate_documents
    documents = copy.deepcopy(offline_documents)
    if mutation == "unrecorded_request":
        documents["execution"]["cases"][0]["actual_model_requests"] += 1
    elif mutation == "code_hash":
        documents["generation"]["input_code_hashes"]["nonexistent.py"] = "0"*64
    elif mutation == "network":
        documents["generation"]["real_network_operations"] = 1
    elif mutation == "self_approval":
        documents["manifest"]["approval_received"] = True
    else:
        documents["manifest"]["checkpoint"]["checkpoint_hash"] = "0"*64
    with pytest.raises(ValueError):
        validate_documents(ROOT, documents)


def test_generated_receipts_and_null_future_state_validate_against_schema(offline_documents):
    import subprocess
    payload = dict(schema=json.loads((ROOT/"schemas/p2_d10c_epr_integration_v1.schema.json").read_text()),
                   documents=list(offline_documents.values()))
    completed = subprocess.run(["/usr/bin/python3", str(ROOT/"scripts/validate_p2_d10b_json.py")],
        input=json.dumps(payload, allow_nan=False), text=True, capture_output=True, check=True)
    assert json.loads(completed.stdout)["documents"] == 6
