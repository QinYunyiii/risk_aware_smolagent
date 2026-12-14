"""Offline D13 coverage. The synthetic renderer cannot certify live inputs."""
from collections import Counter
from copy import deepcopy
import csv
from dataclasses import replace
from io import StringIO
import os

import pytest

from risk_agent.benchmark.intervention_expansion_generator import ExpansionCase
from risk_agent.benchmark.intervention_expansion_validation import reference_fixture
from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_epr.live import pilot_host
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import D11, D11B, D12R1, D13, checkpoint_slot, planner_for, timed_pilot
from risk_agent_epr.live.pilot import checked_size, instance
from risk_agent_epr.live.pilot_analysis import aggregate, extract_row, verify_d12r1
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401
from test_p2_d10c7 import run_fixture
from test_p2_d11 import example, member
from test_p2_d11b import candidate


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT, protocol=D13, code_freeze_commit="f"*40,
                           run_id="p2_d13_20261214T000000Z_abcdef01")


def test_d13_replication_and_history(batch):
    prior = read(ROOT/D12R1.manifest)
    assert batch["previous_manifest_sha256"] == verify_d12r1(ROOT)["manifest_sha256"]
    assert checked_size(prior) == 8 and checked_size(batch) == 16 and batch["block_size"] == 8
    assert planner_for(D13) is planner_for(D12R1) and timed_pilot(D13)
    with pytest.raises(LiveAdmissionDenied):
        planner_for(replace(D13))
    assert batch["entry"]["CLI"] == "scripts/run_p2_d13.py"
    assert not batch["research_dataset_eligible"] and not batch["approval_received"]
    for key in ("budget", "model", "prompt_hash", "candidate_schema_base_hash", "verifier",
                "evaluator_only_fault", "source_eligibility", "checkpoint", "execution_order",
                "connection_limits", "renderer_limits", "identity_requirements", "preconnect_clock",
                "proposed_grant_validity_seconds", "inference_policy"):
        assert batch[key] == prior[key]
    assert batch["batch_limits"] == dict(tasks=16, sequential=True, attempts_per_slot=1, replacements=0,
        temporary_forward_ssh=1, identity_ssh=32, cpu_ssh=16, GET=16, weight_read_bytes=262104806112,
        model_requests=304, joint_tokens=1894912, tool_attempts=320, agent_steps=416, wall_seconds=14400)
    assert [s["task"]["instance_parameter_n"] for s in batch["roster"]] == [
        85260, 86230, 56110, 48477, 21802, 85069, 98826, 62764, 53872, 13974, 11916, 94193, 48799, 56413, 19475, 10221]
    assert batch["input_row_counts"] == prior["input_row_counts"]*2
    old = [s for protocol in (D11, D11B, D12R1) for s in read(ROOT/protocol.manifest)["roster"]]
    for key in ("task_id", "task_spec_hash", "fixture_hash", "instance_parameter_n"):
        assert len({s["task"][key] for s in old+batch["roster"]}) == 40
    assert all(s["task"]["task_id"] in batch["excluded_historical_task_ids"] for s in old)
    assert len({checkpoint_slot(member(batch, i), protocol=D13) for i in range(1, 17)}) == 16
    for start in (0, 8):
        cells = Counter((s["task"]["template_id"], size) for s, size in zip(
            batch["roster"][start:start+8], batch["input_row_counts"][start:start+8], strict=True))
        assert len(cells) == 4 and set(cells.values()) == {2}


@pytest.mark.parametrize("slot", [0, True, 17, 9.0])
def test_no_extra_instance(slot):
    with pytest.raises(LiveAdmissionDenied):
        instance(ROOT, slot, protocol=D13)


@pytest.mark.parametrize("key", ["preconnect_clock", "previous_manifest_sha256", "block_size", "input_row_counts",
                                 "batch_limits", "roster", "analysis_plan_sha256", "task"])
def test_last_member_bound_to_batch(batch, key):
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, {**member(batch, 16), key: None}, protocol=D13)


@pytest.mark.parametrize("mutation", ["truncate", "swap", "repeat_id", "limits", "size", "stage", "rows"])
def test_invalid_batch_stops_before_dispatch(tmp_path, batch, mutation):
    bad = deepcopy(batch)
    roster = bad["roster"]
    if mutation == "truncate":
        del roster[8:]
    elif mutation == "swap":
        roster[7], roster[8] = roster[8], roster[7]
    elif mutation == "repeat_id":
        roster[15]["run_id"] = roster[0]["run_id"]
    elif mutation == "limits":
        bad["batch_limits"]["joint_tokens"] += 1
    elif mutation == "size":
        bad["block_size"] = 16
    elif mutation == "stage":
        bad["stage"] = D12R1.stage
    else:
        bad["input_row_counts"][15] = 12
    with pytest.raises(LiveAdmissionDenied):
        pilot_host.sequence(bad, tmp_path, lambda _: pytest.fail("dispatch"), example)
    assert not list(tmp_path.iterdir())


def test_terminal_budget_before_any_scope(tmp_path, monkeypatch, batch):
    monkeypatch.setattr(pilot_host, "prepare", lambda *a, **kw: (batch, [], "fixture", "fixture"))

    def cancel(prompt, _):
        for text in ("16 个新实例", "32 次", "16 条", "GET 最多 16 次", "304 次生成", "1894912 Token",
                     "14400 秒", "262104806112 字节", "等待 8 秒"):
            assert text in prompt
        raise KeyboardInterrupt

    monkeypatch.setattr(pilot_host, "terminal_confirmation", cancel)
    mask = os.umask(0o077)
    try:
        with pytest.raises(KeyboardInterrupt):
            pilot_host.run(tmp_path, protocol=D13)
    finally:
        os.umask(mask)
    assert not list(tmp_path.iterdir())


def test_second_block_audit_failure_cannot_restart(tmp_path, batch):
    seen = []

    def dispatch(spec):
        seen.append(spec["slot"])

    def audit(spec):
        if spec["slot"] == 9:
            raise RuntimeError("stop")
        return example(spec)

    with pytest.raises(RuntimeError):
        pilot_host.sequence(batch, tmp_path, dispatch, audit)
    with pytest.raises(FileExistsError):
        pilot_host.sequence(batch, tmp_path, dispatch, audit)
    assert seen == list(range(1, 10))
    assert len(list(tmp_path.glob("audit_*.json"))) == 8


def test_block_prefixes_and_comparable_failures(batch):
    rows = [example(spec, labels) for spec, labels in zip(batch["roster"],
        [(0, 1, 1), (1, None, 0), (0, None, 1), ()]+[(1, 1, 1)]*4+
        [(1, 0, 1), (None, 1, 1), (0, 0, 1)]+[(1, 1, 1)]*5, strict=True)]
    prefix = aggregate(batch, rows[:8])
    assert prefix["pending"] == 8 and prefix["by_block"]["2"]["sources"] == 0
    assert prefix["by_block"]["2"]["comparisons"]["EPR_vs_CONTINUE"]["rescue_rate"] is None
    r = aggregate(batch, rows)
    assert r["pending"] == 0 and r["overall"]["complete_binary_triples"] == 12
    assert r["by_block"]["1"] == prefix["by_block"]["1"]
    assert [r["by_block"][k]["eligible"] for k in ("1", "2")] == [7, 8]
    pair = r["overall"]["comparisons"]["EPR_vs_CONTINUE"]
    assert (pair["n"], pair["rescue"], pair["harm"], pair["paired_control_failures"]) == (12, 1, 1, 2)
    assert pair["rescue_rate"] == 0.5
    assert r["overall"]["comparisons"]["REPLAN_vs_CONTINUE"]["paired_control_failures"] == 3
    assert sum(g["sources"] for g in r["by_input_rows"].values()) == 16
    assert r["totals"]["model_requests"] == 16+15*3


@pytest.mark.parametrize("slot", range(1, 17))
def test_d13_reference(tmp_path, batch, slot):
    spec = member(batch, slot)
    task, contract, fault, n = instance(ROOT, slot, protocol=D13)
    assert task.split.value == "train" and task.prompt == contract.public_task.prompt
    assert spec["task"]["task_id"] == task.task_id and spec["evaluator_only_fault"]["configuration"] == fault
    rows = list(csv.DictReader(StringIO(task.files[0].content)))
    north = [v for v in rows if v["region"] == "north"]
    valid = [v for v in north if int(v["value"]) >= 2*n]
    assert len(rows) == batch["input_row_counts"][slot-1]
    assert len(valid) == (4 if len(rows) == 12 else 5) and len(north) == len(rows)//2
    assert sum(int(v["value"]) == 2*n for v in valid) == 2

    def answer(items):
        total = sum(int(v["value"]) for v in items)
        return ({"totals": {"north": total}, "counts": {"north": len(items)}} if slot % 2
                else {"north": total/len(items)})

    case = ExpansionCase(task, {}, fault, task.template_id.removeprefix("iexp_"))
    ref = reference_fixture(case, tmp_path)
    assert ref["passed"] and len(ref["checks"]) == 9 and ref["result"] == answer(valid)
    for wrong in (north, [v for v in valid if int(v["value"]) > 2*n],
                  list({tuple(v.items()): v for v in valid}.values())):
        assert not ExpansionVerifier().verify(task, ref["environment"], answer(wrong)).passed


@pytest.mark.parametrize("slot", range(1, 17))
def test_d13_sdk(tmp_path, monkeypatch, jobs, batch, slot):
    spec = member(batch, slot)
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *a, **kw: spec)
    fake = fixtures.FakeCPU
    monkeypatch.setattr(fixtures, "FakeCPU", lambda jobs: fake(jobs, count=lambda _wire: 6656))
    folder, epr, _ = run_fixture(tmp_path, monkeypatch, jobs, "full", protocol=D13, candidate_factory=candidate)
    audit = audit_run(folder, expected_protocol=D13)
    row = extract_row(folder, spec, audit, protocol=D13)
    assert not audit["real_gate_pass"] and row["eligible"] and row["entered_execution"]
    assert row["labels"] == {"CONTINUE": 1, "EPR": 1, "REPLAN": 1}
    assert epr["tool_attempts"] == (5 if slot % 2 else 4)
    assert epr["budget"]["steps_verified"] and epr["final_answer_requests"] == 1
    assert read(folder/"accounting.json")["real_qwen_calls"] == 0
    with pytest.raises(LiveAdmissionDenied):
        audit_run(folder, expected_protocol=D12R1)
