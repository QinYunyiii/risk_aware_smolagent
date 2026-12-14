"""D12-R1 offline clock, scope, history and new-protocol transport checks."""
from datetime import datetime, timedelta, timezone
import os
from types import SimpleNamespace

import pytest

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_epr.live import pilot_clock, pilot_host
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import D12, D12R1, planner_for
from risk_agent_epr.live.pilot import D12_STOP_SHA
from risk_agent_epr.live.pilot_analysis import extract_row, verify_d12_stop
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401
from test_p2_d10c7 import run_fixture
from test_p2_d11 import member
from test_p2_d11b import candidate


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT, protocol=D12R1, code_freeze_commit="f"*40,
                           run_id="p2_d12r1_20261214T000000Z_abcdef01")


def test_frozen_inputs_across_distinct_scopes(batch):
    old = read(ROOT/D12.manifest)
    assert verify_d12_stop(ROOT)["stopped_summary_sha256"] == batch["stopped_batch_sha256"] == D12_STOP_SHA
    assert batch["stage"] == "P2-D12-R1" and planner_for(D12R1) is planner_for(D12)
    assert batch["original_analysis_sha256"] == old["analysis_plan_sha256"]
    assert batch["preconnect_clock"] == dict(wait_seconds=8, minimum_utc_age_seconds=4, attempts=1)
    for key in ("private_output", "batch_id", "grant_schema", "analysis_plan_sha256"):
        assert batch[key] != old[key]
    assert old["budget"] == batch["budget"] and old["batch_limits"] == batch["batch_limits"]
    assert old["proposed_grant_validity_seconds"] == batch["proposed_grant_validity_seconds"]
    for prior, proposed in zip(old["roster"], batch["roster"], strict=True):
        assert prior["run_id"] != proposed["run_id"]
        assert dict(prior, run_id=proposed["run_id"]) == proposed
    for key in ("preconnect_clock", "stopped_batch_sha256", "original_analysis_sha256"):
        with pytest.raises(LiveAdmissionDenied):
            validate_remote_manifest(ROOT, {**batch, key: None}, protocol=D12R1)


START = datetime(2026, 12, 14, tzinfo=timezone.utc)


def clock_example(age=8, elapsed=8_000_000_000):
    scope = dict(issued_at=START.isoformat(), expires_at=(START+timedelta(hours=5)).isoformat(),
                 issued_monotonic_ns=123)
    receipt = dict(scope_sha256=canonical_hash(scope), before_ns=123, after_ns=123+elapsed,
                   raw_utc=(START+timedelta(seconds=age)).isoformat())
    return scope, receipt


@pytest.mark.parametrize("age", [4, 5.801835, 8, 17999.999])
def test_one_observation_inside_original_window(age):
    scope, receipt = clock_example(age)
    original = canonical_hash(scope)
    pilot_clock.check_clock(scope, receipt)
    assert canonical_hash(scope) == original


@pytest.mark.parametrize("age,elapsed", [
    (-0.504696, 8), (0, 8), (3.999999, 8), (18000, 8), (18001, 8),
    (8, 7.999999), (8, -1), (8, 18000)])
def test_expiry_backstep_and_short_wait_fail_closed(age, elapsed):
    with pytest.raises(LiveAdmissionDenied):
        pilot_clock.check_clock(*clock_example(age, round(elapsed*1e9)))


@pytest.mark.parametrize("key,value", [("scope_sha256", "f"*64), ("before_ns", 122),
                                      ("after_ns", True), ("raw_utc", "2026-12-14T00:00:08"), ("extra", 0)])
def test_clock_evidence_mutations(key, value):
    scope, receipt = clock_example()
    with pytest.raises(LiveAdmissionDenied):
        pilot_clock.check_clock(scope, {**receipt, key: value})


def test_single_local_wait(monkeypatch):
    ticks = iter([123, 8000000123])
    waits = []
    monkeypatch.setattr(pilot_clock, "time", SimpleNamespace(monotonic_ns=lambda: next(ticks), sleep=waits.append))
    scope, _ = clock_example()
    measurement = pilot_clock.observe_clock(scope)
    assert waits == [8] and measurement["scope_sha256"] == canonical_hash(scope)
    assert measurement["after_ns"]-measurement["before_ns"] == 8000000000


def test_refusal_precedes_forward_and_member(monkeypatch, tmp_path, batch):
    scope, receipt = clock_example(-0.504696)
    fixture = dict(batch, private_output="synthetic")
    calls = []
    ledger = SimpleNamespace(claim_record=lambda name, digest: calls.append(name.split(":")[1]))
    monkeypatch.setattr(pilot_host, "prepare", lambda *a, **kw: (fixture, [], "fixture", "fixture"))
    monkeypatch.setattr(pilot_host, "terminal_confirmation", lambda *_: "synthetic")
    monkeypatch.setattr(pilot_host, "_confirmed", lambda *a, **kw: ({}, scope))
    monkeypatch.setattr(pilot_host, "_open_local_ledger", lambda: ledger)
    monkeypatch.setattr(pilot_clock, "observe_clock", lambda _: calls.append("sample") or receipt)
    monkeypatch.setattr(pilot_host, "subprocess", SimpleNamespace(Popen=lambda *a, **kw: pytest.fail("forward")))
    before = os.umask(0o077)
    try:
        with pytest.raises(LiveAdmissionDenied, match="pilot_clock_utc"):
            pilot_host.run(tmp_path, protocol=D12R1)
    finally:
        os.umask(before)
    assert calls == ["batch", "approval", "sample"]
    folder = tmp_path/"synthetic"
    assert {f.name for f in folder.iterdir()} == {"scope.json", "preconnect_clock.json", "stopped.json"}
    assert read(folder/"preconnect_clock.json") == receipt
    assert read(folder/"stopped.json")["retry_allowed"] is False


@pytest.mark.parametrize("slot", range(1, 9))
def test_r1_native_smoke(tmp_path, monkeypatch, jobs, batch, slot):
    spec = member(batch, slot)
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *a, **kw: spec)
    fake = fixtures.FakeCPU
    monkeypatch.setattr(fixtures, "FakeCPU", lambda jobs: fake(jobs, count=lambda _wire: 6656))
    folder, plan, _ = run_fixture(tmp_path, monkeypatch, jobs, "full", protocol=D12R1, candidate_factory=candidate)
    audit = audit_run(folder, expected_protocol=D12R1)
    row = extract_row(folder, spec, audit, protocol=D12R1)
    assert not audit["real_gate_pass"] and row["eligible"]
    assert row["labels"] == {"EPR": 1, "CONTINUE": 1, "REPLAN": 1}
    assert plan["tool_attempts"] == (5 if slot % 2 else 4) and plan["final_answer_requests"] == 1
    assert all(plan["verifier"]["checks"].values()) and len(plan["verifier"]["checks"]) == 9
    with pytest.raises(LiveAdmissionDenied):
        audit_run(folder, expected_protocol=D12)
