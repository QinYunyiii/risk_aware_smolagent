"""Synthetic transport and local fixture only, including revocation and censored outcomes."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from itertools import product
import json
from types import SimpleNamespace
import uuid

import pytest

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.faults import FaultInjector
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.user_confirmed_admission import require_user_confirmation_witness
from risk_agent_epr.live import d14, pilot_host, pilot_delegation as policy
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import D13CR2, D14, receipt_scope, sha
from risk_agent_epr.live.pilot import checked_size, batch_limits
from risk_agent_epr.live.pilot_analysis import aggregate, verify_d13cr2, extract_row, verify_scope
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401
from test_p2_d10c7 import run_fixture
from test_p2_d11 import example, member
from test_p2_d11b import candidate
from test_p2_pilot_delegation import marker, SETTINGS


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT, protocol=D14, code_freeze_commit="f"*40,
                           run_id="p2_d14_20261215T000000Z_abcdef01",
                           renderer_audit=read(ROOT/D13CR2.manifest)["renderer_audit"])


def test_predecessor_and_exact_factorial(batch):
    assert verify_d13cr2(ROOT)["audited"] == 18
    previous = read(ROOT/D13CR2.manifest)
    assert batch["previous_manifest_sha256"] == sha(ROOT/D13CR2.manifest)
    assert {k for k in policy.CONTROLS if batch[k] != previous[k]} == {"source_eligibility", "evaluator_only_fault"}
    assert checked_size(batch) == 24 and batch["batch_limits"] == batch_limits(24)
    assert batch["batch_limits"]["model_requests"] == 456
    assert batch["entry"]["actual_TTY_confirmation_required"] is True
    assert [r["fault_type"][:2] for r in batch["roster"]] == ["F1","F2","F5"]*4 + ["F2","F5","F1"]*4
    for start in (0, 12):
        cells = Counter((r["fault_type"], r["task"]["template_id"], batch["input_row_counts"][r["slot"]-1])
                        for r in batch["roster"][start:start+12])
        assert len(cells) == 12 and set(cells.values()) == {1}
    validate_remote_manifest(ROOT, batch, protocol=D14)


@pytest.mark.parametrize("key", ["schedule", "assignment", "digest", "id", "input", "swap", "budget",
                                 "index", "prompt", "clock", "approval", "template", "history"])
def test_cannot_reassign_or_expand(batch, key):
    b = deepcopy(batch)
    first, second = b["roster"][:2]
    if key == "schedule":
        b["evaluator_only_fault"]["schedule"].reverse()
    elif key == "assignment":
        first["fault_type"] = d14.F5
    elif key == "digest":
        first["task"]["fault_config_hash"] = second["task"]["fault_config_hash"]
    elif key == "id":
        first["run_id"] = second["run_id"]
    elif key == "input":
        first["task"]["fixture_hash"] = second["task"]["fixture_hash"]
    elif key == "swap":
        b["roster"][:2] = [second, first]
    elif key == "budget":
        b["batch_limits"]["model_requests"] += 1
    elif key == "index":
        b["input_index_sha256"] = "e"*64
    elif key == "prompt":
        b["prompt_hash"] = "f"*64
    elif key == "clock":
        b["proposed_grant_validity_seconds"] += 1
    elif key == "approval":
        b["approval_received"] = True
    elif key == "template":
        first["task"]["template_id"] = second["task"]["template_id"]
    else:
        b["excluded_historical_task_ids"].append(first["task"]["task_id"])
    with pytest.raises(LiveAdmissionDenied):
        policy.bind(b, D14, "a"*64)


def test_base_policy_alone_never_authorizes_d14(tmp_path):
    marker(tmp_path)
    with pytest.raises(LiveAdmissionDenied, match="delegation_d14_absent"):
        policy.for_registration(tmp_path, D14)
    assert policy.for_registration(tmp_path, D13CR2) == policy.active_policy(tmp_path)


@pytest.mark.parametrize("change", ["parent", "scope", "mode", "remove"])
def test_local_binding_and_revocation(tmp_path, monkeypatch, batch, change):
    base = marker(tmp_path)
    extra = tmp_path / policy.D14_POLICY
    record = policy.d14_record(tmp_path, policy.active_policy(tmp_path), "d"*64)
    extra.write_text(json.dumps(record))
    extra.chmod(0o600)
    b = deepcopy(batch)
    digest = policy.for_registration(tmp_path, D14)
    policy.bind(b, D14, digest)
    assert policy.active_policy(tmp_path) != digest
    path = tmp_path/D14.manifest
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(b))
    with pytest.raises(LiveAdmissionDenied, match="new_registration"):
        policy.for_registration(tmp_path, D14)
    monkeypatch.setattr(pilot_host, "RemoteModelSettings", SimpleNamespace(from_yaml=lambda _: SETTINGS))
    monkeypatch.setattr(pilot_host, "secrets", SimpleNamespace(token_hex=lambda _: "fixture:"+uuid.uuid4().hex))
    grants, scope = pilot_host._confirmed(tmp_path, b, "b"*40, sha(path), None, D14.approval_prefix+"a"*16, protocol=D14)
    verify_scope(b, D14, scope, sha(path))
    assert len(grants) == 24
    grant, witness = grants[b["roster"][0]["run_id"]]
    check = dict(scope_hash=receipt_scope(grant), now=datetime.now(timezone.utc))
    assert require_user_confirmation_witness(witness, **check)["delegation_sha256"] == digest
    if change == "parent":
        base.write_text(json.dumps(policy.policy_record(tmp_path, "b"*64)))
    elif change == "scope":
        extra.write_text(json.dumps({**record, "controls_sha256": policy.CONTROLS_SHA256}))
    elif change == "mode":
        extra.chmod(0o644)
    else:
        extra.rename(extra.with_suffix(".disabled"))
    with pytest.raises(LiveAdmissionDenied):
        require_user_confirmation_witness(witness, **check)


def evidence(kind):
    fault = d14.configuration(kind)
    args = {"path": "data/a.csv"}
    phase, status, received, error = d14.EVENTS[kind]
    event = dict(fault_type=kind, fault_id=fault["fault_id"], seed=fault["fault_seed"], triggered=True,
                 call_index=1, tool_name="read_csv", arguments_hash=FaultInjector._arguments_hash(args),
                 phase=phase, commit_status=status, response_received=received, error_type=error)
    text = f"Call id: fixture\nError:\nError executing tool 'read_csv' with arguments {args}: VisibleToolError: {d14.MESSAGES[kind]}\n"
    return event, [dict(role="tool-response", content=[dict(type="text", text=text)])], fault


@pytest.mark.parametrize("key", ["role", "missing", "extra", "call_index", "seed", "fault_id", "fault_type",
                                 "error_type", "phase", "commit_status", "arguments_hash", "tool_name", "digest",
                                 "response_received", "prefix", "duplicate", "forged", "other_error"])
def test_spoofed_fault_is_rejected(key):
    event, prefix, fault = evidence(d14.F1)
    events = [event]
    if key == "role":
        prefix[0]["role"] = "assistant"
    elif key == "missing":
        prefix.clear()
    elif key == "extra":
        prefix *= 2
    elif key == "duplicate":
        events *= 2
    elif key == "forged":
        events.clear()
    elif key == "other_error":
        _, prefix, _ = evidence(d14.F2)
    elif key in event:
        event[key] = True if key in ("response_received", "call_index") else "invalid"
    pair = {"source_prefix_hash": canonical_hash(prefix) if key != "prefix" else "f"*64}
    with pytest.raises(LiveAdmissionDenied):
        d14.eligibility(events, prefix, pair, fault, "c"*64 if key == "digest" else canonical_hash(fault))


@pytest.mark.parametrize("kind", [d14.F1, d14.F2, d14.F5])
def test_no_boundary_or_no_trigger(kind):
    event, prefix, fault = evidence(kind)
    assert not d14.eligibility([event], [], None, fault, canonical_hash(fault))["eligible"]
    assert not d14.eligibility([], [], {"source_prefix_hash": canonical_hash([])}, fault, canonical_hash(fault))["eligible"]


def test_complete_triples_and_pairwise_denominators(batch):
    values = list(product([0,1], repeat=3)) + [(None,1,0), (0,None,0), (), (0,1,None)]
    result = aggregate(batch, [example(s, v) for s, v in zip(batch["roster"], values)])
    overall = result["overall"]
    info = overall["recovery"]
    assert info["counts"] == {f"{i:03b}": 1 for i in range(8)}
    assert info["control_failures"] == 4 and info["epr_only_rate"] == info["replan_only_rate"] == 0.25
    assert info["nonbinary"] == [9,10,12] and info["no_checkpoint"] == [11]
    assert overall["comparisons"]["EPR_vs_REPLAN"]["n"] == 9
    assert result["pending"] == 12 and result["independent_recovery"]["positive_in_both_blocks"] is None
    assert result["by_block"]["2"]["recovery"]["epr_only_rate"] is None
    assert all(g["sources"] == 4 for g in result["by_fault"].values())


@pytest.mark.parametrize("second, verdict", [((0,1,0), True), ((0,0,1), False), ((0,1,1), False),
                                             ((1,1,0), None), ((0,None,0), None)])
def test_descriptive_repeatability(batch, second, verdict):
    rows = [example(s, (1,1,0)) for s in batch["roster"]]
    rows[0] = example(batch["roster"][0], (0,1,0))
    rows[12] = example(batch["roster"][12], second)
    result = aggregate(batch, rows)
    assert result["independent_recovery"]["positive_in_both_blocks"] is verdict
    assert result["independent_recovery"]["more_control_failures"] is False
    assert result["overall"]["recovery"]["control_success_net"] >= 22


@pytest.mark.parametrize("slot", range(1, 25))
def test_d14_sdk(tmp_path, monkeypatch, jobs, batch, slot):
    spec = member(batch, slot)
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *a, **kw: spec)
    fake = fixtures.FakeCPU
    monkeypatch.setattr(fixtures, "FakeCPU", lambda jobs: fake(jobs, count=lambda _wire: 6656))
    folder, epr, _ = run_fixture(tmp_path, monkeypatch, jobs, "full", protocol=D14, candidate_factory=candidate)
    audit = audit_run(folder, expected_protocol=D14)
    row = extract_row(folder, spec, audit, protocol=D14)
    source = read(folder/"source_eligibility.json")
    assert source["fault_type"] == spec["fault_type"] and source["visible_error"]
    assert source["triggered_matching_faults"] == 1 and source["fault_config_hash"] == spec["task"]["fault_config_hash"]
    assert not audit["real_gate_pass"] and row["eligible"] and row["entered_execution"]
    assert row["labels"] == {"CONTINUE": 1, "EPR": 1, "REPLAN": 1}
    assert epr["tool_attempts"] == (5 if slot % 2 else 4)
    assert epr["budget"]["steps_verified"] and epr["final_answer_requests"] == 1
    assert read(folder/"accounting.json")["real_qwen_calls"] == 0
    with pytest.raises(LiveAdmissionDenied):
        audit_run(folder, expected_protocol=D13CR2)
