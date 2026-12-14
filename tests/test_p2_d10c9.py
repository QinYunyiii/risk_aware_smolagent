"""Offline regression for public dataflow, native accounting and scoped C9 evidence."""
import copy
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
from types import SimpleNamespace

import pytest

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_epr.integration.c8_planner import C8PlanGenerator
from risk_agent_epr.integration.c9_planner import C9PlanGenerator, PROMPT
from risk_agent_epr.integration.planner import planning_messages
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_remote_host import plan
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import C8, C9, bindings, sha, validate_grant
from risk_agent_epr.models import canonical, digest
from test_p2_d10c6_remote_r1 import no_network  # noqa: F401
from test_p2_d10c7 import ROOT, check_schema, jobs, load, run_fixture, scripted_candidate  # noqa: F401

HISTORY = ROOT / "runs/phase2_p2_d10c8/p2_d10c8_20261214T080834Z_c53722d5"
HISTORY_HASH = "7a377ad710164ee962c34cf842011060683e97bec594c6b4fc7a61e5faabf58a"


@pytest.fixture
def context():
    frame = json.loads((HISTORY / "collection/EPR/epr_audit.jsonl").read_bytes().splitlines()[0])["value"]
    body = frame["public"]
    return SimpleNamespace(body=body, view=SimpleNamespace(**body["public_view"]),
                           planning_json=canonical(frame["planning"]))


def test_frozen_c8_evidence_and_new_protocol_rejection(context):
    assert sha(HISTORY / "artifact_manifest.json") == HISTORY_HASH
    audit = audit_run(HISTORY, expected_protocol=C8)
    assert audit["verdict"]["status"] == "BLOCKED"
    assert audit["verdict"]["raw_labels"] == {"CONTINUE": 1, "EPR": None, "REPLAN": 1}
    assert audit["accounting_totals"] == dict(model_requests=11, joint_tokens=37134)
    with pytest.raises(LiveAdmissionDenied, match="audit_protocol_mismatch"):
        audit_run(HISTORY, expected_protocol=C9)
    wire, = load(HISTORY / "accounting.json")["providers"][2]["wire"]
    call, = wire["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"]
    raw = json.loads(call["function"]["arguments"])["candidate"]
    snapshot = digest(raw)
    assert len(raw["steps"][3]["depends_on"]) == 2
    assert [s.get("metric_semantics") for s in raw["steps"] if "metric_semantics" in s] == ["row_count"]
    for generator in (C8PlanGenerator, C9PlanGenerator):
        planner = generator(ROOT)
        schema = planner.bound_schema(context)
        assert check_schema(schema, raw).returncode == 1
        with pytest.raises(ValueError, match="depends_on:too_long"):
            planner.check_candidate(raw, schema)
    assert snapshot == digest(raw)


def response(messages, variant):
    message = scripted_candidate(messages, variant)
    raw = message.tool_calls[0].function.arguments["candidate"]
    steps = raw["steps"]
    if variant == "two_inputs":
        steps[2]["depends_on"] = ["READ", "F1"]
    elif variant == "restart":
        steps[2].pop("depends_on")
        steps[2].update(operation="filter_data", source=steps[0]["source"])
    elif variant == "skip_filter":
        steps[2]["depends_on"] = ["READ"]
    elif variant == "duplicate_count":
        steps[3]["metric_semantics"] = steps[4]["metric_semantics"]
    elif variant == "nested_metrics":
        steps[-1]["depends_on"] = [steps[-2]["step_id"]]
    elif variant == "reverse_metrics":
        steps[-1], steps[-2] = steps[-2], steps[-1]
    elif variant == "predicate_swap":
        steps[1]["predicates"], steps[2]["predicates"] = steps[2]["predicates"], steps[1]["predicates"]
    elif variant == "copied_cost":
        raw["budget_estimate"].update(agent_steps=1, tool_attempts=1)
    elif variant == "wrong_column":
        steps[-1]["column"] = steps[-1]["group_by"]
    elif variant == "duplicate_id":
        steps[-1]["step_id"] = steps[0]["step_id"]
    elif variant == "source_swap":
        steps[0]["source"] = "foreign.csv"
    elif variant == "unknown_id":
        raw["addressed_obligation_ids"][-1] = "imaginary"
    elif variant == "stale":
        raw["preserved_evidence_ids"] = ["E0001"]
    return message


def sample(context, variant="full"):
    return response(planning_messages(context, PROMPT), variant).tool_calls[0].function.arguments["candidate"]


@pytest.mark.parametrize("variant", ["full", "path_after_read", "reverse_metrics"])
def test_independent_step_names_and_metric_order(context, variant):
    planner = C9PlanGenerator(ROOT)
    raw = sample(context, variant)
    names = {s["step_id"]: f"my_id_{i}" for i, s in enumerate(raw["steps"])}
    for step in raw["steps"]:
        step["step_id"] = names[step["step_id"]]
        if "depends_on" in step:
            step["depends_on"] = [names[d] for d in step["depends_on"]]
    raw["addressed_obligation_ids"].reverse()
    before = copy.deepcopy(raw)
    schema = planner.bound_schema(context)
    assert check_schema(schema, raw).returncode == 0
    planner.check_candidate(raw, schema)
    assert raw == before
    assert all(s not in PROMPT for s in ["97200", "north", "data/a.csv", "O001", "503", "Qwen", "y="])


@pytest.mark.parametrize("variant", [
    "restart", "two_inputs", "duplicate_count", "predicate_swap", "source_swap", "unknown_id", "stale",
    "missing_metric", "wrong_column", "copied_cost", "skip_filter", "lineage", "nested_metrics",
    "failed_evidence", "duplicate_id"])
def test_reject_without_editing_payload(context, variant):
    planner = C9PlanGenerator(ROOT)
    schema = planner.bound_schema(context)
    raw = sample(context, variant)
    before = copy.deepcopy(raw)
    # Arbitrary foreign keys must be compared to actual model-selected IDs locally.
    links = {"skip_filter", "lineage", "nested_metrics", "failed_evidence", "duplicate_id"}
    assert check_schema(schema, raw).returncode == (0 if variant in links else 1)
    with pytest.raises(ValueError):
        planner.check_candidate(raw, schema)
    assert raw == before


@pytest.mark.parametrize("variant", ["partial", "usable", "other_scope", "less_work", "other_source",
                                     "unknown", "unavailable", "ambiguous"])
def test_unproved_chain_does_not_specialize(context, variant):
    obs = context.body["obligations"]
    if variant in ("partial", "usable"):
        context.body["evidence"]["current"][0]["status"] = "PARTIAL" if variant == "partial" else "TOOL_REPORTED"
    elif variant == "other_scope":
        obs[-1]["required_scope"].pop()
    elif variant == "less_work":
        obs.pop()
    elif variant == "other_source":
        obs[-1]["required_source"] = ["another.csv"]
    elif variant == "unknown":
        obs[0]["required_semantics"] = "unknown"
    elif variant == "unavailable":
        context.view.allowed_operations.remove("filter_records")
    else:
        obs[-1].update(required_semantics="mean", column="price")
    assert C9PlanGenerator(ROOT).bound_schema(context) == C8PlanGenerator(ROOT).bound_schema(context)


def test_different_predicates_measures_metric_names_and_permuted_ledger(context):
    raw = sample(context)
    predicates = [dict(column="team", operator="eq", value="red"), dict(column="units", operator="gt", value="12")]
    for i, o in enumerate(context.body["obligations"]):
        o.update(required_scope=predicates[:i+1], required_source=["orders.csv"], obligation_id=f"pub{i}")
        raw["addressed_obligation_ids"][i] = o["obligation_id"]
        if i >= 2:
            o["group_by"] = "team"
        if i == 2:
            o.update(required_semantics="mean", column="units")
    context.body["obligations"].reverse()
    steps = raw["steps"]
    steps[0]["source"] = "orders.csv"
    for step, predicate in zip(steps[1:3], predicates):
        step["predicates"] = [predicate]
    steps[3]["metric_semantics"] = "mean"
    for step in steps[3:]:
        step.update(column="units", group_by="team")
    planner = C9PlanGenerator(ROOT)
    before = copy.deepcopy(context.body)
    schema = planner.bound_schema(context)
    assert check_schema(schema, raw).returncode == 0
    planner.check_candidate(raw, schema)
    assert context.body == before


def test_stage_isolation_and_no_model_confirmation():
    receipt = plan(ROOT, protocol=C9)
    assert receipt["production_nonce_claims"] == receipt["model_calls"] == 0
    assert not receipt["inference_policy"]["per_call_confirmation_required"]
    assert receipt["confirmation_scope"] == "single_gate_shared_infrastructure"
    with pytest.raises(LiveAdmissionDenied):
        plan(ROOT, protocol=replace(C9))
    old = manifest_remote(ROOT, protocol=C8, code_freeze_commit=C9.base, run_id="p2_d10c8_20261214T000000Z_0123abcd")
    current = manifest_remote(ROOT, protocol=C9, code_freeze_commit=C9.base, run_id="p2_d10c9_20261214T000000Z_0123abcd")
    for name in ("budget", "actions", "execution_order", "verifier", "model", "connection_limits", "renderer_limits",
                 "identity_requirements", "tool_schema_hash", "inference_policy", "renderer_program_sha256"):
        assert old[name] == current[name]
    assert current["prompt_hash"] == hashlib.sha256(PROMPT.encode()).hexdigest() != old["prompt_hash"]
    assert current["private_output"] != old["private_output"]
    assert not current["approval_received"] and not current["run_created"]
    settings = RemoteModelSettings.from_yaml(ROOT / "configs/remote_model_continue_v2_2.yaml")
    expected = bindings(current, "a"*64, C9.base, settings, protocol=C9)
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, old, protocol=C9)
    with pytest.raises(LiveAdmissionDenied):
        validate_grant(load(HISTORY / "parent_receipt.json")["grant"], expected,
                       now=datetime.now(timezone.utc), fixture=False, protocol=C9)


def test_native_reversed_metrics_do_not_repair_the_final_answer(tmp_path, monkeypatch, jobs):
    # This SDK double always labels the last two observations totals, then counts.
    # The reversed plan is legal, but that scripted final answer must fail.
    _, epr, verdict = run_fixture(tmp_path, monkeypatch, jobs, "reverse_metrics",
                                  protocol=C9, candidate_factory=response)
    assert epr["validator"]["decision"] == "ACCEPT"
    assert epr["tool_attempts"] == 5 and epr["final_answer_requests"] == 1
    assert epr["budget"]["final_dispatch_completed"] and epr["verifier"]["passed"] is False
    assert epr["status"] == "VERIFICATION_FAILURE" and epr["y"] == 0 and verdict["status"] == "BLOCKED"


@pytest.mark.parametrize("variant", ["full", "path_after_read"])
def test_native_success(tmp_path, monkeypatch, jobs, variant):
    directory, epr, verdict = run_fixture(tmp_path, monkeypatch, jobs, variant, protocol=C9, candidate_factory=response)
    assert epr["status"] == "VERIFIED" and epr["y"] == 1 and verdict["status"] == "PASS"
    assert epr["tool_attempts"] == 5 and len(epr["verifier"]["checks"]) == 9 and all(epr["verifier"]["checks"].values())
    assert [s["role"] for s in epr["budget"]["step_events"]] == ["planning"] + ["controlled"]*5 + ["final"]
    assert epr["budget"]["final_dispatch_completed"] and epr["model_requests"] == 2
    accounting = load(directory / "accounting.json")
    planning, final = accounting["providers"][2]["wire"]
    assert planning["context_wire"]["tools"] == final["context_wire"]["tools"]
    assert all(w["context_admission"]["prompt_tokens"] <= 6656 for w in (planning, final))
    schema = load(directory / "actual_dynamic_schema.json")["schema"]
    call, = planning["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"]
    assert check_schema(schema, json.loads(call["function"]["arguments"])["candidate"]).returncode == 0
    with pytest.raises(LiveAdmissionDenied, match="audit_protocol_mismatch"):
        audit_run(directory, expected_protocol=C8)


@pytest.mark.parametrize("variant,status,calls", [
    ("two_inputs", "CANDIDATE_PARSE_FAILURE", 1), ("restart", "CANDIDATE_PARSE_FAILURE", 1),
    ("skip_filter", "CANDIDATE_PARSE_FAILURE", 1), ("duplicate_count", "CANDIDATE_PARSE_FAILURE", 1),
    ("nested_metrics", "CANDIDATE_PARSE_FAILURE", 1), ("lineage", "CANDIDATE_PARSE_FAILURE", 1),
    ("truncated", "TRUNCATED_OUTPUT", 1), ("window", "BLOCKED_CONTEXT_BUDGET", 0)])
def test_native_failure(tmp_path, monkeypatch, jobs, variant, status, calls):
    directory, epr, verdict = run_fixture(tmp_path, monkeypatch, jobs, variant, protocol=C9, candidate_factory=response)
    assert verdict["status"] == "BLOCKED" and epr["status"] == status and epr["y"] is None
    assert epr["tool_attempts"] == epr["final_answer_requests"] == 0
    assert epr["candidate_requests"] == len(epr["budget"]["step_events"]) == calls
    assert "validator" not in epr
    if status == "CANDIDATE_PARSE_FAILURE":
        # Replay the unchanged failure with a false reason in memory only.
        from risk_agent_epr.live.c7_audit import _verify_public_binding
        wire, = load(directory / "accounting.json")["providers"][2]["wire"]
        inner = load(directory / "collection/EPR/result.json")
        registration = load(directory / "actual_dynamic_schema.json")
        with pytest.raises(LiveAdmissionDenied, match="C9_failure_reason"):
            _verify_public_binding(directory, dict(inner, reason="unrelated"), registration, wire, C9)
