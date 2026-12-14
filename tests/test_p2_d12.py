"""Offline D12 checks. Synthetic token counts cannot certify a real context."""
from collections import Counter
import csv
from dataclasses import replace
from io import StringIO
import json

import pytest

from risk_agent.benchmark.intervention_expansion_generator import ExpansionCase
from risk_agent.benchmark.intervention_expansion_validation import reference_fixture
from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import D11, D11B, D12, planner_for, sha
from risk_agent_epr.live.d12_tasks import ROW_COUNTS, stress_instance
from risk_agent_epr.live.pilot import D11B_MANIFEST_SHA, TEMPLATES, instance
from risk_agent_epr.live.pilot_analysis import aggregate, extract_row
from risk_agent_epr.live.pilot_host import require_active_member
from risk_agent_epr.models import digest
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401
from test_p2_d10c7 import check_schema, run_fixture
from test_p2_d11 import example, member
from test_p2_d11b import candidate


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT, protocol=D12, code_freeze_commit="f"*40,
                           run_id="p2_d12_20261214T000000Z_abcdef01")


def test_balanced_roster_with_frozen_controls(batch):
    prior = read(ROOT / D11B.manifest)
    assert sha(ROOT / D11B.manifest) == batch["previous_manifest_sha256"] == D11B_MANIFEST_SHA
    assert planner_for(D12) is planner_for(D11B)
    assert batch["entry"]["CLI"] == "scripts/run_p2_d12.py"
    assert not batch["research_dataset_eligible"] and not batch["approval_received"]
    for key in ("budget", "batch_limits", "source_eligibility", "evaluator_only_fault", "verifier", "model",
                "execution_order", "inference_policy", "renderer_limits", "identity_requirements",
                "prompt_hash", "candidate_schema_base_hash", "checkpoint"):
        assert batch[key] == prior[key]
    assert batch["input_row_counts"] == [12, 16, 16, 12, 16, 12, 12, 16]
    assert [s["task"]["instance_parameter_n"] for s in batch["roster"]] == [
        73782, 68732, 42127, 71391, 30186, 86922, 47449, 91152]
    for half in (0, 4):
        cells = {(s["task"]["template_id"], n)
                 for s, n in zip(batch["roster"][half:half+4], ROW_COUNTS[half:half+4], strict=True)}
        assert cells == {("iexp_"+kind, size) for kind in TEMPLATES for size in (12, 16)}
    rows = read(ROOT / D11.manifest)["roster"] + prior["roster"] + batch["roster"]
    for key in ("task_id", "task_spec_hash", "instance_parameter_n", "fixture_hash"):
        assert len({row["task"][key] for row in rows}) == 24
    assert all(r["task"]["task_id"] in batch["excluded_historical_task_ids"] for r in rows[:16])
    with pytest.raises(LiveAdmissionDenied):
        planner_for(replace(D12))
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, prior, protocol=D12)
    with pytest.raises(LiveAdmissionDenied):
        require_active_member(ROOT, member(batch, 1), b"{}", {}, None, protocol=D12)


@pytest.mark.parametrize("key", ["task", "input_row_counts", "batch_limits", "roster", "previous_manifest_sha256",
                                 "prompt_hashes", "source_eligibility", "analysis_plan_sha256"])
def test_manifest_mutations_denied_before_ledger(batch, key):
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, {**member(batch, 1), key: None}, protocol=D12)


@pytest.mark.parametrize("slot", range(1, 9))
def test_reference_tools_and_wrong_selection(tmp_path, slot, batch):
    task, contract, fault, n = instance(ROOT, slot, protocol=D12)
    assert task == instance(ROOT, slot, protocol=D12)[0]
    assert task.split.value == "train" and task.prompt == contract.public_task.prompt
    assert fault == batch["evaluator_only_fault"]["configuration"]
    assert task.prompt == member(batch, slot)["task"]["public_goal"]
    case = ExpansionCase(task, {}, fault, task.template_id.removeprefix("iexp_"))
    reference = reference_fixture(case, tmp_path)
    assert reference["passed"] and len(reference["checks"]) == 9
    rows = list(csv.DictReader(StringIO(task.files[0].content)))
    size = ROW_COUNTS[slot-1]
    assert len(rows) == size
    north = [r for r in rows if r["region"] == "north"]
    selected = [r for r in north if int(r["value"]) >= 2*n]
    assert len(north) == size // 2 and len(selected) == (4 if size == 12 else 5)
    assert sorted(Counter(tuple(r.items()) for r in selected).values()).count(2) == 1
    assert Counter(int(r["value"]) for r in selected)[2*n] == 2
    assert {2*n-1, 2*n, 2*n+1} <= {int(r["value"]) for r in north}
    assert all(dict(r, region="south") in rows for r in selected)
    assert reference["outputs"][2 if slot % 2 else 1] == selected

    def answer(values, key="value"):
        total = sum(int(r[key]) for r in values)
        if slot % 2:
            return {"totals": {"north": total}, "counts": {"north": len(values)}}
        return {"north": total / len(values)}

    assert reference["result"] == task.expected["result"] == answer(selected)
    dedup = list({tuple(r.items()): r for r in selected}.values())
    strict = [r for r in selected if int(r["value"]) > 2*n]
    errors = [answer(dedup), answer(strict), answer(north), answer(selected, "units"),
              answer(selected+[dict(selected[0], region="south")])]
    for wrong in errors:
        checked = ExpansionVerifier().verify(task, reference["environment"], wrong)
        assert not checked.passed and not checked.checks["typed_result"]
    with pytest.raises(ValueError):
        stress_instance(task, n, 6)


def test_size_strata_pairing_and_missing_labels(batch):
    rows = [example(s, y) for s, y in zip(batch["roster"], [
        (0, 1, 1), (0, None, 1), (1, 0, 1), (), (0, 0, 1), (1, 1, 0), (None, 1, 0), (1, 1, 1)], strict=True)]
    report = aggregate(batch, rows)
    assert report["overall"]["eligible"] == 7 and report["overall"]["complete_binary_triples"] == 5
    for size, expected in [("12", (2, 1, 0)), ("16", (3, 0, 1))]:
        group = report["by_input_rows"][size]
        pair = group["comparisons"]["EPR_vs_CONTINUE"]
        assert group["sources"] == 4
        assert (pair["n"], pair["rescue"], pair["harm"]) == expected
    overall = report["overall"]["comparisons"]["EPR_vs_CONTINUE"]
    assert overall["paired_control_failures"] == 2 and overall["rescue_rate"] == 0.5
    assert aggregate(batch, [])["by_input_rows"]["16"]["actions"]["EPR"]["success_rate"] is None
    assert aggregate(batch, [])["overall"]["comparisons"]["EPR_vs_CONTINUE"]["rescue_rate"] is None
    with pytest.raises(LiveAdmissionDenied):
        aggregate({**batch, "input_row_counts": [16]*8}, rows)


@pytest.mark.parametrize("slot,variant", [(i, "full") for i in range(1, 9)] +
                         [(2, v) for v in ("duplicate", "cost", "truncated", "window")])
def test_d12_native_transport(tmp_path, monkeypatch, jobs, batch, slot, variant):
    spec = member(batch, slot)
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *args, **kwargs: spec)
    # Test the exact admission boundary with a synthetic renderer. The window
    # variant sets planning to 6657. Only the live worker can count real tokens.
    fake = fixtures.FakeCPU
    monkeypatch.setattr(fixtures, "FakeCPU", lambda jobs: fake(jobs, count=lambda _wire: 6656))
    directory, epr, _ = run_fixture(tmp_path, monkeypatch, jobs, variant, protocol=D12, candidate_factory=candidate)
    audit = audit_run(directory, expected_protocol=D12)
    row = extract_row(directory, spec, audit, protocol=D12)
    assert row["eligible"] and row["task_id"] == spec["task"]["task_id"]
    assert not audit["real_gate_pass"] and row["labels"]["CONTINUE"] == row["labels"]["REPLAN"] == 1
    eligibility = read(directory / "source_eligibility.json")
    assert eligibility["triggered_matching_faults"] == 1 and eligibility["visible_503"]
    if variant != "full":
        assert row["labels"]["EPR"] is None and not row["entered_execution"]
        assert epr["tool_attempts"] == epr["final_answer_requests"] == 0
        assert epr["model_requests"] == int(variant != "window")
        assert epr["status"] == {"duplicate": "CANDIDATE_PARSE_FAILURE", "cost": "CANDIDATE_PARSE_FAILURE",
                                 "truncated": "TRUNCATED_OUTPUT", "window": "BLOCKED_CONTEXT_BUDGET"}[variant]
        return
    assert row["labels"]["EPR"] == 1 and row["entered_execution"]
    assert epr["tool_attempts"] == (5 if slot % 2 else 4)
    assert epr["final_answer_requests"] == 1 and epr["model_requests"] == 2
    assert len(epr["verifier"]["checks"]) == 9 and all(epr["verifier"]["checks"].values())
    plan, final = read(directory / "accounting.json")["providers"][2]["wire"]
    assert plan["context_wire"]["tools"] == final["context_wire"]["tools"]
    schema = plan["context_wire"]["tools"][-1]["function"]["parameters"]["properties"]["candidate"]
    call, = plan["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"]
    raw = json.loads(call["function"]["arguments"])["candidate"]
    assert check_schema(schema, raw).returncode == 0 and digest(raw) == epr["candidate_plan_hash"]
    assert raw["budget_estimate"]["agent_steps"] == raw["budget_estimate"]["tool_attempts"] == len(raw["steps"])
    assert not any(k in json.dumps(plan["context_wire"]) for k in
                   ("input_row_counts", "reference_steps", "fault_seed", "expansion_state", "F2_API_503"))
