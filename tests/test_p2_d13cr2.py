"""Real receipt replay is read-only. New SDK scenarios use synthetic credentials only."""
from copy import deepcopy

import pytest

from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.user_confirmed_admission import MODE as TERMINAL
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.c7_audit import verify_epr_receipts, verify_parent_provenance
from risk_agent_epr.live.contracts import D13B, D13C, D13CR1, D13CR2, ROLE, receipt_scope, sha
from risk_agent_epr.live.pilot import checked_size
from risk_agent_epr.live.pilot_analysis import aggregate, verify_d13cr1_stop, extract_row
from risk_agent_epr.live.pilot_delegation import MODE, CONTROLS
from risk_agent_epr.live import pilot_host
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401
from test_p2_d10c7 import run_fixture
from test_p2_d11 import example, member
from test_p2_d11b import candidate


def first(protocol):
    return ROOT/member(read(ROOT/protocol.manifest), 1)["private_output"]


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT, protocol=D13CR2, code_freeze_commit="f"*40, delegation_sha256="d"*64,
                           run_id="p2_d13cr2_20261215T000000Z_abcdef01",
                           renderer_audit=read(ROOT/D13CR1.manifest)["renderer_audit"])


def test_real_delegation_reconciles_but_incident_stays_blocked():
    folder = first(D13CR1)
    accounting = read(folder/"accounting.json")
    assert not accounting["valid"] and accounting["epr_receipt_error"]["message"] == "D10C4_C7_parent_provenance"
    assert read(folder/"parent_receipt.json")["evidence_role"] == MODE
    verify_epr_receipts(folder, read(folder/"collection/EPR_result.json"), accounting["providers"],
                        False, protocol=D13CR1)
    with pytest.raises(LiveAdmissionDenied, match="C7_accounting_disagreement"):
        audit_run(folder, expected_protocol=D13CR1)
    assert read(folder/"gate_verdict.json")["status"] == "BLOCKED"
    assert verify_d13cr1_stop(ROOT)["unstarted"] == 18


def test_legacy_terminal_is_still_distinct():
    folder = first(D13B)
    parent = read(folder/"parent_receipt.json")
    assert parent["evidence_role"] == TERMINAL
    verify_parent_provenance(folder, parent, False, D13B)
    parent["grant"]["delegation_sha256"] = "b"*64
    with pytest.raises(LiveAdmissionDenied):
        verify_parent_provenance(folder, parent, False, D13B)


@pytest.mark.parametrize("key", ["manifest_sha256", "final_head", "reference", "issued_at", "expires_at",
                                 "nonce", "confirmation_sha256", "delegation_sha256", "terminal", "fixture",
                                 "parent_role", "strip", "grant_digest"])
def test_cannot_forge_live_origin(key):
    folder = first(D13CR1)
    parent = read(folder/"parent_receipt.json")
    grant = parent["grant"]
    if key in ("confirmation_sha256", "grant_digest"):
        parent[key] = "0"*64
    elif key == "parent_role":
        parent["evidence_role"] = TERMINAL
    elif key in ("terminal", "fixture"):
        parent["evidence_role"] = grant["evidence_role"] = ROLE if key == "fixture" else TERMINAL
    elif key == "strip":
        del grant["delegation_sha256"]
        parent["evidence_role"] = grant["evidence_role"] = TERMINAL
    else:
        grant[key] = "0"*64
    if key != "grant_digest":
        parent["grant_digest"] = receipt_scope(grant)
    with pytest.raises(LiveAdmissionDenied):
        verify_parent_provenance(folder, parent, False, D13CR1)


def test_roster_controls_and_two_incomplete_cells(batch):
    old = read(ROOT/D13CR1.manifest)
    assert checked_size(batch) == 18 and batch["original_slots"] == list(range(7, 25))
    assert batch["previous_manifest_sha256"] == sha(ROOT/D13CR1.manifest)
    assert batch["block_sizes"] == [2, 8, 8] and batch["replication_size"] == 10
    assert batch["input_row_counts"] == old["input_row_counts"][1:]
    assert all(batch[k] == old[k] for k in CONTROLS)
    assert batch["batch_limits"] == dict(tasks=18, sequential=True, attempts_per_slot=1, replacements=0,
        temporary_forward_ssh=1, identity_ssh=36, cpu_ssh=18, GET=18, weight_read_bytes=294867906876,
        model_requests=342, joint_tokens=2131776, tool_attempts=360, agent_steps=468, wall_seconds=16200)
    for prev, current in zip(old["roster"][1:], batch["roster"], strict=True):
        assert current == {**prev, "slot": prev["slot"] - 1, "run_id": current["run_id"]}
        assert current["run_id"] != prev["run_id"]
    assert all(s["task"]["task_id"] in batch["excluded_historical_task_ids"]
               for s in read(ROOT/D13B.manifest)["roster"][:6])
    validate_remote_manifest(ROOT, batch, protocol=D13CR2)
    rows = [example(r) for r in batch["roster"]]
    for n in (0, 1, 2, 3, 10, 11, 18):
        result = aggregate(batch, rows[:n])
        assert [g["sources"] for g in result["by_block"].values()] == [min(n, 2), min(8, max(0, n-2)), max(0, n-10)]
        assert result["by_cohort"]["replication"]["sources"] == min(n, 10)
        assert result["by_cohort"]["mean_followup"] == result["by_block"]["3"]


@pytest.mark.parametrize("protocol", [D13B, D13C, D13CR1])
def test_exclude_started_members(tmp_path, batch, protocol):
    changed = deepcopy(batch)
    changed["roster"][0]["task"] = read(ROOT/protocol.manifest)["roster"][0]["task"]
    with pytest.raises(LiveAdmissionDenied):
        pilot_host.sequence(changed, tmp_path, lambda _: pytest.fail("dispatched"), example)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("slot", range(1, 19))
def test_d13cr2_sdk(tmp_path, monkeypatch, jobs, batch, slot):
    spec = member(batch, slot)
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *a, **kw: spec)
    fake = fixtures.FakeCPU
    monkeypatch.setattr(fixtures, "FakeCPU", lambda jobs: fake(jobs, count=lambda _wire: 6656))
    folder, epr, _ = run_fixture(tmp_path, monkeypatch, jobs, "full", protocol=D13CR2, candidate_factory=candidate)
    audit = audit_run(folder, expected_protocol=D13CR2)
    row = extract_row(folder, spec, audit, protocol=D13CR2)
    assert not audit["real_gate_pass"] and row["eligible"] and row["entered_execution"]
    assert row["labels"] == {"CONTINUE": 1, "EPR": 1, "REPLAN": 1}
    assert epr["tool_attempts"] == (5 if slot <= 10 and slot % 2 else 4)
    assert epr["budget"]["steps_verified"] and epr["final_answer_requests"] == 1
    assert read(folder/"accounting.json")["real_qwen_calls"] == 0
    with pytest.raises(LiveAdmissionDenied):
        audit_run(folder, expected_protocol=D13CR1)
