"""Only temporary local policy files, synthetic grants and simulated transports."""
from copy import deepcopy
from datetime import datetime, timedelta
import json
import os
from types import SimpleNamespace
import uuid

import pytest

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.user_confirmed_admission import MODE, require_user_confirmation_witness
from risk_agent_epr.live import pilot_clock, pilot_delegation as policy, pilot_host
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import D11, D13C, ROLE, bindings, receipt_scope, sha, validate_grant
from risk_agent_epr.live.pilot import select
from risk_agent_epr.live.pilot_analysis import verify_scope
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401
from test_p2_d10c7 import run_fixture
from test_p2_d11 import example
from test_p2_d11b import candidate

HEAD = "b"*40
REFERENCE = D13C.approval_prefix + "a"*16
SETTINGS = RemoteModelSettings.from_yaml(ROOT/"configs/remote_model_continue_v2_2.yaml")


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT, protocol=D13C, code_freeze_commit="f"*40,
                           run_id="p2_d13c_20261215T000000Z_abcdef01")


def marker(root):
    path = root/policy.POLICY
    path.parent.mkdir(mode=0o700, parents=True)
    path.write_text(json.dumps(policy.policy_record(root, "a"*64)))
    path.chmod(0o600)
    return path


@pytest.fixture
def enrolled(tmp_path, batch, monkeypatch):
    marker(tmp_path)
    value = deepcopy(batch)
    policy.bind(value, D13C, policy.for_registration(tmp_path, D13C))
    path = tmp_path/D13C.manifest
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(value))
    monkeypatch.setattr(pilot_host, "RemoteModelSettings", SimpleNamespace(from_yaml=lambda _: SETTINGS))
    monkeypatch.setattr(pilot_host, "secrets", SimpleNamespace(token_hex=lambda _: "fixture:"+uuid.uuid4().hex))
    return value, sha(path)


def issue(root, enrolled, event=None):
    value, digest = enrolled
    return pilot_host._confirmed(root, value, HEAD, digest, event, REFERENCE, protocol=D13C)


def test_opt_in_new_registration_only(tmp_path, batch):
    assert policy.for_registration(tmp_path, D13C) is None
    assert batch["entry"]["actual_TTY_confirmation_required"] is True
    marker(tmp_path)
    assert policy.for_registration(tmp_path, D11) is None
    with pytest.raises(LiveAdmissionDenied, match="pilot_confirmation"):
        pilot_host._confirmed(ROOT, batch, HEAD, "f"*64, None, REFERENCE, protocol=D13C)
    path = tmp_path/D13C.acceptance
    path.parent.mkdir(parents=True)
    path.touch()
    with pytest.raises(LiveAdmissionDenied, match="new_registration"):
        policy.for_registration(tmp_path, D13C)


@pytest.mark.parametrize("change", ["file", "parent", "symlink", "hardlink", "project", "uid", "tasks", "unknown"])
def test_private_owner_and_exact_policy(tmp_path, change):
    path = marker(tmp_path)
    assert policy.active_policy(tmp_path)
    if change == "file":
        path.chmod(0o644)
    elif change == "parent":
        path.parent.chmod(0o755)
    elif change in ("symlink", "hardlink"):
        other = path.rename(path.with_suffix(".old"))
        if change == "symlink":
            path.symlink_to(other)
        else:
            path.hardlink_to(other)
    else:
        record = read(path)
        record.update({"project": dict(project="0"*64), "uid": dict(uid=-1), "tasks": dict(max_tasks=25),
                       "unknown": dict(override=True)}[change])
        path.write_text(json.dumps(record))
    with pytest.raises(LiveAdmissionDenied):
        policy.for_registration(tmp_path, D13C)


@pytest.mark.parametrize("key", ["budget", "batch_limits", "model", "identity_requirements", "renderer_limits",
                                 "connection_limits", "prompt_hash", "preconnect_clock", "evaluator_only_fault",
                                 "split", "historical", "research_dataset_eligible", "proposed_grant_validity_seconds"])
def test_no_expansion(batch, key):
    value = deepcopy(batch)
    if key == "split":
        value["roster"][0]["task"]["split"] = "test"
    elif key == "historical":
        value["excluded_historical_task_ids"].append(value["roster"][0]["task"]["task_id"])
    else:
        value[key] = None
    with pytest.raises(LiveAdmissionDenied):
        policy.bind(value, D13C, "c"*64)


def test_reconstruct_and_reject_tampering(tmp_path, enrolled):
    value, digest = enrolled
    validate_remote_manifest(ROOT, value, protocol=D13C)
    assert value["trusted_confirmation"]["mode"] == policy.MODE
    with pytest.raises(LiveAdmissionDenied, match="delegation_not_terminal"):
        issue(tmp_path, enrolled, "synthetic")
    with pytest.raises(LiveAdmissionDenied, match="new_registration"):
        policy.for_registration(tmp_path, D13C)
    value["entry"]["actual_TTY_confirmation_required"] = True
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, value, protocol=D13C)
    with pytest.raises(LiveAdmissionDenied):
        policy.validate_live_policy(tmp_path, value, D13C, digest)


def test_receipts_roles_expiry_and_revocation(tmp_path, enrolled):
    value, digest = enrolled
    grants, scope = issue(tmp_path, enrolled)
    verify_scope(value, D13C, scope, digest)
    assert len({g["nonce"] for g, _ in grants.values()}) == len(value["roster"])
    now = datetime.fromisoformat(scope["issued_at"])
    name = next(iter(grants))
    grant, witness = grants[name]
    expected = bindings(select(value, name), digest, HEAD, SETTINGS, protocol=D13C)
    validate_grant(grant, expected, now=now, fixture=False, protocol=D13C)
    for role in (ROLE, MODE):
        with pytest.raises(LiveAdmissionDenied, match="grant_role"):
            validate_grant({**grant, "evidence_role": role}, expected, now=now, fixture=False, protocol=D13C)
    record = require_user_confirmation_witness(witness, scope_hash=receipt_scope(grant), now=now)
    assert record["delegation_event_sha256"] == scope["event_sha256"]
    assert not {"user_event_id", "source_message_sha256"}.intersection(record)
    for when in (now-timedelta(seconds=1), now+timedelta(seconds=18000)):
        with pytest.raises(LiveAdmissionDenied):
            require_user_confirmation_witness(witness, scope_hash=receipt_scope(grant), now=when)
    for override in [dict(source="controlling_terminal"), dict(head="c"*40), dict(reference="x"),
                     dict(grants={}), dict(delegation_sha256="f"*64), dict(expires_at=scope["issued_at"])]:
        with pytest.raises(LiveAdmissionDenied):
            verify_scope(value, D13C, {**scope, **override}, digest)
    path = tmp_path/policy.POLICY
    path.rename(path.with_suffix(".disabled"))
    with pytest.raises(LiveAdmissionDenied, match="revoked"):
        require_user_confirmation_witness(witness, scope_hash=receipt_scope(grant), now=now)
    verify_scope(value, D13C, scope, digest)


@pytest.mark.parametrize("stop", ["none", "before_connect", "after_first"])
def test_serial_dispatch_without_terminal(tmp_path, monkeypatch, enrolled, stop):
    value, digest = enrolled
    path = tmp_path/policy.POLICY
    folder = tmp_path/value["private_output"]
    claims, opened, dispatched, released = [], [], [], []

    def clock(scope):
        if stop == "before_connect":
            path.rename(path.with_suffix(".disabled"))
        start = scope["issued_monotonic_ns"]
        utc = datetime.fromisoformat(scope["issued_at"]) + timedelta(seconds=8)
        return dict(scope_sha256=canonical_hash(scope), before_ns=start, after_ns=start+8_000_000_000,
                    raw_utc=utc.isoformat())

    def forward(*args, **kwargs):
        opened.append(1)
        return SimpleNamespace(poll=lambda: None)

    def execute(*, root, grant_bytes, confirmation_witness, protocol):
        grant = json.loads(grant_bytes)
        member = select(value, grant["run_id"])
        pilot_host.require_active_member(root, member, (root/protocol.manifest).read_bytes(),
                                         grant, confirmation_witness, protocol=protocol)
        require_user_confirmation_witness(confirmation_witness, scope_hash=receipt_scope(grant),
                                          now=datetime.fromisoformat(grant["issued_at"]))
        dispatched.append(member["slot"])
        if stop == "after_first":
            path.rename(path.with_suffix(".disabled"))

    monkeypatch.setattr(pilot_host, "prepare", lambda *a, **kw: (value, [], HEAD, digest))
    monkeypatch.setattr(pilot_host, "terminal_confirmation", lambda *a: pytest.fail("terminal"))
    monkeypatch.setattr(pilot_host, "_open_local_ledger",
                        lambda: SimpleNamespace(claim_record=lambda k, v: claims.append(k)))
    monkeypatch.setattr(pilot_clock, "observe_clock", clock)
    monkeypatch.setattr(pilot_host, "subprocess", SimpleNamespace(Popen=forward, DEVNULL=-1))
    monkeypatch.setattr(pilot_host, "_owned", lambda *a: dict(owned=True))
    monkeypatch.setattr(pilot_host, "validate_process", lambda record, **kw: record)
    monkeypatch.setattr(pilot_host, "_release", lambda *a: released.append(1))
    monkeypatch.setattr(pilot_host, "execute_live", execute)
    monkeypatch.setattr(pilot_host, "audit_member", lambda root, batch, spec, scope, **kw: example(spec))
    mask = os.umask(0o077)
    try:
        if stop == "none":
            assert pilot_host.run(tmp_path, protocol=D13C)["audited"] == 20
            assert dispatched == list(range(1, 21))
            with pytest.raises(FileExistsError):
                pilot_host.run(tmp_path, protocol=D13C)
        else:
            with pytest.raises(LiveAdmissionDenied, match="revoked"):
                pilot_host.run(tmp_path, protocol=D13C)
            assert read(folder/"stopped.json")["retry_allowed"] is False
            assert dispatched == ([] if stop == "before_connect" else [1])
        assert opened == released == ([] if stop == "before_connect" else [1])
        assert len(claims) == len(set(claims)) == 3
        verify_scope(value, D13C, read(folder/"scope.json"), digest)
    finally:
        os.umask(mask)


def test_sdk_remains_fixture_only(tmp_path, monkeypatch, jobs, enrolled):
    value, _ = enrolled
    member = select(value, value["roster"][0]["run_id"])
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *a, **kw: member)
    fake = fixtures.FakeCPU
    monkeypatch.setattr(fixtures, "FakeCPU", lambda jobs: fake(jobs, count=lambda _wire: 6656))
    folder, _, _ = run_fixture(tmp_path, monkeypatch, jobs, "full", protocol=D13C, candidate_factory=candidate)
    assert not audit_run(folder, expected_protocol=D13C)["real_gate_pass"]
    assert read(folder/"parent_receipt.json")["evidence_role"] == ROLE
    assert read(folder/"accounting.json")["real_qwen_calls"] == 0
