"""C10 accepts only the empty CSV dependency syntax and preserves raw evidence."""
import copy
from dataclasses import replace
from datetime import datetime, timezone
import json
from types import SimpleNamespace

import pytest

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_epr.candidate import parse_candidate
from risk_agent_epr.integration.c9_planner import C9PlanGenerator
from risk_agent_epr.integration.c10_planner import C10PlanGenerator
from risk_agent_epr.integration.executor import arguments_for, validate_binding
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_remote_host import plan
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import C9, C10, bindings, sha, validate_grant
from risk_agent_epr.models import digest
from test_p2_d10c6_remote_r1 import no_network  # noqa: F401
from test_p2_d10c7 import ROOT, check_schema, jobs, load, run_fixture, scripted_candidate  # noqa: F401

HISTORY = ROOT / "runs/phase2_p2_d10c9/p2_d10c9_20261214T082659Z_a7aeaac7"
ROOT_HASH = "fda8b833dc220cade8d7bc8a86795576791b9db5b0e87a154f9c74348bf75e76"
CANDIDATE_HASH = "d931fcc06f7d258cc52e8a51f10e770d04c6d90819665de3f8433e8db9c86f9e"


@pytest.fixture
def historical():
    assert sha(HISTORY / "artifact_manifest.json") == ROOT_HASH
    frame = json.loads((HISTORY / "collection/EPR/epr_audit.jsonl").read_bytes().splitlines()[0])["value"]
    body = frame["public"]
    context = SimpleNamespace(view=SimpleNamespace(**body["public_view"]), body=body)
    wire, = load(HISTORY / "accounting.json")["providers"][2]["wire"]
    call, = wire["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"]
    raw = json.loads(call["function"]["arguments"])["candidate"]
    assert digest(raw) == CANDIDATE_HASH
    return context, raw


def test_original_response_validates_without_edits_and_c9_stays_blocked(historical):
    context, raw = historical
    assert raw["steps"][0]["depends_on"] == []
    old, new = C9PlanGenerator(ROOT), C10PlanGenerator(ROOT)
    frozen = load(HISTORY / "actual_dynamic_schema.json")["schema"]
    assert old.bound_schema(context) == frozen
    assert check_schema(frozen, raw).returncode == 1
    with pytest.raises(ValueError, match=r"steps\[0\].read_csv.depends_on:extra_forbidden"):
        old.check_candidate(raw, frozen)
    schema = new.bound_schema(context)
    assert check_schema(schema, raw).returncode == 0
    new.check_candidate(raw, schema)
    candidate = parse_candidate(raw)
    for step in candidate.steps:
        validate_binding(step, set(context.view.allowed_operations))
    assert arguments_for(candidate.steps[0], None, {}) == {"path": raw["steps"][0]["source"]}
    assert digest(raw) == CANDIDATE_HASH
    audit = audit_run(HISTORY, expected_protocol=C9)
    assert audit["verdict"]["status"] == "BLOCKED"
    assert audit["verdict"]["raw_labels"] == {"CONTINUE": 1, "EPR": None, "REPLAN": 1}
    assert audit["accounting_totals"] == dict(model_requests=12, joint_tokens=41655)
    with pytest.raises(LiveAdmissionDenied, match="audit_protocol_mismatch"):
        audit_run(HISTORY, expected_protocol=C10)
    assert sha(HISTORY / "artifact_manifest.json") == ROOT_HASH


@pytest.mark.parametrize("explicit", [True, False])
def test_empty_and_omitted_are_distinct_originals_with_same_binding(historical, explicit):
    context, original = historical
    sample = copy.deepcopy(original)
    if not explicit:
        del sample["steps"][0]["depends_on"]
    before = digest(sample)
    planner = C10PlanGenerator(ROOT)
    schema = planner.bound_schema(context)
    planner.check_candidate(sample, schema)
    assert check_schema(schema, sample).returncode == 0
    assert digest(sample) == before and (before == CANDIDATE_HASH) is explicit
    assert ("depends_on" in sample["steps"][0]) is explicit
    assert parse_candidate(sample) == parse_candidate(original)


@pytest.mark.parametrize("value", [None, False, 0, "", "[]", {}, [""], ["S002"], ["E0001"], [None], ["a", "b"]])
def test_csv_rejects_other_values(historical, value):
    context, raw = historical
    raw["steps"][0]["depends_on"] = value
    before = digest(raw)
    planner = C10PlanGenerator(ROOT)
    schema = planner.bound_schema(context)
    assert check_schema(schema, raw).returncode == 1
    with pytest.raises(ValueError):
        planner.check_candidate(raw, schema)
    assert digest(raw) == before


@pytest.mark.parametrize("index", [1, 3])
@pytest.mark.parametrize("value", [None, [], ["S001", "S002"], [""], "S001"])
def test_record_inputs_still_require_exactly_one_nonempty_id(historical, index, value):
    context, raw = historical
    raw["steps"][index]["depends_on"] = value
    planner = C10PlanGenerator(ROOT)
    schema = planner.bound_schema(context)
    assert check_schema(schema, raw).returncode == 1
    with pytest.raises(ValueError):
        planner.check_candidate(raw, schema)


@pytest.mark.parametrize("operation", ["list_files", "read_file", "filter_data", "aggregate_data"])
def test_other_file_operations_still_forbid_empty_dependencies(operation):
    step = dict(operation=operation, step_id="R", source="source.csv", expected_output_type="array")
    if operation == "filter_data":
        step["predicates"] = [dict(column="x", operator="gt", value="1")]
    elif operation == "aggregate_data":
        step.update(column="x", group_by="g", metric_semantics="sum", expected_output_type="object")
    elif operation == "read_file":
        step["expected_output_type"] = "string"
    planner = C10PlanGenerator(ROOT)
    schema = planner.schema["properties"]["steps"]["items"]
    assert check_schema(schema, step).returncode == 0
    planner.step_adapter.validate_python(step, strict=True)
    step["depends_on"] = []
    assert check_schema(schema, step).returncode == 1
    with pytest.raises(ValueError):
        planner.step_adapter.validate_python(step, strict=True)


@pytest.mark.parametrize("variant", ["unknown_field", "change_source", "skip_filter", "wrong_metric", "cost"])
def test_no_bypass_of_c9_checks(historical, variant):
    context, raw = historical
    if variant == "unknown_field":
        raw["steps"][0]["extra"] = []
    elif variant == "change_source":
        raw["steps"][0]["source"] = "different.csv"
    elif variant == "skip_filter":
        raw["steps"][2]["depends_on"] = [raw["steps"][0]["step_id"]]
    elif variant == "wrong_metric":
        raw["steps"][4]["metric_semantics"] = "sum"
    else:
        raw["budget_estimate"]["agent_steps"] = 1
    planner = C10PlanGenerator(ROOT)
    with pytest.raises(ValueError):
        planner.check_candidate(raw, planner.bound_schema(context))


def test_c10_scope_changes_declaration_only_and_rejects_c9():
    receipt = plan(ROOT, protocol=C10)
    assert not receipt["inference_policy"]["per_call_confirmation_required"]
    assert receipt["confirmation_scope"] == "single_gate_shared_infrastructure"
    assert receipt["model_calls"] == receipt["production_nonce_claims"] == 0
    with pytest.raises(LiveAdmissionDenied):
        plan(ROOT, protocol=replace(C10))
    old = manifest_remote(ROOT, protocol=C9, code_freeze_commit=C10.base, run_id="p2_d10c9_20261214T000000Z_0123abcd")
    new = manifest_remote(ROOT, protocol=C10, code_freeze_commit=C10.base, run_id="p2_d10c10_20261214T000000Z_0123abcd")
    for key in ("budget", "actions", "execution_order", "verifier", "model", "prompt_hashes",
                "renderer_program_sha256", "connection_limits", "renderer_limits",
                "identity_requirements", "tool_schema_hash", "inference_policy"):
        assert new[key] == old[key]
    assert new["candidate_schema_base_hash"] != old["candidate_schema_base_hash"]
    assert new["private_output"] != old["private_output"]
    assert not new["approval_received"] and not new["run_created"]
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, old, protocol=C10)
    settings = RemoteModelSettings.from_yaml(ROOT / "configs/remote_model_continue_v2_2.yaml")
    expected = bindings(new, "b"*64, C10.base, settings, protocol=C10)
    with pytest.raises(LiveAdmissionDenied):
        validate_grant(load(HISTORY / "parent_receipt.json")["grant"], expected,
                       now=datetime.now(timezone.utc), fixture=False, protocol=C10)


def response(messages, variant):
    msg = scripted_candidate(messages, variant)
    steps = msg.tool_calls[0].function.arguments["candidate"]["steps"]
    if variant != "omitted":
        steps[0]["depends_on"] = []
    if variant == "nonempty":
        steps[0]["depends_on"] = ["E0001"]
    elif variant == "null":
        steps[0]["depends_on"] = None
    elif variant == "records":
        steps[1]["depends_on"] = []
    elif variant == "metric":
        steps[-1]["depends_on"] = []
    return msg


@pytest.mark.parametrize("variant", ["empty", "omitted", "path_after_read"])
def test_native_success(tmp_path, monkeypatch, jobs, variant):
    directory, epr, verdict = run_fixture(tmp_path, monkeypatch, jobs, variant, protocol=C10, candidate_factory=response)
    assert verdict["status"] == "PASS" and epr["status"] == "VERIFIED" and epr["y"] == 1
    assert len(epr["verifier"]["checks"]) == 9 and all(epr["verifier"]["checks"].values())
    assert epr["model_requests"] == 2 and epr["tool_attempts"] == 5
    assert epr["budget"]["final_dispatch_completed"] and epr["final_answer_requests"] == 1
    events = epr["budget"]["step_events"]
    assert [s["number"] for s in events] == list(range(2, 9))
    assert [s["role"] for s in events] == ["planning"] + ["controlled"]*5 + ["final"]
    planning, final = load(directory / "accounting.json")["providers"][2]["wire"]
    assert planning["context_wire"]["tools"] == final["context_wire"]["tools"]
    assert all(w["context_admission"]["prompt_tokens"] <= 6656 for w in (planning, final))
    call, = planning["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"]
    raw = json.loads(call["function"]["arguments"])["candidate"]
    read = raw["steps"][0]
    assert ("depends_on" in read) == (variant != "omitted")
    assert read.get("depends_on", []) == []
    rows = list(map(json.loads, (directory / "collection/EPR/epr_audit.jsonl").read_bytes().splitlines()))
    candidate, = [r["value"] for r in rows if r["kind"] == "candidate"]
    dispatch = [r["value"] for r in rows if r["kind"] == "dispatch"]
    assert candidate["raw"] == raw and candidate["candidate_hash"] == digest(raw) == epr["candidate_plan_hash"]
    assert len(dispatch) == 5 and dispatch[0]["arguments_hash"] == digest({"path": read["source"]})
    assert check_schema(load(directory / "actual_dynamic_schema.json")["schema"], raw).returncode == 0


@pytest.mark.parametrize("variant,status,calls", [
    ("nonempty", "CANDIDATE_PARSE_FAILURE", 1), ("null", "CANDIDATE_PARSE_FAILURE", 1),
    ("records", "CANDIDATE_PARSE_FAILURE", 1), ("metric", "CANDIDATE_PARSE_FAILURE", 1),
    ("truncated", "TRUNCATED_OUTPUT", 1), ("window", "BLOCKED_CONTEXT_BUDGET", 0)])
def test_native_failure(tmp_path, monkeypatch, jobs, variant, status, calls):
    _, epr, verdict = run_fixture(tmp_path, monkeypatch, jobs, variant, protocol=C10, candidate_factory=response)
    assert verdict["status"] == "BLOCKED" and epr["y"] is None and epr["status"] == status
    assert epr["tool_attempts"] == epr["final_answer_requests"] == 0
    assert epr["candidate_requests"] == len(epr["budget"]["step_events"]) == calls
    assert "validator" not in epr
