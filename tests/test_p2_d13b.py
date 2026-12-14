"""Offline D13B coverage. The synthetic renderer cannot certify live inputs."""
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
from risk_agent_epr.live.contracts import D11, D11B, D12R1, D13, D13B, checkpoint_slot, planner_for, timed_pilot
from risk_agent_epr.live.pilot import checked_size, instance
from risk_agent_epr.live.pilot_analysis import aggregate, extract_row, verify_d13
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401
from test_p2_d10c7 import run_fixture
from test_p2_d11 import example, member
from test_p2_d11b import candidate


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT, protocol=D13B, code_freeze_commit="f"*40,
                           run_id="p2_d13b_20261214T000000Z_abcdef01")


def test_d13b_replication_and_history(batch):
    prior = read(ROOT/D13.manifest)
    assert batch["previous_manifest_sha256"] == verify_d13(ROOT)["manifest_sha256"]
    assert checked_size(prior) == 16 and checked_size(batch) == 24 and batch["block_size"] == 8
    assert planner_for(D13B) is planner_for(D13) and timed_pilot(D13B)
    with pytest.raises(LiveAdmissionDenied):
        planner_for(replace(D13B))
    assert batch["entry"]["CLI"] == "scripts/run_p2_d13b.py"
    assert not batch["research_dataset_eligible"] and not batch["approval_received"]
    for key in ("budget", "model", "prompt_hash", "candidate_schema_base_hash", "verifier",
                "evaluator_only_fault", "source_eligibility", "checkpoint", "execution_order",
                "connection_limits", "renderer_limits", "identity_requirements", "preconnect_clock",
                "proposed_grant_validity_seconds", "inference_policy"):
        assert batch[key] == prior[key]
    assert batch["batch_limits"] == dict(tasks=24, sequential=True, attempts_per_slot=1, replacements=0,
        temporary_forward_ssh=1, identity_ssh=48, cpu_ssh=24, GET=24, weight_read_bytes=393157209168,
        model_requests=456, joint_tokens=2842368, tool_attempts=480, agent_steps=624, wall_seconds=21600)
    assert [s["task"]["instance_parameter_n"] for s in batch["roster"]] == [
        72588, 22337, 13638, 46532, 68869, 56260, 94714, 84081, 63247, 16498, 23304, 62767,
        14638, 18259, 11286, 29796, 12008, 52470, 18380, 58402, 90667, 91124, 67275, 11551]
    assert batch["input_row_counts"] == prior["input_row_counts"] + prior["input_row_counts"][:8]
    assert batch["replication_size"] == 16 and batch["focused_template"] == "iexp_data_dualpredicate_groupmean"
    assert {s["task"]["template_id"] for s in batch["roster"][16:]} == {batch["focused_template"]}
    old = [s for protocol in (D11, D11B, D12R1, D13) for s in read(ROOT/protocol.manifest)["roster"]]
    for key in ("task_id", "task_spec_hash", "fixture_hash", "instance_parameter_n"):
        assert len({s["task"][key] for s in old+batch["roster"]}) == 64
    assert all(s["task"]["task_id"] in batch["excluded_historical_task_ids"] for s in old)
    assert len({checkpoint_slot(member(batch, i), protocol=D13B) for i in range(1, 25)}) == 24
    for start in (0, 8):
        cells = Counter((s["task"]["template_id"], size) for s, size in zip(
            batch["roster"][start:start+8], batch["input_row_counts"][start:start+8], strict=True))
        assert len(cells) == 4 and set(cells.values()) == {2}


@pytest.mark.parametrize("slot", [0, True, 25, 9.0])
def test_no_extra_instance(slot):
    with pytest.raises(LiveAdmissionDenied):
        instance(ROOT, slot, protocol=D13B)


@pytest.mark.parametrize("key", ["preconnect_clock", "previous_manifest_sha256", "block_size", "input_row_counts",
                                 "batch_limits", "roster", "analysis_plan_sha256", "task", "replication_size", "focused_template"])
def test_last_member_bound_to_batch(batch, key):
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, {**member(batch, 24), key: None}, protocol=D13B)


@pytest.mark.parametrize("mutation", ["truncate", "swap", "repeat_id", "limits", "size", "stage", "rows",
                                      "cut", "focus", "template"])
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
        bad["stage"] = D13.stage
    elif mutation == "cut":
        bad["replication_size"] = 8
    elif mutation == "focus":
        bad["focused_template"] = roster[0]["task"]["template_id"]
    elif mutation == "template":
        roster[16]["task"]["template_id"] = roster[0]["task"]["template_id"]
    else:
        bad["input_row_counts"][23] = 12
    with pytest.raises(LiveAdmissionDenied):
        pilot_host.sequence(bad, tmp_path, lambda _: pytest.fail("dispatch"), example)
    assert not list(tmp_path.iterdir())


def test_terminal_budget_before_any_scope(tmp_path, monkeypatch, batch):
    monkeypatch.setattr(pilot_host, "prepare", lambda *a, **kw: (batch, [], "fixture", "fixture"))

    def cancel(prompt, _):
        for text in ("24 个新实例", "48 次", "24 条", "GET 最多 24 次", "456 次生成", "2842368 Token",
                     "21600 秒", "393157209168 字节", "等待 8 秒", "18000 秒", "后 8 项均值专项"):
            assert text in prompt
        raise KeyboardInterrupt

    monkeypatch.setattr(pilot_host, "terminal_confirmation", cancel)
    mask = os.umask(0o077)
    try:
        with pytest.raises(KeyboardInterrupt):
            pilot_host.run(tmp_path, protocol=D13B)
    finally:
        os.umask(mask)
    assert not list(tmp_path.iterdir())


def test_third_block_audit_failure_cannot_restart(tmp_path, batch):
    seen = []

    def dispatch(spec):
        seen.append(spec["slot"])

    def audit(spec):
        if spec["slot"] == 17:
            raise RuntimeError("stop")
        return example(spec)

    with pytest.raises(RuntimeError):
        pilot_host.sequence(batch, tmp_path, dispatch, audit)
    with pytest.raises(FileExistsError):
        pilot_host.sequence(batch, tmp_path, dispatch, audit)
    assert seen == list(range(1, 18))
    assert len(list(tmp_path.glob("audit_*.json"))) == 16


def test_cohorts_preserve_pairwise_denominators(batch):
    labels = ([(1, 1, 1)]*8 + [(0, 1, 1), (0, None, 1), (1, 0, 1), ()] + [(1, 1, 1)]*4
              + [(0, 1, 0), (0, 0, 1), (None, 1, 0)] + [(1, 1, 1)]*5)
    rows = [example(spec, y) for spec, y in zip(batch["roster"], labels, strict=True)]
    prefix = aggregate(batch, rows[:16])
    assert prefix["pending"] == 8 and prefix["by_cohort"]["mean_followup"]["sources"] == 0
    assert prefix["by_block"]["1"]["comparisons"]["EPR_vs_CONTINUE"]["rescue_rate"] is None
    partial = aggregate(batch, rows[:17])
    assert partial["by_cohort"]["mean_followup"]["sources"] == 1
    result = aggregate(batch, rows)
    assert result["pending"] == 0 and result["overall"]["complete_binary_triples"] == 21
    assert result["totals"]["model_requests"] == 24+23*3
    assert sum(g["sources"] for g in result["by_input_rows"].values()) == 24
    core = result["by_cohort"]["replication"]
    focus = result["by_cohort"]["mean_followup"]
    assert core == prefix["by_cohort"]["replication"] == partial["by_cohort"]["replication"]
    assert focus == result["by_block"]["3"]
    for group, expected in ((core, (14, 1, 1, 1)), (focus, (7, 1, 0, 2)), (result["overall"], (21, 2, 1, 3))):
        pair = group["comparisons"]["EPR_vs_CONTINUE"]
        assert (pair["n"], pair["rescue"], pair["harm"], pair["paired_control_failures"]) == expected
        assert pair["rescue_rate"] == expected[1]/expected[3]
    assert core["comparisons"]["REPLAN_vs_CONTINUE"]["paired_control_failures"] == 2
    with pytest.raises(LiveAdmissionDenied):
        aggregate(batch, rows[:15]+rows[16:])


@pytest.mark.parametrize("slot", range(1, 25))
def test_d13b_reference(tmp_path, batch, slot):
    spec = member(batch, slot)
    task, contract, fault, n = instance(ROOT, slot, protocol=D13B)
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
        return ({"totals": {"north": total}, "counts": {"north": len(items)}} if slot <= 16 and slot % 2
                else {"north": total/len(items)})

    case = ExpansionCase(task, {}, fault, task.template_id.removeprefix("iexp_"))
    ref = reference_fixture(case, tmp_path)
    assert ref["passed"] and len(ref["checks"]) == 9 and ref["result"] == answer(valid)
    for wrong in (north, [v for v in valid if int(v["value"]) > 2*n],
                  list({tuple(v.items()): v for v in valid}.values())):
        assert not ExpansionVerifier().verify(task, ref["environment"], answer(wrong)).passed


@pytest.mark.parametrize("slot", range(1, 25))
def test_d13b_sdk(tmp_path, monkeypatch, jobs, batch, slot):
    spec = member(batch, slot)
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *a, **kw: spec)
    fake = fixtures.FakeCPU
    monkeypatch.setattr(fixtures, "FakeCPU", lambda jobs: fake(jobs, count=lambda _wire: 6656))
    folder, epr, _ = run_fixture(tmp_path, monkeypatch, jobs, "full", protocol=D13B, candidate_factory=candidate)
    audit = audit_run(folder, expected_protocol=D13B)
    row = extract_row(folder, spec, audit, protocol=D13B)
    assert not audit["real_gate_pass"] and row["eligible"] and row["entered_execution"]
    assert row["labels"] == {"CONTINUE": 1, "EPR": 1, "REPLAN": 1}
    assert epr["tool_attempts"] == (5 if slot <= 16 and slot % 2 else 4)
    assert epr["budget"]["steps_verified"] and epr["final_answer_requests"] == 1
    assert read(folder/"accounting.json")["real_qwen_calls"] == 0
    with pytest.raises(LiveAdmissionDenied):
        audit_run(folder, expected_protocol=D13)
