"""Offline evidence for the twenty never-started D13-B slots only."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta
import json
import os

import pytest

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_epr.live import pilot_host
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import D13B, D13C, checkpoint_slot, planner_for, sha, validate_grant
from risk_agent_epr.live.pilot import checked_size, instance
from risk_agent_epr.live.pilot_analysis import aggregate, extract_row, verify_d13b_stop
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c4_admission import fixture_grant, proposal
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401
from test_p2_d10c7 import run_fixture
from test_p2_d11 import example, member
from test_p2_d11b import candidate


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT, protocol=D13C, code_freeze_commit="f"*40,
                           run_id="p2_d13c_20261215T000000Z_abcdef01")


def test_c4_fixture_same_lifetime_rejects_both_time_boundaries():
    from risk_agent_epr.live.contracts import bindings
    from risk_agent.intervention.live_preflight import git_head
    import hashlib
    m = proposal()
    raw = json.dumps(m).encode()
    grant = fixture_grant(m, raw)
    expected = bindings(m, hashlib.sha256(raw).hexdigest(), git_head(ROOT),
                        RemoteModelSettings.from_yaml(ROOT/"configs/remote_model_continue_v2_2.yaml"))
    start, end = (datetime.fromisoformat(grant[k]) for k in ("issued_at", "expires_at"))
    assert end-start == timedelta(seconds=14402)
    validate_grant(grant, expected, now=start+timedelta(seconds=4), fixture=True)
    for instant in (start-timedelta(microseconds=1), end):
        with pytest.raises(LiveAdmissionDenied, match="grant_expired"):
            validate_grant(grant, expected, now=instant, fixture=True)


def test_d13c_only_unstarted_inputs_and_original_limits(batch):
    old = read(ROOT/D13B.manifest)
    assert checked_size(batch) == 20 and planner_for(D13C) is planner_for(D13B)
    assert batch["original_slots"] == list(range(5, 25)) and batch["block_sizes"] == [4, 8, 8]
    assert batch["replication_size"] == 12 and batch["input_row_counts"] == old["input_row_counts"][4:]
    assert batch["previous_manifest_sha256"] == sha(ROOT/D13B.manifest) == verify_d13b_stop(ROOT)["manifest_sha256"]
    assert not batch["research_dataset_eligible"] and not batch["approval_received"]
    for key in ("budget", "model", "prompt_hash", "candidate_schema_base_hash", "verifier",
                "evaluator_only_fault", "source_eligibility", "checkpoint", "execution_order",
                "connection_limits", "renderer_limits", "identity_requirements", "preconnect_clock",
                "proposed_grant_validity_seconds", "inference_policy"):
        assert batch[key] == old[key]
    assert batch["renderer_limits"]["startup_seconds"] == 150
    assert batch["batch_limits"] == dict(tasks=20, sequential=True, attempts_per_slot=1, replacements=0,
        temporary_forward_ssh=1, identity_ssh=40, cpu_ssh=20, GET=20, weight_read_bytes=327631007640,
        model_requests=380, joint_tokens=2368640, tool_attempts=400, agent_steps=520, wall_seconds=18000)
    for i, (row, prev) in enumerate(zip(batch["roster"], old["roster"][4:], strict=True), 1):
        assert row == {**prev, "slot": i, "run_id": row["run_id"]} and row["run_id"] != prev["run_id"]
        assert row["task"]["task_id"] not in batch["excluded_historical_task_ids"]
        assert instance(ROOT, i, protocol=D13C)[3] == prev["task"]["instance_parameter_n"]
    assert all(s["task"]["task_id"] in batch["excluded_historical_task_ids"] for s in old["roster"][:4])
    assert len({checkpoint_slot(member(batch, i), protocol=D13C) for i in range(1, 21)}) == 20
    for a, b in ((0, 4), (4, 12), (12, 20)):
        counts = Counter((s["task"]["template_id"], n) for s, n in zip(
            batch["roster"][a:b], batch["input_row_counts"][a:b], strict=True))
        assert len(counts) == (2 if a == 12 else 4) and len(set(counts.values())) == 1


@pytest.mark.parametrize("key", ["previous_manifest_sha256", "original_slots", "replication_size",
                                 "block_sizes", "budget", "renderer_limits", "task"])
def test_reject_changed_bindings(batch, key):
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, {**member(batch, 20), key: None}, protocol=D13C)


@pytest.mark.parametrize("key", ["original_slots", "replication_size", "block_sizes", "batch_limits",
                                 "input_row_counts", "roster", "insert_started"])
def test_invalid_suffix_never_dispatches(tmp_path, batch, key):
    bad = deepcopy(batch)
    if key == "insert_started":
        bad["roster"][0]["task"] = read(ROOT/D13B.manifest)["roster"][3]["task"]
    elif key == "roster":
        bad[key].pop()
    else:
        bad[key] = 0
    with pytest.raises(LiveAdmissionDenied):
        pilot_host.sequence(bad, tmp_path, lambda _: pytest.fail("dispatch"), example)
    assert not list(tmp_path.iterdir())


def test_terminal_shows_suffix_and_limits(tmp_path, monkeypatch, batch):
    monkeypatch.setattr(pilot_host, "prepare", lambda *a, **kw: (batch, [], "fixture", "fixture"))

    def cancel(prompt, expected):
        assert expected.startswith("批准执行 P2-D13-C ")
        for text in ("20 个新实例", "40 次", "20 条", "GET 最多 20 次", "380 次生成", "2368640 Token",
                     "18000 秒", "327631007640 字节", "等待 8 秒", "第 5–24 项", "前 12 项"):
            assert text in prompt
        raise KeyboardInterrupt

    monkeypatch.setattr(pilot_host, "terminal_confirmation", cancel)
    mask = os.umask(0o077)
    try:
        with pytest.raises(KeyboardInterrupt):
            pilot_host.run(tmp_path, protocol=D13C)
    finally:
        os.umask(mask)
    assert not list(tmp_path.iterdir())


def test_prefix_and_controls_do_not_pool_history(batch):
    labels = [(0, 1, 1), (1, None, 0), (), (1, 0, 1)] + [(1, 1, 1)]*8 + [(0, 0, 1)]*8
    rows = [example(s, y) for s, y in zip(batch["roster"], labels, strict=True)]
    for n in (0, 4, 5, 12, 13, 20):
        report = aggregate(batch, rows[:n])
        assert [g["sources"] for g in report["by_block"].values()] == [
            min(4, n), min(8, max(0, n-4)), max(0, n-12)]
        assert report["by_cohort"]["mean_followup"] == report["by_block"]["3"]
        assert report["pending"] == 20-n
    assert report["by_block"]["2"]["comparisons"]["EPR_vs_CONTINUE"]["rescue_rate"] is None
    assert report["by_cohort"]["replication"]["comparisons"]["EPR_vs_CONTINUE"]["rescue_rate"] == 1
    assert report["by_cohort"]["mean_followup"]["comparisons"]["EPR_vs_CONTINUE"]["rescue_rate"] == 0
    assert report["overall"]["comparisons"]["EPR_vs_CONTINUE"]["paired_control_failures"] == 9


@pytest.mark.parametrize("slot", range(1, 21))
def test_d13c_sdk(tmp_path, monkeypatch, jobs, batch, slot):
    spec = member(batch, slot)
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *a, **kw: spec)
    fake = fixtures.FakeCPU
    monkeypatch.setattr(fixtures, "FakeCPU", lambda jobs: fake(jobs, count=lambda _wire: 6656))
    folder, epr, _ = run_fixture(tmp_path, monkeypatch, jobs, "full", protocol=D13C, candidate_factory=candidate)
    audit = audit_run(folder, expected_protocol=D13C)
    row = extract_row(folder, spec, audit, protocol=D13C)
    assert not audit["real_gate_pass"] and row["eligible"] and row["entered_execution"]
    assert row["labels"] == {"CONTINUE": 1, "EPR": 1, "REPLAN": 1}
    assert epr["tool_attempts"] == (5 if slot <= 12 and slot % 2 else 4)
    assert epr["budget"]["steps_verified"] and epr["final_answer_requests"] == 1
    assert read(folder/"accounting.json")["real_qwen_calls"] == 0
    with pytest.raises(LiveAdmissionDenied):
        audit_run(folder, expected_protocol=D13B)
