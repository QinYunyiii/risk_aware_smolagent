"""C8 uses fixed historical inputs and a network-disabled native transport."""
import copy
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_epr.candidate import parse_candidate
from risk_agent_epr.integration.c7_planner import C7PlanGenerator
from risk_agent_epr.integration.c8_planner import C8PlanGenerator, PROMPT
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_remote_host import plan
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import C7, C8, bindings, sha, validate_grant
from test_p2_d10c6_remote_r1 import no_network  # noqa: F401
from test_p2_d10c7 import ROOT, check_schema, jobs, load, run_fixture, scripted_candidate  # noqa: F401

HISTORY = ROOT / "runs/phase2_p2_d10c7/p2_d10c7_20261214T072137Z_15f12d19"
HISTORY_HASH = "66b54cc1ac6b84d9a5ef70298c5ddba6439a02b816a83cc93c7635ad2772edf8"


@pytest.fixture
def history():
    assert sha(HISTORY / "artifact_manifest.json") == HISTORY_HASH
    frame = json.loads((HISTORY / "collection/EPR/epr_audit.jsonl").read_bytes().splitlines()[0])["value"]
    body = frame["public"]
    context = SimpleNamespace(body=body, view=SimpleNamespace(**body["public_view"]))
    row, = load(HISTORY / "accounting.json")["providers"][2]["wire"]
    call, = row["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"]
    return context, json.loads(call["function"]["arguments"])["candidate"]


def test_c7_history_remains_blocked_and_raw_candidate_fails(history):
    context, raw = history
    audit = audit_run(HISTORY, expected_protocol=C7)
    assert audit["verdict"] == load(HISTORY / "gate_verdict.json")
    assert audit["verdict"]["status"] == "BLOCKED"
    assert audit["verdict"]["raw_labels"] == {"CONTINUE": 1, "EPR": None, "REPLAN": 0}
    assert audit["accounting_totals"] == dict(model_requests=11, joint_tokens=37281)
    assert len(raw["steps"]) == 5 and raw["budget_estimate"]["agent_steps"] == raw["budget_estimate"]["tool_attempts"] == 1
    assert raw["steps"][-1]["column"] == raw["steps"][-1]["group_by"]
    assert check_schema(C7PlanGenerator(ROOT).bound_schema(context), raw).returncode == 0
    planner = C8PlanGenerator(ROOT)
    snapshot = copy.deepcopy(raw)
    schema = planner.bound_schema(context)
    assert check_schema(schema, raw).returncode == 1
    with pytest.raises(ValueError, match="candidate_step_cost_mismatch"):
        planner.check_candidate(raw, schema)
    assert raw == snapshot
    with pytest.raises(LiveAdmissionDenied, match="audit_protocol_mismatch"):
        audit_run(HISTORY, expected_protocol=C8)


@pytest.fixture
def specimen(history):
    # Separate synthetic payload for independent negative tests, never executed as a real response.
    context, source = history
    sample = copy.deepcopy(source)
    sample["budget_estimate"].update(agent_steps=5, tool_attempts=5)
    sample["steps"][-1]["column"] = sample["steps"][-2]["column"]
    planner = C8PlanGenerator(ROOT)
    return planner, planner.bound_schema(context), sample


def test_both_filters_and_parallel_metrics_remain_expressible(specimen):
    planner, schema, raw = specimen
    assert check_schema(schema, raw).returncode == 0
    planner.check_candidate(raw, schema)
    assert len(parse_candidate(raw).steps) == 5
    assert raw["steps"][1]["predicates"][0]["column"] != raw["steps"][-1]["column"]
    assert all(s not in PROMPT for s in ("97200", "data/a.csv", "north", "O001", "503", "Qwen", "y="))


@pytest.mark.parametrize("field,value", [
    ("tool_attempts", 1), ("tool_attempts", 4), ("agent_steps", 1), ("agent_steps", 4),
    ("column", "region"), ("group_by", "value"), ("metric_semantics", "mean"), ("steps", 4)])
def test_independent_wire_and_local_rejections(specimen, field, value):
    planner, schema, sample = specimen
    if field in ("tool_attempts", "agent_steps"):
        sample["budget_estimate"][field] = value
    elif field == "steps":
        sample["steps"].pop()
        sample["budget_estimate"].update(agent_steps=value, tool_attempts=value)
    else:
        sample["steps"][-1][field] = value
    snapshot = copy.deepcopy(sample)
    assert check_schema(schema, sample).returncode == 1
    with pytest.raises(ValueError):
        planner.check_candidate(sample, schema)
    assert sample == snapshot


def test_scope_is_derived_per_context_without_changing_base(history):
    context, _ = history
    planner = C8PlanGenerator(ROOT)
    original = copy.deepcopy(planner.schema)
    metrics = context.body["obligations"][-2:]
    metrics[0].update(column="units", required_semantics="mean")
    for metric in metrics:
        metric["group_by"] = "department"
    body = copy.deepcopy(context.body)
    fields = planner.bound_schema(context)["properties"]
    properties = fields["steps"]["items"]["properties"]
    assert properties["column"] == {"const": "units"} and properties["group_by"] == {"const": "department"}
    assert properties["metric_semantics"] == {"enum": ["mean", "row_count"]}
    assert fields["steps"]["minItems"] == fields["steps"]["maxItems"] == 5
    assert fields["consumed_budget"]["const"]["tool_attempts"] == 1
    assert fields["budget_estimate"]["properties"]["tool_attempts"] == {"const": 5}
    assert context.body == body and planner.schema == original


@pytest.mark.parametrize("variant", ["evidence", "partial", "satisfied", "missing_filter", "single_metric",
    "ambiguous", "extra_source", "distinct_group", "distinct_scope", "missing_measure", "other", "duplicate"])
def test_no_unproven_fixed_cost_or_cross_scope_constants(history, variant):
    context, _ = history
    obs = context.body["obligations"]
    if variant in ("evidence", "partial"):
        context.body["evidence"]["current"][0]["status"] = "VERIFIED" if variant == "evidence" else "PARTIAL"
    elif variant == "satisfied":
        obs[0]["status"] = "SATISFIED"
    elif variant == "missing_filter":
        obs.pop(0)
    elif variant == "single_metric":
        obs.pop()
    elif variant == "ambiguous":
        obs[-1].update(required_semantics="mean", column="units")
    elif variant == "extra_source":
        obs[-1]["required_source"] = ["other.csv"]
    elif variant == "distinct_group":
        obs[-1]["group_by"] = "city"
    elif variant == "distinct_scope":
        obs[-1]["required_scope"].pop()
    elif variant == "missing_measure":
        obs[-2]["column"] = None
    elif variant == "other":
        obs[0]["required_semantics"] = "unknown"
    else:
        obs[-1]["required_semantics"] = "sum"
        obs[-1]["column"] = "value"
    fields = C8PlanGenerator(ROOT).bound_schema(context)["properties"]
    assert fields["steps"]["minItems"] == 1
    for counter in ("agent_steps", "tool_attempts"):
        assert "const" not in fields["budget_estimate"]["properties"][counter]
    if variant in ("ambiguous", "extra_source", "distinct_group", "distinct_scope", "missing_measure", "other"):
        assert "const" not in fields["steps"]["items"]["properties"]["column"]


def test_inference_policy_is_separate_from_shared_infrastructure_and_c7_grants():
    receipt = plan(ROOT, protocol=C8)
    assert receipt["production_nonce_claims"] == receipt["model_calls"] == 0
    assert receipt["actual_terminal_confirmation_required"] is True
    assert receipt["confirmation_scope"] == "single_gate_shared_infrastructure"
    assert receipt["inference_policy"]["per_call_confirmation_required"] is False
    assert receipt["inference_policy"]["shared_infrastructure_included"] is False
    with pytest.raises(LiveAdmissionDenied):
        plan(ROOT, protocol=replace(C8))
    previous = manifest_remote(ROOT, protocol=C7, code_freeze_commit=C8.base,
                               run_id="p2_d10c7_20261214T000000Z_abcdef12")
    proposal = manifest_remote(ROOT, protocol=C8, code_freeze_commit=C8.base,
                               run_id="p2_d10c8_20261214T000000Z_abcdef12")
    for key in ("budget", "actions", "execution_order", "verifier", "model", "renderer_program_sha256",
                "connection_limits", "renderer_limits", "identity_requirements", "tool_schema_hash"):
        assert proposal[key] == previous[key]
    assert proposal["prompt_hash"] == hashlib.sha256(PROMPT.encode()).hexdigest() != previous["prompt_hash"]
    assert proposal["private_output"] != previous["private_output"]
    assert not proposal["approval_received"] and not proposal["run_created"]
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, previous, protocol=C8)
    settings = RemoteModelSettings.from_yaml(ROOT / "configs/remote_model_continue_v2_2.yaml")
    expected = bindings(proposal, "b"*64, C8.base, settings, protocol=C8)
    assert expected["inference_policy"] == receipt["inference_policy"]
    old = load(HISTORY / "parent_receipt.json")["grant"]
    with pytest.raises(LiveAdmissionDenied):
        validate_grant(old, expected, now=datetime.now(timezone.utc), fixture=False, protocol=C8)
    proposal["inference_policy"]["shared_infrastructure_included"] = True
    with pytest.raises(LiveAdmissionDenied, match="C8_inference_scope"):
        bindings(proposal, "b"*64, C8.base, settings, protocol=C8)


def scripted_c8(messages, variant):
    message = scripted_candidate(messages, variant)
    payload = message.tool_calls[0].function.arguments["candidate"]
    if variant == "copied_cost":
        payload["budget_estimate"].update(tool_attempts=1, agent_steps=1)
    if variant == "category":
        payload["steps"][-1]["column"] = payload["steps"][-1]["group_by"]
    return message


@pytest.mark.parametrize("variant", ["full", "path_after_read"])
def test_native_success_and_resealed_edits(tmp_path, monkeypatch, jobs, variant):
    directory, epr, verdict = run_fixture(tmp_path, monkeypatch, jobs, variant, protocol=C8)
    assert verdict["status"] == "PASS" and epr["status"] == "VERIFIED" and epr["y"] == 1
    assert epr["tool_attempts"] == 5 and epr["model_requests"] == 2
    assert len(epr["verifier"]["checks"]) == 9 and all(epr["verifier"]["checks"].values())
    assert [s["role"] for s in epr["budget"]["step_events"]] == ["planning"] + ["controlled"]*5 + ["final"]
    assert epr["budget"]["final_dispatch_completed"] is True
    planning, final = load(directory / "accounting.json")["providers"][2]["wire"]
    assert planning["context_wire"]["tools"] == final["context_wire"]["tools"]
    assert all(row["context_admission"]["prompt_tokens"] <= 6656 for row in (planning, final))
    schema = load(directory / "actual_dynamic_schema.json")["schema"]
    assert schema["properties"]["steps"]["minItems"] == 5
    # Keep the original mock run available for independent audit after the test.
    original = directory
    directory = shutil.copytree(original, tmp_path / "tampered")
    # The source record has an absolute path. Bind the duplicate to its OWN copy
    # and prove it passes the complete location check before the negative case.
    result_path = directory / "final_result.json"
    result = load(result_path)
    source, = result["sources"]
    source["directory"] = str(directory / Path(source["directory"]).relative_to(original))
    result_path.write_text(json.dumps(result))
    root_manifest = directory / "artifact_manifest.json"
    inventory = load(root_manifest)
    inventory[result_path.name] = dict(sha256=sha(result_path), size_bytes=result_path.stat().st_size)
    root_manifest.write_text(json.dumps(inventory))
    assert audit_run(directory, expected_protocol=C8)["verdict"] == verdict
    path = directory / "collection/EPR/epr_audit.jsonl"
    events = [json.loads(line) for line in path.read_bytes().splitlines()]
    candidate, = [e["value"] for e in events if e["kind"] == "candidate"]
    assert check_schema(schema, candidate["raw"]).returncode == 0
    if variant == "full":
        candidate["raw"]["steps"][-1]["column"] = "other"
    else:
        events[0]["value"]["public"]["obligations"][-2]["column"] = "other"
    path.write_text("".join(json.dumps(e) + "\n" for e in events))
    for parent in (path.parent, directory / "collection", directory):
        manifest = parent / "artifact_manifest.json"
        if not manifest.exists():
            continue
        inventory = load(manifest)
        for name in inventory:
            item = parent / name
            inventory[name] = dict(sha256=sha(item), size_bytes=item.stat().st_size)
        manifest.write_text(json.dumps(inventory))
    with pytest.raises(LiveAdmissionDenied, match="C8_candidate_payload|C8_public_declaration"):
        audit_run(directory, expected_protocol=C8)
    assert audit_run(original, expected_protocol=C8)["verdict"] == verdict


@pytest.mark.parametrize("variant,status,calls", [
    ("copied_cost", "CANDIDATE_PARSE_FAILURE", 1), ("category", "CANDIDATE_PARSE_FAILURE", 1),
    ("missing_metric", "CANDIDATE_PARSE_FAILURE", 1), ("invalid", "CANDIDATE_PARSE_FAILURE", 1),
    ("lineage", "REJECT", 1), ("failed_evidence", "REJECT", 1), ("truncated", "TRUNCATED_OUTPUT", 1),
    ("window", "BLOCKED_CONTEXT_BUDGET", 0)])
def test_native_failures_without_repair(tmp_path, monkeypatch, jobs, variant, status, calls):
    _, epr, verdict = run_fixture(tmp_path, monkeypatch, jobs, variant, protocol=C8, candidate_factory=scripted_c8)
    assert verdict["status"] == "BLOCKED" and epr["status"] == status and epr["y"] is None
    assert epr["tool_attempts"] == epr["final_answer_requests"] == 0
    assert epr["candidate_requests"] == len(epr["budget"]["step_events"]) == calls
    assert ("validator" in epr) == (status == "REJECT")
