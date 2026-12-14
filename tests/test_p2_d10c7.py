"""C7 uses local evidence, mock transport and the original execution machinery."""
from __future__ import annotations

import copy
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import httpx2
import pytest

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.model_backed_runner import publish_manifest, write_json
from risk_agent_epr.candidate import parse_candidate
from risk_agent_epr.integration.c7_planner import C7PlanGenerator, PROMPT
from risk_agent_epr.integration.fixtures import fake_candidate
from risk_agent_epr.integration.planner import PlanGenerator
from risk_agent_epr.live.c6_audit import accounting_receipt, audit_run
from risk_agent_epr.live.c6_remote_host import plan
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.c6_remote_spec import calibration_jobs
from risk_agent_epr.live.c6_results import strict_verdict
from risk_agent_epr.live.contracts import C6_REMOTE, C7, ROLE, bindings, sha, validate_grant
from risk_agent_epr.live.provider import SingleTaskProvider
from risk_agent_epr.live.runner import SingleTaskRunner
from test_p2_d10c6_remote_r1 import NativeSDK, native_parent, no_network  # noqa: F401 (autouse)

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / "runs/phase2_p2_d10c6_remote_r1/p2_d10c6_remote_r1_20261213T094941Z_da1a9074"
HISTORY_HASH = "1ee55db9a01cb62a00f089f03c35237e28f30ed68edf205bbd1771e10f4f6a1a"


def load(path):
    return json.loads(path.read_bytes())


def test_original_failed_request_remains_blocked_and_unmodified():
    assert sha(HISTORY / "artifact_manifest.json") == HISTORY_HASH
    audit = audit_run(HISTORY, expected_protocol=C6_REMOTE)
    assert audit["verdict"] == load(HISTORY / "gate_verdict.json")
    assert audit["verdict"]["status"] == "BLOCKED"
    assert audit["verdict"]["raw_labels"] == {"CONTINUE": 1, "EPR": None, "REPLAN": 1}
    assert audit["accounting_totals"] == dict(model_requests=12, joint_tokens=41402)
    sdk = load(HISTORY / "collection/EPR/provider_audit/provider_response_audit.jsonl")
    row, = load(HISTORY / "accounting.json")["providers"][2]["wire"]
    function = sdk["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"][0]["function"]
    assert function == row["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"][0]["function"]
    payload = json.loads(function["arguments"])["candidate"]
    assert len(payload["steps"]) == 1 and payload["steps"][0]["predicates"][0]["column"] is None
    with pytest.raises(ValueError, match="Invalid predicate"):
        parse_candidate(payload)
    assert load(HISTORY / "collection/EPR/result.json")["real_qwen_calls"] == 0
    assert load(HISTORY / "collection/EPR_result.json")["real_qwen_calls"] == 1
    with pytest.raises(LiveAdmissionDenied, match="audit_protocol_mismatch"):
        audit_run(HISTORY, expected_protocol=C7)


@pytest.fixture
def candidate():
    consumed = dict(model_requests=1, tool_attempts=1, wall_seconds=1.5, agent_steps=1, joint_tokens=1024)
    context = SimpleNamespace(body=dict(evidence=dict(checkpoint_id="cp_example"),
        budget=dict(ledger_id="example", consumed=consumed)),
        view=SimpleNamespace(view_hash="a"*64, allowed_operations=["read_csv", "filter_data", "filter_records",
                            "aggregate_data", "aggregate_records", "final_answer"]))
    planner = C7PlanGenerator(ROOT)
    steps = [dict(operation="filter_data", step_id="S1", source="input.csv", expected_output_type="array",
                  predicates=[dict(column="group", operator="eq", value="blue")]),
             dict(operation="filter_records", step_id="S2", depends_on=["S1"], expected_output_type="array",
                  predicates=[dict(column="units", operator="gt", value="40")]),
             dict(operation="aggregate_records", step_id="S3", depends_on=["S2"], column="units", group_by="group",
                  metric_semantics="mean", expected_output_type="object")]
    raw = dict(plan_id="example", checkpoint_id="cp_example", public_view_hash=context.view.view_hash,
               preserved_evidence_ids=[], addressed_obligation_ids=["O1", "O2", "O3"], steps=steps,
               budget_ledger_id="example", consumed_budget=copy.deepcopy(consumed),
               budget_estimate=dict(model_requests=0, tool_attempts=3, joint_tokens=0, wall_seconds=3, agent_steps=3))
    return planner, planner.bound_schema(context), raw


def check_schema(schema, raw):
    return subprocess.run(["/usr/bin/python3", "-B", str(ROOT / "scripts/validate_p2_d10b_json.py")],
        input=json.dumps(dict(schema=schema, documents=[raw])), capture_output=True, text=True, timeout=10)


def test_distinct_valid_plan_matches_draft202012_and_parser_without_repair(candidate):
    planner, schema, raw = candidate
    original = copy.deepcopy(raw)
    assert check_schema(schema, raw).returncode == 0
    planner.check_candidate(raw, schema)
    assert parse_candidate(raw).steps[-1].metric_semantics == "mean"
    assert raw == original
    ops = {v["properties"]["operation"]["enum"][0] for v in schema["properties"]["steps"]["items"]["oneOf"]}
    assert ops == {"read_csv", "filter_data", "filter_records", "aggregate_data", "aggregate_records"}
    assert all(s not in PROMPT for s in ("97200", "data/a.csv", "north", "O001", "503", "Qwen", "y="))


@pytest.mark.parametrize("index,patch", [
    (0, {"operation": "read_csv"}), (0, {"operation": "read_file"}), (0, {"operation": "final_answer"}),
    (0, {"source": ""}), (0, {"expected_output_type": "rows"}), (0, {"depends_on": []}),
    (0, {"predicates": []}), (0, {"predicates": [{"column": None, "operator": "eq", "value": "a"}]}),
    (0, {"predicates": [{"column": "g", "operator": "in", "value": "b"}]}),
    (0, {"predicates": [{"column": "g", "operator": "eq", "value": 4}]}),
    (1, {"depends_on": []}), (1, {"depends_on": ["S1", "S2"]}), (1, {"source": "x.csv"}),
    (2, {"metric_semantics": "count"}), (2, {"group_by": None}), (2, {"column": ""}),
    (2, {"predicates": []}), (2, {"expected_output_type": "array"}), (2, {"operation": "shell"}),
])
def test_operation_specific_rejections(candidate, index, patch):
    planner, schema, raw = candidate
    raw["steps"][index].update(patch)
    assert check_schema(schema, raw).returncode == 1
    with pytest.raises(ValueError):
        planner.check_candidate(raw, schema)


@pytest.mark.parametrize("field", ["checkpoint_id", "public_view_hash", "budget_ledger_id", "consumed_budget"])
def test_context_binding_is_exact(candidate, field):
    planner, schema, raw = candidate
    if field == "consumed_budget":
        raw[field]["wall_seconds"] += 1
    else:
        raw[field] += "wrong"
    with pytest.raises(ValueError, match="binding_mismatch"):
        planner.check_candidate(raw, schema)


@pytest.mark.parametrize("field,value", [("tool_attempts", 0), ("agent_steps", 4), ("joint_tokens", 1),
    ("model_requests", False), ("wall_seconds", float("inf")), ("wall_seconds", -1), ("untracked", 1)])
def test_budget_exact_and_finite(candidate, field, value):
    planner, schema, raw = candidate
    raw["budget_estimate"][field] = value
    with pytest.raises(ValueError):
        planner.check_candidate(raw, schema)


def test_protocol_isolated_candidate_and_no_authority():
    receipt = plan(ROOT, protocol=C7)
    assert receipt["production_nonce_claims"] == receipt["model_calls"] == 0
    assert receipt["actual_terminal_confirmation_required"] is True
    with pytest.raises(LiveAdmissionDenied):
        plan(ROOT, protocol=replace(C7))
    legacy = manifest_remote(ROOT, code_freeze_commit=C7.base, run_id="p2_d10c6_remote_r1_20261214T000000Z_abcdef12")
    proposal = manifest_remote(ROOT, protocol=C7, code_freeze_commit=C7.base,
                               run_id="p2_d10c7_20261214T000000Z_abcdef12")
    for field in ("budget", "actions", "execution_order", "verifier", "model", "renderer_program_sha256",
                  "connection_limits", "renderer_limits", "identity_requirements", "tool_schema_hash"):
        assert proposal[field] == legacy[field]
    assert legacy["prompt_hash"] == hashlib.sha256(PlanGenerator.prompt.encode()).hexdigest()
    assert proposal["prompt_hash"] == hashlib.sha256(PROMPT.encode()).hexdigest() != legacy["prompt_hash"]
    assert proposal["candidate_schema_base_hash"] == canonical_hash(C7PlanGenerator(ROOT).schema)
    assert proposal["private_output"] != legacy["private_output"]
    assert not proposal["approval_received"] and not proposal["run_created"]
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, legacy, protocol=C7)
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, dict(proposal, prompt_hash=legacy["prompt_hash"]), protocol=C7)
    settings = RemoteModelSettings.from_yaml(ROOT / "configs/remote_model_continue_v2_2.yaml")
    expected = bindings(proposal, "b"*64, C7.base, settings, protocol=C7)
    old = load(HISTORY / "parent_receipt.json")["grant"]
    with pytest.raises(LiveAdmissionDenied, match="grant_scope_mismatch"):
        validate_grant(old, expected, now=datetime.now(timezone.utc), fixture=False, protocol=C7)


@pytest.mark.parametrize("synthetic,n,expected", [(True, 1, 0), (False, 0, 0), (False, 1, 1), (False, 2, 2)])
def test_provenance_uses_wire_count_not_fixture_or_step_count(synthetic, n, expected):
    stub = SimpleNamespace(batch=SimpleNamespace(offline=synthetic), wire_records=[{}]*n)
    value = SingleTaskProvider.epr_provenance(stub)
    assert value == dict(real_qwen_calls=expected, evidence_role=ROLE if synthetic else "live_d10c_single_task_engineering")


@pytest.fixture(scope="module")
def jobs():
    return calibration_jobs(ROOT)


def scripted_candidate(messages, variant):
    # Only the test double produces this response. No production code rewrites model output.
    message = fake_candidate(messages)
    payload = message.tool_calls[0].function.arguments["candidate"]
    steps = payload["steps"]
    source = steps[0]["source"]
    steps[0].pop("reason")
    steps[0]["expected_output_type"] = "array"
    for step in steps[1:]:
        step.pop("source")
        step.pop("obligation_ids", None)
    if variant in ("direct", "path_after_read"):
        steps[1].update(operation="filter_data", source=source)
        steps[1].pop("depends_on")
        if variant == "direct":
            steps.pop(0)
    if variant == "missing_metric":
        steps.pop()
    if variant == "invalid":
        steps[0]["predicates"] = [{"column": None, "operator": "eq", "value": source}]
    if variant == "lineage":
        steps[-1]["depends_on"] = [steps[1]["step_id"]]
    if variant == "failed_evidence":
        steps[1]["depends_on"] = ["E0001"]
    payload["budget_estimate"].update(agent_steps=len(steps), tool_attempts=len(steps))
    return message


class ScriptedSDK(NativeSDK):
    def __call__(self, phase):
        original = super().__call__(phase)
        def response(request):
            result = original.handle_request(request)
            if phase != "EPR" or self.mutation != "truncated":
                return result
            body = result.json()
            result.close()
            body["choices"][0]["finish_reason"] = "length"
            return httpx2.Response(200, json=body)
        return httpx2.MockTransport(response)


def run_fixture(tmp_path, monkeypatch, jobs, variant, *, protocol=C7, candidate_factory=scripted_candidate):
    import test_p2_d10c4_admission as original
    monkeypatch.setattr(original, "fake_candidate", lambda messages, _: candidate_factory(messages, variant))
    parent, identity, cpu = native_parent(tmp_path, monkeypatch, jobs, protocol=protocol)
    if variant == "window":
        count = cpu.count
        cpu.count = lambda wire: 6657 if "epr_candidate_plan" in str(wire["tool_choice"]) else count(wire)
    sdk = ScriptedSDK(parent, cpu, mutation=variant)
    runner = SingleTaskRunner(parent, fixture_provider=sdk)
    try:
        result = runner.run()
    finally:
        parent.renderer_lease.close()
    assert parent.closed and not parent.failed and len(identity.ssh) == 2 and len(cpu.processes) == len(identity.gets) == 1
    assert [row["action"] for row in result["branches"]] == ["CONTINUE", "EPR", "REPLAN"]
    assert result["branches"][0]["y"] == result["branches"][2]["y"] == 1
    epr = result["branches"][1]
    assert epr["evidence_role"] == ROLE and epr["real_qwen_calls"] == 0
    assert epr["budget"]["steps_verified"] and not epr["fallback_used"] and epr["correction_requests"] == 0
    assert sum(phase == "EPR" for phase, _ in sdk.calls) == epr["model_requests"]
    accounting = accounting_receipt(parent, runner)
    assert accounting["epr_receipt_error"] is None
    assert accounting["valid"] and accounting["cleanup_valid"] and accounting["isolation_valid"]
    assert accounting["remote_renderer"]["valid"]
    verdict = strict_verdict(result, eligibility=runner.eligibility, accounting_valid=True,
                             isolation_valid=True, cleanup_valid=True)
    for name, value in (("final_result", result), ("accounting", accounting), ("gate_verdict", verdict),
                        ("renderer_release", parent.renderer_lease.receipt())):
        write_json(parent.output / (name + ".json"), value)
    publish_manifest(parent.output)
    audited = audit_run(parent.output, expected_protocol=protocol)
    assert not audited["real_gate_pass"] and audited["verdict"] == verdict
    return parent.output, epr, verdict


@pytest.mark.parametrize("variant,tools", [("full", 5), ("path_after_read", 5)])
def test_native_success_with_exact_steps_and_resealed_tampering(tmp_path, monkeypatch, jobs, variant, tools):
    directory, epr, verdict = run_fixture(tmp_path, monkeypatch, jobs, variant)
    assert epr["status"] == "VERIFIED" and epr["y"] == 1 and verdict["status"] == "PASS"
    assert len(epr["verifier"]["checks"]) == 9 and all(epr["verifier"]["checks"].values())
    assert epr["tool_attempts"] == tools and epr["model_requests"] == 2
    assert [s["role"] for s in epr["budget"]["step_events"]] == ["planning"] + ["controlled"]*tools + ["final"]
    assert epr["budget"]["final_dispatch_completed"] is True
    planning, final = load(directory / "accounting.json")["providers"][2]["wire"]
    assert planning["context_wire"]["tools"] == final["context_wire"]["tools"]
    assert planning["context_wire"]["tools"][-1]["function"]["name"] == "epr_candidate_plan"
    assert final["context_wire"]["tool_choice"]["function"]["name"] == "final_answer"
    assert all(row["context_admission"]["prompt_tokens"] <= 6656 for row in (planning, final))
    registration = load(directory / "actual_dynamic_schema.json")
    rows = [json.loads(line) for line in (directory / "collection/EPR/epr_audit.jsonl").read_bytes().splitlines()]
    payload, = [r["value"]["raw"] for r in rows if r["kind"] == "candidate"]
    assert check_schema(registration["schema"], payload).returncode == 0
    for name, field, replacement in [
        ("collection/EPR/result", "evidence_role", "offline_fixture_not_formal"),
        ("collection/EPR_result", "real_qwen_calls", 1), ("collection/EPR_result", "y", 0),
        ("actual_dynamic_schema", "candidate_schema_hash", "replaced"),
        ("EPR_receipt", "dynamic_schema_hash", "replaced"), ("gate_verdict", "status", "BLOCKED"),
        ("accounting", "synthetic_fixture", False)]:
        path = directory / (name + ".json")
        original = path.read_bytes()
        value = json.loads(original)
        value[field] = replacement
        path.write_text(json.dumps(value))
        manifest = directory / "artifact_manifest.json"
        inventory = load(manifest)
        inventory[path.relative_to(directory).as_posix()] = dict(sha256=sha(path), size_bytes=path.stat().st_size)
        manifest.write_text(json.dumps(inventory))
        with pytest.raises(LiveAdmissionDenied, match="C7_"):
            audit_run(directory)
        path.write_bytes(original)
        inventory[path.relative_to(directory).as_posix()] = dict(sha256=sha(path), size_bytes=path.stat().st_size)
        manifest.write_text(json.dumps(inventory))


@pytest.mark.parametrize("variant,status,calls", [
    ("missing_metric", "REJECT", 1), ("lineage", "REJECT", 1), ("failed_evidence", "REJECT", 1),
    ("invalid", "CANDIDATE_PARSE_FAILURE", 1), ("truncated", "TRUNCATED_OUTPUT", 1),
    ("window", "BLOCKED_CONTEXT_BUDGET", 0)])
def test_native_failure_has_no_controlled_tools_final_repair_or_fallback(tmp_path, monkeypatch, jobs, variant, status, calls):
    _, epr, verdict = run_fixture(tmp_path, monkeypatch, jobs, variant)
    assert verdict["status"] == "BLOCKED" and epr["status"] == status and epr["y"] is None
    assert epr["tool_attempts"] == epr["final_answer_requests"] == 0
    assert epr["candidate_requests"] == len(epr["budget"]["step_events"]) == calls
    if status == "REJECT":
        assert epr["validator"]["decision"] == status
    else:
        assert "validator" not in epr


def test_path_filter_without_prior_full_source_stops_on_incomplete_selection(tmp_path, monkeypatch, jobs):
    directory, epr, verdict = run_fixture(tmp_path, monkeypatch, jobs, "direct")
    assert epr["status"] == "UNKNOWN" and epr["y"] is None and verdict["status"] == "BLOCKED"
    assert epr["tool_attempts"] == 1 and epr["final_answer_requests"] == 0
    rows = [json.loads(line) for line in (directory / "collection/EPR/epr_audit.jsonl").read_bytes().splitlines()]
    last = [r["value"]["result"] for r in rows if r["kind"] == "residual_validation"][-1]
    assert last["decision"] == "UNKNOWN"
    assert any(i["violation_code"] == "UNKNOWN_SELECTION_COMPLETENESS" for i in last["issues"])
