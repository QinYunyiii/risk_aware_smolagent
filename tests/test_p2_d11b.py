"""D11-B read-only replays, schema boundaries and the synthetic SDK pilot."""
import copy
from dataclasses import replace
import json
from types import SimpleNamespace

import pytest

from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_epr.integration.c10_planner import C10PlanGenerator
from risk_agent_epr.integration.d11b_planner import D11BPlanGenerator
from risk_agent_epr.integration.planner import CandidateTool
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import D11, D11B, checkpoint_slot, planner_for, sha
from risk_agent_epr.live.pilot import AUDITS, D11_MANIFEST_SHA, D11_RESULTS_SHA
from risk_agent_epr.live.pilot_analysis import extract_row
from risk_agent_epr.live.pilot_host import require_active_member
from risk_agent_epr.models import digest
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401
from test_p2_d10c7 import check_schema, run_fixture
from test_p2_d10c10 import response
from test_p2_d11 import member


def historical(slot):
    summary = ROOT / AUDITS / "p2_d11_live_20261214_results.json"
    assert sha(summary) == D11_RESULTS_SHA and sha(ROOT / D11.manifest) == D11_MANIFEST_SHA
    row = read(summary)["rows"][slot-1]
    directory = ROOT / member(read(ROOT / D11.manifest), slot)["private_output"]
    assert sha(directory / "artifact_manifest.json") == row["root_sha256"]
    lines = (directory / "collection/EPR/epr_audit.jsonl").read_bytes().splitlines()
    context, = [event["value"] for event in map(json.loads, lines) if event["kind"] == "context"]
    body = context["public"]
    wire = read(directory / "accounting.json")["providers"][2]["wire"][0]
    call, = wire["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"]
    raw = json.loads(call["function"]["arguments"])["candidate"]
    actual = wire["context_wire"]["tools"][-1]["function"]["parameters"]["properties"]["candidate"]
    return SimpleNamespace(view=SimpleNamespace(**body["public_view"]), body=body), raw, actual, directory, row


def check(planner, schema, raw, error=None):
    before = digest(raw)
    wire = CandidateTool(schema).inputs["candidate"]
    result = check_schema(wire, raw)
    assert result.returncode == int(error is not None), result.stderr
    if error is None:
        planner.check_candidate(raw, schema)
    else:
        with pytest.raises(ValueError, match=error):
            planner.check_candidate(raw, schema)
    assert digest(raw) == before


@pytest.mark.parametrize("slot", range(1, 9))
def test_original_eight_are_immutable(slot):
    context, raw, actual, directory, row = historical(slot)
    before = digest(raw)
    audit = audit_run(directory, expected_protocol=D11)
    assert audit["verdict"]["raw_labels"] == row["labels"]
    old, new = C10PlanGenerator(ROOT), D11BPlanGenerator(ROOT)
    frozen = old.bound_schema(context)
    assert actual == CandidateTool(frozen).inputs["candidate"]
    assert check_schema(actual, raw).returncode == 0
    if slot % 2:
        old.check_candidate(raw, frozen)
        assert row["labels"]["EPR"] == 1 and new.bound_schema(context) == frozen
        check(new, new.bound_schema(context), raw)
    else:
        assert row["labels"]["EPR"] is None
        with pytest.raises(ValueError, match="candidate_step_cost_mismatch"):
            old.check_candidate(raw, frozen)
        check(new, new.bound_schema(context), raw, "candidate_step_cost_mismatch")
    assert digest(raw) == before and sha(directory / "artifact_manifest.json") == row["root_sha256"]


def synthetic(slot):
    context, original, *_ = historical(slot)
    sample = copy.deepcopy(original)
    n = len(sample["steps"])
    sample["budget_estimate"].update(agent_steps=n, tool_attempts=n)
    return context, sample


@pytest.mark.parametrize("slot", [2, 4, 6, 8])
def test_counter_only_synthetic_variants_isolate_duplicate(slot):
    context, raw = synthetic(slot)
    planner = D11BPlanGenerator(ROOT)
    schema = planner.bound_schema(context)
    check(planner, schema, raw, "candidate_duplicate_aggregate" if slot == 6 else None)


@pytest.mark.parametrize("n", [4, 5])
@pytest.mark.parametrize("field,value", [(k, v) for k in ("tool_attempts", "agent_steps")
                                         for v in (1, 4, 5, 6, True, "4", None)])
def test_counter_length_cross_product(n, field, value):
    context, raw = synthetic(2)
    if n == 5:
        raw["steps"].append(dict(raw["steps"][0], step_id="additional_read"))
    raw["budget_estimate"].update(tool_attempts=n, agent_steps=n)
    raw["budget_estimate"][field] = value
    planner = D11BPlanGenerator(ROOT)
    check(planner, planner.bound_schema(context), raw, None if value == n else "budget_estimate|step_cost")


@pytest.mark.parametrize("n", range(1, 6))
def test_incomplete_proof_permits_variable_lengths_but_binds_counters(n):
    context, raw = synthetic(2)
    context.body["evidence"]["current"][0]["status"] = "UNKNOWN"
    planner = D11BPlanGenerator(ROOT)
    schema = planner.bound_schema(context)
    assert "maxContains" not in schema["properties"]["steps"]
    raw["steps"] = [dict(raw["steps"][0], step_id=f"S{i}") for i in range(n)]
    raw["budget_estimate"].update(agent_steps=n, tool_attempts=n)
    check(planner, schema, raw)
    raw["budget_estimate"]["agent_steps"] = n % 5 + 1
    check(planner, schema, raw, "candidate_step_cost_mismatch")


@pytest.mark.parametrize("operation", ["aggregate_data", "aggregate_records"])
def test_duplicate_key_excludes_step_id_but_distinguishes_sources(operation):
    context, raw = synthetic(6)
    context.body["obligations"][0]["status"] = "UNKNOWN"
    planner = D11BPlanGenerator(ROOT)
    schema = planner.bound_schema(context)
    aggregates = raw["steps"][-2:]
    if operation == "aggregate_data":
        for step in aggregates:
            step.pop("depends_on")
            step.update(operation=operation, source=raw["steps"][0]["source"])
    with pytest.raises(ValueError, match="candidate_duplicate_aggregate"):
        planner.check_candidate(raw, schema)
    if operation == "aggregate_data":
        aggregates[1]["source"] = "other.csv"
    else:
        aggregates[1]["depends_on"] = [raw["steps"][1]["step_id"]]
    # This tests syntax only. The original semantic validator still checks scope.
    check(planner, schema, raw)


@pytest.mark.parametrize("variant", ["none", "different_reference"])
def test_same_population_requires_one_aggregate(variant):
    context, raw = synthetic(6)
    if variant == "none":
        raw["steps"][3:] = [dict(raw["steps"][0], step_id=f"extra{i}") for i in range(2)]
    else:
        raw["steps"][-1]["depends_on"] = [raw["steps"][1]["step_id"]]
    planner = D11BPlanGenerator(ROOT)
    check(planner, planner.bound_schema(context), raw, "candidate_metric_coverage")


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT, protocol=D11B, code_freeze_commit="f"*40,
                           run_id="p2_d11b_20261214T000000Z_abcdef01")


def test_fresh_batch_and_unchanged_controls(batch):
    old = read(ROOT / D11.manifest)
    assert planner_for(D11B) is D11BPlanGenerator and planner_for(D11) is C10PlanGenerator
    assert batch["previous_manifest_sha256"] == D11_MANIFEST_SHA
    assert batch["entry"]["CLI"] == "scripts/run_p2_d11b.py"
    for field in ("batch_limits", "model", "verifier", "source_eligibility", "execution_order", "budget",
                  "inference_policy", "renderer_limits", "evaluator_only_fault", "identity_requirements"):
        assert batch[field] == old[field]
    assert [s["task"]["instance_parameter_n"] for s in batch["roster"]] == [
         18916, 86668, 38016, 43349, 32216, 64201, 31726, 89960]
    for name in ("task_id", "instance_parameter_n", "fixture_hash", "task_spec_hash"):
        assert len({s["task"][name] for s in old["roster"] + batch["roster"]}) == 16
    for row, prior in zip(batch["roster"], old["roster"], strict=True):
        assert row["task"]["split"] == "train" and row["task"]["template_id"] == prior["task"]["template_id"]
        assert row["task"]["task_id"] not in batch["excluded_historical_task_ids"]
        assert row["prompt_hashes"]["epr_candidate"] != prior["prompt_hashes"]["epr_candidate"]
    spec = member(batch, 1)
    assert checkpoint_slot(spec, protocol=D11B) != checkpoint_slot(spec, protocol=D11)
    with pytest.raises(LiveAdmissionDenied):
        planner_for(replace(D11B))
    with pytest.raises(LiveAdmissionDenied):
        require_active_member(ROOT, spec, b"{}", {}, None, protocol=D11B)
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, old, protocol=D11B)


@pytest.mark.parametrize("key", ["task", "roster", "previous_manifest_sha256", "batch_limits", "prompt_hashes"])
def test_changed_manifest_denied(batch, key):
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, {**member(batch, 2), key: None}, protocol=D11B)


def candidate(messages, variant):
    msg = response(messages, variant)
    raw = msg.tool_calls[0].function.arguments["candidate"]
    if variant == "cost":
        raw["budget_estimate"].update(tool_attempts=1, agent_steps=1)
    if variant == "duplicate":
        raw["steps"].append(dict(raw["steps"][-1], step_id="extra"))
        raw["budget_estimate"].update(tool_attempts=5, agent_steps=5)
    return msg


@pytest.mark.parametrize("slot,variant", [(s, "empty") for s in range(1, 9)] +
                         [(2, v) for v in ("duplicate", "cost", "truncated", "path_after_read")])
def test_native_d11b(tmp_path, monkeypatch, jobs, batch, slot, variant):
    spec = member(batch, slot)
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *args, **kwargs: spec)
    directory, epr, _ = run_fixture(tmp_path, monkeypatch, jobs, variant, protocol=D11B, candidate_factory=candidate)
    audit = audit_run(directory, expected_protocol=D11B)
    row = extract_row(directory, spec, audit, protocol=D11B)
    assert not audit["real_gate_pass"] and row["eligible"]
    assert row["labels"]["CONTINUE"] == row["labels"]["REPLAN"] == 1
    if variant in ("cost", "duplicate", "truncated"):
        assert row["labels"]["EPR"] is None and row["original_gate"] == "BLOCKED"
        assert epr["tool_attempts"] == epr["final_answer_requests"] == 0
        assert epr["model_requests"] == 1 and not row["entered_execution"]
        if variant != "truncated":
            assert epr["status"] == "CANDIDATE_PARSE_FAILURE"
        return
    assert row["labels"]["EPR"] == 1 and row["entered_execution"]
    assert epr["tool_attempts"] == (5 if slot % 2 else 4)
    assert epr["final_answer_requests"] == 1 and epr["model_requests"] == 2
    events = epr["budget"]["step_events"]
    assert [s["role"] for s in events] == ["planning"] + ["controlled"]*epr["tool_attempts"] + ["final"]
    plan, final = read(directory / "accounting.json")["providers"][2]["wire"]
    assert plan["context_wire"]["tools"] == final["context_wire"]["tools"]
    schema = plan["context_wire"]["tools"][-1]["function"]["parameters"]["properties"]["candidate"]
    call, = plan["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"]
    raw = json.loads(call["function"]["arguments"])["candidate"]
    assert check_schema(schema, raw).returncode == 0 and digest(raw) == epr["candidate_plan_hash"]
