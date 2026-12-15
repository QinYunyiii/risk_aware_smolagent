"""Frozen D18 regressions. No network, production authorization or candidate repair."""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
import json

import pytest

from risk_agent.agent import ModelRequestRejected
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.model_backed_runner import budget_rejection, publish_manifest, write_json
from risk_agent.intervention.offline_provider import tool_message
from risk_agent_epr.integration.d16_replay import reconstruct
from risk_agent_epr.integration.d18_planner import D18PlanGenerator, prepare_context, _constraints
from risk_agent_epr.integration.fixtures import ordinary_client
from risk_agent_epr.integration.planner import planning_messages
from risk_agent_epr.live import d17, d18, pilot_delegation as policy
from risk_agent_epr.live.c6_audit import accounting_receipt, audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.c6_results import strict_verdict
from risk_agent_epr.live.contracts import D17, D18, planner_for, sha
from risk_agent_epr.live.pilot import checked_size
from risk_agent_epr.live.pilot_analysis import extract_row
from risk_agent_epr.live.provider import SingleTaskProvider
from risk_agent_epr.live.runner import SingleTaskRunner
from risk_agent_epr.models import digest
import test_p2_d10c4_admission as original
from test_p2_d10c6_remote_r1 import ROOT, jobs, native_parent, no_network  # noqa: F401
from test_p2_d10c7 import check_schema, run_fixture, ScriptedSDK
from test_p2_d11 import member
from test_p2_d15 import transport
from test_p2_d16 import finish, scripted_plan
from test_p2_pilot_delegation import marker

pytestmark = pytest.mark.timeout(180)


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT, protocol=D18, code_freeze_commit="f"*40,
                           run_id="p2_d18_20261216T000000Z_abcdef01",
                           renderer_audit=read(ROOT/D17.manifest)["renderer_audit"])


def test_independent_batch_with_frozen_controls(batch):
    previous = read(ROOT/D17.manifest)
    assert d18.verify_d17_stop(ROOT)["audited"] == 19
    assert batch["previous_manifest_sha256"] == sha(ROOT/D17.manifest)
    assert {k for k in policy.CONTROLS if batch[k] != previous[k]} == {"prompt_hash"}
    assert checked_size(batch) == 24 and batch["batch_limits"] == previous["batch_limits"]
    assert planner_for(D18) is D18PlanGenerator and planner_for(D17) is not D18PlanGenerator
    for field in ("instance_parameter_n", "task_id", "fixture_hash"):
        assert {r["task"][field] for r in batch["roster"]}.isdisjoint(r["task"][field] for r in previous["roster"])
    for row, old in zip(batch["roster"], previous["roster"], strict=True):
        assert all(row[k] == old[k] for k in ("slot", "filter_index", "fault_type"))
        assert {k for k in row["prompt_hashes"] if row["prompt_hashes"][k] != old["prompt_hashes"][k]} == {"epr_candidate", "source_goal"}
    validate_remote_manifest(ROOT, batch, protocol=D18)


def test_scoped_delegation(tmp_path, batch):
    marker(tmp_path)
    path = tmp_path/policy.D18_POLICY
    parent = policy.active_policy(tmp_path)
    path.write_text(json.dumps(policy.d17_record(tmp_path, parent, "b"*64)))
    path.chmod(0o600)
    with pytest.raises(LiveAdmissionDenied, match="delegation_d18_scope"):
        policy.for_registration(tmp_path, D18)
    path.write_text(json.dumps(policy.d18_record(tmp_path, parent, "c"*64)))
    scope = policy.for_registration(tmp_path, D18)
    policy.bind(deepcopy(batch), D18, scope)
    path.rename(path.with_suffix(".disabled"))
    with pytest.raises(LiveAdmissionDenied):
        policy.for_registration(tmp_path, D18)


@pytest.mark.parametrize("field", ["prompt", "budget", "contract", "input", "schedule"])
def test_cannot_expand(batch, field):
    b = deepcopy(batch)
    if field == "prompt":
        b["roster"][0]["prompt_hashes"]["epr_candidate"] = "a"*64
    elif field == "budget":
        b["batch_limits"]["model_requests"] += 1
    elif field == "contract":
        b["epr_request_contract"] = d17.request_contract()
    elif field == "input":
        b["input_index_sha256"] = "0"*64
    else:
        b["roster"][0]["filter_index"] = 2
    with pytest.raises(LiveAdmissionDenied):
        policy.bind(b, D18, "d"*64)
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, b, protocol=D18)


def historical(case):
    batch = read(ROOT/D17.manifest)
    directory = ROOT/batch["private_output"]/"tasks"/batch["roster"][case-1]["run_id"]
    events = [json.loads(line) for line in (directory/"collection/EPR/epr_audit.jsonl").read_bytes().splitlines()]
    context, _ = reconstruct(directory, next(e["value"] for e in events if e["kind"] == "context"))
    first = read(directory/"accounting.json")["providers"][2]["wire"][0]
    args = first["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
    return context, json.loads(args)["candidate"]


def fixture_plan(messages, variant="full"):
    response = scripted_plan(messages)
    raw = response.tool_calls[0].function.arguments["candidate"]
    parent = raw["preserved_evidence_ids"][-1]
    for i, step in enumerate(raw["steps"], 1):
        step.update(step_id=f"S{i}", depends_on=[parent])
        if step["operation"] == "filter_records":
            parent = step["step_id"]
    if variant == "extra_field":
        raw["steps"][0]["source"] = "data/a.csv"
    if variant == "missing_metric":
        raw["steps"].pop()
    if variant == "underestimate":
        raw["budget_estimate"]["agent_steps"] -= 1
    if variant == "failed_input":
        raw["steps"][0]["depends_on"] = ["E0002"]
    return response


def synthetic(context):
    messages = planning_messages(prepare_context(context), D18PlanGenerator.prompt)
    return fixture_plan(messages).tool_calls[0].function.arguments["candidate"]


@pytest.mark.parametrize("slot", [1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 14, 15, 16, 17, 19])
def test_original_rejected_separate_synthetic_valid(slot):
    index = read(ROOT/"docs/phase2/audits/p2_d17_candidate_diagnostics_20261215.json")
    case, = [r for r in index["cases"] if r["slot"] == slot]
    context, old = historical(slot)
    planner = D18PlanGenerator(ROOT)
    schema = planner.bound_schema(context)
    assert check_schema(schema, old).returncode == 1
    with pytest.raises(ValueError):
        planner.check_candidate(old, schema)
    assert digest(old) == case["original_candidate_hash"]
    example = synthetic(context)
    assert check_schema(schema, example).returncode == 0
    planner.check_candidate(example, schema)


@pytest.mark.parametrize("field", ["count", "attempts", "boolean", "duplicate", "omit", "group", "column", "input",
                                   "chain", "reread", "predicate", "step_id", "obligation", "prefix", "answer", "source"])
def test_mutation_rejected_by_both_validators(field):
    context, _ = historical(1)
    planner = D18PlanGenerator(ROOT)
    schema = planner.bound_schema(context)
    raw = synthetic(context)
    steps = raw["steps"]
    if field == "count":
        raw["budget_estimate"]["agent_steps"] -= 1
    elif field == "attempts":
        raw["budget_estimate"]["tool_attempts"] += 1
    elif field == "boolean":
        raw["budget_estimate"]["agent_steps"] = True
    elif field == "duplicate":
        steps[-1]["metric_semantics"] = steps[-2]["metric_semantics"]
    elif field == "omit":
        steps.pop()
        raw["budget_estimate"].update(agent_steps=len(steps), tool_attempts=len(steps))
    elif field == "group":
        steps[-1]["group_by"] = "group"
    elif field == "column":
        steps[-1]["column"] = "units"
    elif field == "input":
        steps[0]["depends_on"] = ["E0002"]
    elif field == "chain":
        steps[-1]["depends_on"] = [steps[-2]["step_id"]]
    elif field == "reread":
        steps[0] = dict(step_id="S1", operation="read_csv", source="data/a.csv", expected_output_type="array")
    elif field == "predicate":
        steps[0]["predicates"][0]["value"] = "south"
    elif field == "step_id":
        steps[0]["step_id"] = "S2"
    elif field == "obligation":
        raw["addressed_obligation_ids"].pop()
    elif field == "prefix":
        raw["preserved_evidence_ids"] = []
    elif field == "answer":
        raw["final_output"] = {}
    else:
        steps[0]["source"] = "data/a.csv"
    before = deepcopy(raw)
    assert check_schema(schema, raw).returncode == 1
    with pytest.raises(ValueError):
        planner.check_candidate(raw, schema)
    assert before == raw


def test_metric_order_is_free_and_prefix_must_be_verified():
    context, _ = historical(1)
    with pytest.raises(ValueError, match="no_verified_public_input"):
        _constraints(context, [])
    with pytest.raises(ValueError, match="unbound_source_projection"):
        prepare_context(replace(context, planning_json="{}"))
    raw = synthetic(context)
    a, b = raw["steps"][-2:]
    a["metric_semantics"], b["metric_semantics"] = b["metric_semantics"], a["metric_semantics"]
    planner = D18PlanGenerator(ROOT)
    schema = planner.bound_schema(context)
    planner.check_candidate(raw, schema)
    assert check_schema(schema, raw).returncode == 0


def simulate(tmp_path, monkeypatch, jobs, spec, variant):
    transport(monkeypatch, spec, block_final=variant == "final")
    monkeypatch.setattr(original, "final_from_observations", finish)
    return run_fixture(tmp_path, monkeypatch, jobs, variant, protocol=D18, candidate_factory=fixture_plan)


@pytest.mark.parametrize("slot", range(1, 25))
def test_full_transport(tmp_path, monkeypatch, jobs, batch, slot):
    spec = member(batch, slot)
    folder, epr, _ = simulate(tmp_path, monkeypatch, jobs, spec, "full")
    audit = audit_run(folder, expected_protocol=D18)
    row = extract_row(folder, spec, audit, protocol=D18)
    assert row["labels"] == {"CONTINUE": 1, "EPR": 1, "REPLAN": 1}
    assert row["filter_index"] == spec["filter_index"] and row["triggered_matching_faults"] == 1
    count = (5 if slot % 2 else 4) - spec["filter_index"]
    assert epr["tool_attempts"] == count and epr["budget"]["steps_verified"]
    assert [s["role"] for s in epr["budget"]["step_events"]] == ["planning"] + ["controlled"]*count + ["final"]
    providers = read(folder/"accounting.json")["providers"]
    first, final = providers[2]["wire"]
    schema = read(folder/"actual_dynamic_schema.json")["schema"]
    args = first["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
    raw = json.loads(args)["candidate"]
    assert check_schema(schema, raw).returncode == 0
    assert raw["steps"][0]["depends_on"] == raw["preserved_evidence_ids"][-1:]
    assert raw["budget_estimate"]["agent_steps"] == raw["budget_estimate"]["tool_attempts"] == count
    changed = deepcopy(first)
    changed["context_wire"]["messages"][1]["content"][0]["text"] += " "
    with pytest.raises(LiveAdmissionDenied, match="public_request"):
        d17.verify_requests(folder, read(folder/"parent_receipt.json")["grant"], providers,
                            schema, [changed, final], protocol=D18)


@pytest.mark.parametrize("variant", ["window", "final", "truncated", "extra_field", "missing_metric",
                                     "underestimate", "failed_input"])
def test_nonbinary(tmp_path, monkeypatch, jobs, batch, variant):
    _, epr, _ = simulate(tmp_path, monkeypatch, jobs, member(batch, 1), variant)
    expected = {"window": "BLOCKED_CONTEXT_BUDGET", "final": "BLOCKED_CONTEXT_BUDGET",
                "truncated": "TRUNCATED_OUTPUT"}.get(variant, "CANDIDATE_PARSE_FAILURE")
    assert epr["status"] == expected and epr["y"] is None
    assert epr["tool_attempts"] == (4 if variant == "final" else 0)
    assert epr["candidate_requests"] == int(variant != "window")
    assert epr["final_answer_requests"] == epr["correction_requests"] == 0


@pytest.mark.parametrize("phase,slot", [("CONTINUE", 1), ("REPLAN", 2)])
def test_prospective_refusal(tmp_path, monkeypatch, jobs, batch, phase, slot):
    spec = member(batch, slot)
    transport(monkeypatch, spec)
    monkeypatch.setattr(original, "final_from_observations", finish)
    monkeypatch.setattr(original, "fake_candidate", lambda msgs, _: fixture_plan(msgs))
    parent, _, cpu = native_parent(tmp_path, monkeypatch, jobs, protocol=D18)

    def propose(goal, **kwargs):
        client = ordinary_client(goal, **kwargs)
        if parent.active["name"] == phase:
            client.script[:] = [tool_message("read_csv", {"path": "data/a.csv"}, f"extra{i}") for i in range(7)]
        return client

    monkeypatch.setattr(original, "ordinary_client", propose)
    runner = SingleTaskRunner(parent, fixture_provider=ScriptedSDK(parent, cpu))
    try:
        result = runner.run()
    finally:
        parent.renderer_lease.close()
    accounting = accounting_receipt(parent, runner)
    assert accounting["valid"] and accounting["cleanup_valid"] and not parent.failed
    verdict = strict_verdict(result, eligibility=runner.eligibility, accounting_valid=True,
                             isolation_valid=True, cleanup_valid=True)
    for name, value in (("final_result", result), ("accounting", accounting), ("gate_verdict", verdict),
                        ("renderer_release", parent.renderer_lease.receipt())):
        write_json(parent.output/(name+".json"), value)
    publish_manifest(parent.output)
    audit = audit_run(parent.output, expected_protocol=D18)
    row = extract_row(parent.output, spec, audit, protocol=D18)
    assert row["labels"][phase] == 0 and row["statuses"][phase] == "BUDGET_EXHAUSTION"
    assert sum(row["labels"].values()) == 2
    cost = row["cost"][phase]
    assert cost["agent_steps"] == cost["model_requests"] == cost["tool_attempts"] + 1 == 8 - slot
    altered = deepcopy(accounting)
    provider = next(p for p in altered["providers"] if p["phase"] == phase)
    provider["wire"][-1]["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"] = []
    with pytest.raises(LiveAdmissionDenied, match="prospective_only"):
        d18.verify_budget(parent.output, result["branches"], altered)
    changed = deepcopy(result["branches"])
    next(b for b in changed if b["action"] == phase)["budget_exhaustion_reason"] = "model_call_budget"
    with pytest.raises(LiveAdmissionDenied, match="refusal_binding"):
        d18.verify_budget(parent.output, changed, accounting)


@pytest.mark.parametrize("error", [TimeoutError("worker"), RuntimeError(d18.TOOL_LIMIT),
                                   LiveAdmissionDenied("D10C4_phase_tool_limit")])
def test_service_errors_are_not_budget_outcomes(error):
    assert budget_rejection(error) is None


@pytest.mark.parametrize("case", ["multiple", "final", "pending", "failed", "overrun", "step", "legacy"])
def test_dispatch_is_atomic_and_fails_closed(tmp_path, case):
    provider = object.__new__(SingleTaskProvider)
    provider.phase = "CONTINUE"
    used = 7 if case == "overrun" else 6 if case == "final" else 5
    active = dict(name="CONTINUE", caps=dict(tool_attempts=6, agent_steps=8),
                  session=SimpleNamespace(failed=case == "failed", model_requests=1),
                  pending={"missing": 1} if case == "pending" else {})
    aborts, sent = [], []
    provider.batch = SimpleNamespace(protocol=D17 if case == "legacy" else D18, active=active,
        check=lambda: None, abort=lambda: aborts.append(True), output=tmp_path,
        source=dict(tool_attempts=2, agent_steps=2))
    runtime = SimpleNamespace(budget=SimpleNamespace(tool_calls_used=2+used), tool_history=[None]*(2+used))
    model = SimpleNamespace(live_runtime=runtime, underlying=object())
    provider.models = [model.underlying]
    provider._agent = None
    agent = SimpleNamespace(step_number=11 if case == "step" else 8, model=model,
                            process_tool_calls=lambda msg, memory: iter([sent.append(msg)]))
    provider.bind_agent(agent, model)
    names = ["final_answer"] if case == "final" else ["filter_records", "aggregate_records"]
    calls = [dict(function=dict(name=name)) for name in names]
    provider.wire_records = [dict(raw_response_snapshot=dict(choices=[dict(message=dict(tool_calls=calls))]))]
    msg = SimpleNamespace(tool_calls=[SimpleNamespace(function=SimpleNamespace(name=n)) for n in names])
    if case == "final":
        list(agent.process_tool_calls(msg, None))
        assert sent == [msg] and not aborts
    elif case == "multiple":
        with pytest.raises(ModelRequestRejected, match=d18.TOOL_LIMIT):
            list(agent.process_tool_calls(msg, None))
        assert not sent and not aborts and read(tmp_path/"CONTINUE_tool_limit.json")["proposed"] == names
    else:
        with pytest.raises(LiveAdmissionDenied):
            list(agent.process_tool_calls(msg, None))
        assert not sent and aborts and not (tmp_path/"CONTINUE_tool_limit.json").exists()
