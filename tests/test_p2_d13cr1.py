"""Independent D13-C continuation. All network paths are synthetic in this suite."""
from copy import deepcopy

import pytest

from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_epr.live import pilot_host
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest, verify_cpu_audit
from risk_agent_epr.live.contracts import D13B, D13C, D13CR1, checkpoint_slot, planner_for, sha
from risk_agent_epr.live.pilot import checked_size
from risk_agent_epr.live.pilot_analysis import aggregate, extract_row, verify_d13c_stop
from risk_agent_epr.live.pilot_delegation import CONTROLS, SOURCE
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401
from test_p2_d10c7 import run_fixture
from test_p2_d11 import example, member
from test_p2_d11b import candidate


@pytest.fixture(scope="module")
def batch():
    cpu = {"path":"runs/phase2_p2_d13cr1_readiness/20261215_01/20261214T194542Z_6c794723/cpu_audit.json","sha256":"973b6fc926c068fcb491089deece8fe88a66535630f5c4a21e8cd0087edb9ea5"}
    return manifest_remote(ROOT, protocol=D13CR1, code_freeze_commit="f"*40,
                           run_id="p2_d13cr1_20261215T000000Z_abcdef01", renderer_audit=cpu,
                           delegation_sha256="d"*64)


def test_frozen_suffix_and_fresh_cpu_receipt(batch):
    old = read(ROOT/D13C.manifest)
    assert verify_d13c_stop(ROOT)["unstarted"] == checked_size(batch) == 19
    assert batch["previous_manifest_sha256"] == sha(ROOT/D13C.manifest)
    assert batch["entry"]["confirmation_scope"] == SOURCE and not batch["entry"]["actual_TTY_confirmation_required"]
    assert planner_for(D13CR1) is planner_for(D13C) and all(batch[k] == old[k] for k in CONTROLS)
    assert batch["original_slots"] == list(range(6, 25)) and batch["block_sizes"] == [3, 8, 8]
    assert batch["replication_size"] == 11 and batch["input_row_counts"] == old["input_row_counts"][1:]
    assert batch["batch_limits"] == dict(tasks=19, sequential=True, attempts_per_slot=1, replacements=0,
        temporary_forward_ssh=1, identity_ssh=38, cpu_ssh=19, GET=19, weight_read_bytes=311249457258,
        model_requests=361, joint_tokens=2250208, tool_attempts=380, agent_steps=494, wall_seconds=17100)
    initial = read(ROOT/D13B.manifest)
    assert all(row["task"]["task_id"] in batch["excluded_historical_task_ids"] for row in initial["roster"][:5])
    for row, prior in zip(batch["roster"], old["roster"][1:], strict=True):
        assert row == {**prior, "slot": prior["slot"] - 1, "run_id": row["run_id"]}
        assert row["run_id"] != prior["run_id"] and row["task"]["task_id"] not in batch["excluded_historical_task_ids"]
    assert len({checkpoint_slot(member(batch, i), protocol=D13CR1) for i in range(1, 20)}) == 19
    receipt = verify_cpu_audit(ROOT, batch["renderer_audit"])
    assert 0 < receipt["to_hello_seconds"] < receipt["to_calibrated_seconds"] < 150
    validate_remote_manifest(ROOT, batch, protocol=D13CR1)


@pytest.mark.parametrize("key", ["renderer_audit", "budget", "previous_manifest_sha256", "entry", "analysis_plan_sha256"])
def test_reject_old_receipt_or_altered_proposal(batch, key):
    replacement = read(ROOT/D13C.manifest)["renderer_audit"] if key == "renderer_audit" else None
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, {**batch, key: replacement}, protocol=D13CR1)


@pytest.mark.parametrize("key", ["started", "reorder", "block_sizes", "replication_size", "original_slots",
                                 "input_row_counts", "batch_limits", "repeat_id"])
def test_reject_before_start(tmp_path, batch, key):
    value = deepcopy(batch)
    rows = value["roster"]
    if key == "started":
        rows[0]["task"] = read(ROOT/D13C.manifest)["roster"][0]["task"]
    elif key == "reorder":
        rows.reverse()
    elif key == "repeat_id":
        rows[-1]["run_id"] = rows[0]["run_id"]
    else:
        value[key] = None
    with pytest.raises(LiveAdmissionDenied):
        pilot_host.sequence(value, tmp_path, lambda _: pytest.fail("dispatched"), example)
    assert not list(tmp_path.iterdir())


def test_prefix_strata_and_missing_labels(batch):
    rows = [example(row, (0, None, 1) if row["slot"] == 1 else (1, 1, 1)) for row in batch["roster"]]
    for n in (0, 1, 3, 4, 11, 12, 19):
        result = aggregate(batch, rows[:n])
        assert result["pending"] == 19-n
        assert [g["sources"] for g in result["by_block"].values()] == [min(3, n), min(8, max(0, n-3)), max(0, n-11)]
        assert result["by_cohort"]["replication"]["sources"] == min(n, 11)
        assert result["by_cohort"]["mean_followup"] == result["by_block"]["3"]
        assert result["overall"]["comparisons"]["EPR_vs_CONTINUE"]["rescue_rate"] is None


@pytest.mark.parametrize("slot", range(1, 20))
def test_d13cr1_sdk(tmp_path, monkeypatch, jobs, batch, slot):
    spec = member(batch, slot)
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *a, **kw: spec)
    fake = fixtures.FakeCPU
    monkeypatch.setattr(fixtures, "FakeCPU", lambda jobs: fake(jobs, count=lambda _wire: 6656))
    folder, epr, _ = run_fixture(tmp_path, monkeypatch, jobs, "full", protocol=D13CR1, candidate_factory=candidate)
    audit = audit_run(folder, expected_protocol=D13CR1)
    row = extract_row(folder, spec, audit, protocol=D13CR1)
    assert not audit["real_gate_pass"] and row["eligible"] and row["entered_execution"]
    assert row["labels"] == {"CONTINUE": 1, "EPR": 1, "REPLAN": 1}
    assert epr["tool_attempts"] == (5 if slot <= 11 and slot % 2 == 0 else 4)
    assert epr["budget"]["steps_verified"] and epr["final_answer_requests"] == 1
    assert read(folder/"accounting.json")["real_qwen_calls"] == 0
    with pytest.raises(LiveAdmissionDenied):
        audit_run(folder, expected_protocol=D13C)
