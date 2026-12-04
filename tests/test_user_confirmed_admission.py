"""All receipts in this module are synthetic offline fixtures, never live evidence."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import pytest

from live_gate_helpers import ROOT, no_live_network
from test_live_experiment_launch import metadata
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention import user_confirmed_admission as user
from risk_agent.intervention.b0_operator_admission import open_b0_user_session, consume_b0_send_permit
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.live_preflight import admission_expectations, tls_metadata
from risk_agent.intervention.live_pilot_admission import open_b1_user_session, require_b1_production_session
from risk_agent.intervention.server_identity_attestation import TrustedServerIdentityVerifier
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from risk_agent.intervention.trusted_operator_verifier import canonical_bytes, decode_signed_approval


@pytest.fixture(scope='module')
def binding(tmp_path_factory):
    return load_pilot_bindings(ROOT, tmp_path_factory.mktemp('user_binding')/'tasks')[0]


@pytest.fixture
def setup(tmp_path, monkeypatch, binding):
    # Keep synthetic approvals, receipts and Session UTC on the same clock.
    # Host clock corrections are unrelated to the admission logic under test.
    import sys
    from risk_agent.intervention import live_gate_authorization
    fixed=datetime.now(timezone.utc)
    class FixedUTC(datetime):
        @classmethod
        def now(cls,tz=None):return fixed.astimezone(tz) if tz else fixed.replace(tzinfo=None)
    monkeypatch.setattr(sys.modules[__name__],'datetime',FixedUTC)
    monkeypatch.setattr(user,'datetime',FixedUTC)
    monkeypatch.setattr(live_gate_authorization,'datetime',FixedUTC)
    monkeypatch.setattr(user, 'state_directory', lambda: tmp_path/'user_state')
    monkeypatch.setattr(user, 'require_clean_worktree', lambda root: None)
    settings = RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')
    return binding, settings


def envelope(setup, reference='offline_explicit_B0_fixture', **kwargs):
    b, s = setup
    return user.make_user_envelope(root=ROOT, binding=b, settings=s, scope='GATE_B0_MODELS_PREFLIGHT',
        approval_reference=reference, **kwargs)


def session(setup, e, reference='offline_explicit_B0_fixture'):
    b, s = setup
    return open_b0_user_session(root=ROOT, binding=b, settings=s, envelope=e, approval_reference=reference)


def server_record(setup, **audit_changes):
    b, settings = setup
    m = metadata()
    m['ca_sha256'] = tls_metadata(settings)[0]['ca_sha256']
    m['observed_at'] = (datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
    raw = canonical_bytes(m)
    audit = dict(evidence_role='live_read_only_ssh_collection', ssh_exit_code=0, ssh_attempts=1,
        remote_commands=1, tunnels_created=0, batch_mode=True, strict_host_key_checking=True,
        clear_all_forwardings=True, user_approval_reference='OFFLINE_SSH_FIXTURE',
        stdout_sha256=hashlib.sha256(raw).hexdigest())
    audit.update(audit_changes)
    return user.make_user_server_evidence(root=ROOT, settings=settings, raw_metadata=raw, ssh_audit=audit)


def b0_receipt(setup):
    b, s = setup
    expected = admission_expectations(ROOT, b, s)
    return canonical_bytes(dict(evidence_role='live_b0_preflight', status='PASS',
        completed_at=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),
        **{k: expected[k] for k in ('repository_commit', 'pilot_manifest_sha256', 'endpoint', 'worker_id')},
        result=dict(http_status=200, TLS_verified=True, client_closed=True, models_get_count=1,
            model_generations=0, model_ids=[expected['model_id']]),
        session=dict(failed=False, network_requests=1, model_requests=0, prompt_tokens=0, completion_tokens=0)))


def b1_envelope(setup, b0, server, **budget_changes):
    b, s = setup
    caps = user.source_pilot_ceilings(b)
    budget = {**caps, 'maximum_branch_count':3, 'maximum_network_requests':27}
    budget.update(budget_changes)
    p = dict(b0_receipt_sha256=hashlib.sha256(b0).hexdigest(),
        server_attestation_sha256=hashlib.sha256(server).hexdigest(), maximum_total_tokens=budget['maximum_total_tokens'])
    return user.make_user_envelope(root=ROOT, binding=b, settings=s, scope='GATE_B1_SINGLE_CHECKPOINT',
        approval_reference='OFFLINE_B1_FIXTURE', budget=budget, prerequisites=p)


def open_b1(setup, e, b0, server):
    b, s = setup
    return open_b1_user_session(root=ROOT, binding=b, settings=s, envelope=e,
        approval_reference='OFFLINE_B1_FIXTURE', b0_receipt=b0, server_evidence=server)


def test_explicit_user_B0_needs_no_operator_files_and_only_one_send(setup):
    s = session(setup, envelope(setup))
    assert s.authorization.maximum_network_requests == 1
    assert s.authorization.maximum_model_requests == 0
    consume_b0_send_permit(s)
    with pytest.raises(LiveAdmissionDenied):
        consume_b0_send_permit(s)
    s.close()


def test_no_approval_reference_no_envelope_or_local_installation(setup):
    with pytest.raises(LiveAdmissionDenied):
        envelope(setup, reference='')
    assert not user.state_directory().exists()


def test_same_approval_reference_cannot_retry_with_new_dates_or_after_restart(setup):
    first = envelope(setup)
    session(setup, first).close()
    second = envelope(setup)
    assert first.authorization.authorization_nonce == second.authorization.authorization_nonce
    with pytest.raises(LiveAdmissionDenied):
        session(setup, second)


@pytest.mark.parametrize('name,value', [('approval_mode','operator'), ('approval_reference','another approval'),
    ('policy_change',''), ('maximum_total_tokens',1)])
def test_confirmation_cannot_change_mode_reference_or_scope(setup, name, value):
    e = envelope(setup)
    d = json.loads(e.proof); d[name] = value
    with pytest.raises(LiveAdmissionDenied):
        session(setup, decode_signed_approval(canonical_bytes(d)))


@pytest.mark.parametrize('field,value', [('maximum_wall_time',31), ('repository_commit','a'*40),
    ('checkpoint_ids',['unapproved-checkpoint']), ('worker_id','worker-0')])
def test_modified_user_scope_or_budget_rejected(setup, field, value):
    e = envelope(setup)
    d = json.loads(e.proof); d['authorization_payload'][field] = value
    with pytest.raises(LiveAdmissionDenied):
        session(setup, decode_signed_approval(canonical_bytes(d)))


@pytest.mark.parametrize('damage', ['missing_database','missing_marker','dropped_claims','unsafe_permissions','symlink'])
def test_missing_or_damaged_local_ledger_is_never_reinitialized(setup, damage):
    session(setup, envelope(setup)).close()
    directory = user.state_directory(); db = directory/'nonces.sqlite3'
    if damage=='missing_database': db.unlink()
    elif damage=='missing_marker': (directory/'storage_identity.json').unlink()
    elif damage=='unsafe_permissions': db.chmod(0o666)
    elif damage=='symlink':
        db.rename(directory/'original.sqlite3'); db.symlink_to(directory/'original.sqlite3')
    else:
        import sqlite3
        with sqlite3.connect(db) as connection: connection.execute('DROP TABLE claims')
    with pytest.raises((LiveAdmissionDenied, FileNotFoundError)):
        session(setup, envelope(setup, reference='offline_second_B0_fixture'), reference='offline_second_B0_fixture')
    if damage=='missing_database': assert not db.exists()


@pytest.mark.parametrize('change', [{'ssh_exit_code':1}, {'ssh_attempts':2}, {'remote_commands':2},
    {'tunnels_created':1}, {'strict_host_key_checking':False}, {'batch_mode':False},
    {'clear_all_forwardings':False}, {'evidence_role':'offline_fixture'}, {'stdout_sha256':'a'*64}])
def test_unsigned_identity_still_requires_successful_strict_single_SSH_evidence(setup, change):
    with pytest.raises(LiveAdmissionDenied):
        server_record(setup, **change)


def test_local_identity_is_not_reported_as_independent_operator_evidence(setup):
    raw = server_record(setup)
    b, s = setup
    e = user.decode_user_server_evidence(raw)
    assert e.evidence_source=='USER_REVIEWED_STRICT_SSH_NOT_INDEPENDENTLY_SIGNED'
    assert user.UserReviewedSSHIdentityVerifier(ROOT,s,'worker-1').verify(e)
    with pytest.raises(LiveAdmissionDenied):
        TrustedServerIdentityVerifier(ROOT,s,'worker-1').verify(e)


def test_B1_seal_requires_real_prerequisite_binding_and_order(setup):
    b0, raw = b0_receipt(setup), server_record(setup)
    e = b1_envelope(setup,b0,raw)
    s = open_b1(setup,e,b0,raw)
    b, settings = setup
    identity = user.decode_user_server_evidence(raw)
    verifier = user.UserReviewedSSHIdentityVerifier(ROOT,settings,'worker-1')
    with pytest.raises(LiveAdmissionDenied):
        require_b1_production_session(s,identity,verifier,claim_action='RETRY')
    for action in ('CONTINUE','REPLAN','RETRY'):
        require_b1_production_session(s,identity,verifier,claim_action=action)
    with pytest.raises(LiveAdmissionDenied):
        require_b1_production_session(s,identity,verifier,claim_action='CONTINUE')
    assert s.maximum_total_tokens==144849


@pytest.mark.parametrize('change', [{'maximum_total_tokens':144850}, {'maximum_model_requests':28,'maximum_network_requests':28},
    {'maximum_wall_time':2700}, {'maximum_completion_tokens':27649}])
def test_unsigned_B1_cannot_exceed_source_caps(setup, change):
    b0, raw = b0_receipt(setup), server_record(setup)
    with pytest.raises(LiveAdmissionDenied):
        open_b1(setup,b1_envelope(setup,b0,raw,**change),b0,raw)


def test_B1_cannot_use_mock_B0_TLS_result(setup):
    b0 = json.loads(b0_receipt(setup)); b0['result']['TLS_verified']=False
    b0=canonical_bytes(b0); raw=server_record(setup)
    with pytest.raises(LiveAdmissionDenied):
        open_b1(setup,b1_envelope(setup,b0,raw),b0,raw)


def test_B1_cannot_substitute_receipt_after_approval(setup):
    b0, raw = b0_receipt(setup), server_record(setup)
    e = b1_envelope(setup,b0,raw)
    d=json.loads(b0);d['extra']='altered after approval'
    with pytest.raises(LiveAdmissionDenied):
        open_b1(setup,e,canonical_bytes(d),raw)


def test_local_confirmation_does_not_bypass_clean_reviewed_commit(setup, monkeypatch):
    def deny(root): raise LiveAdmissionDenied('dirty_commit')
    monkeypatch.setattr(user,'require_clean_worktree',deny)
    with pytest.raises(LiveAdmissionDenied):
        session(setup,envelope(setup))


def test_freshness_and_B0_status_are_still_required(setup):
    b0, raw = b0_receipt(setup), server_record(setup)
    failed=json.loads(b0); failed['status']='BLOCKED'; failed=canonical_bytes(failed)
    with pytest.raises(LiveAdmissionDenied, match='B0_PASS'):
        open_b1(setup,b1_envelope(setup,failed,raw),failed,raw)
    d=json.loads(raw)
    d['metadata']['observed_at']=(datetime.now(timezone.utc)-timedelta(seconds=601)).isoformat()
    raw_metadata=canonical_bytes(d['metadata']); audit=d['ssh_audit']
    audit['stdout_sha256']=hashlib.sha256(raw_metadata).hexdigest()
    stale=user.make_user_server_evidence(root=ROOT,settings=setup[1],raw_metadata=raw_metadata,ssh_audit=audit)
    with pytest.raises(LiveAdmissionDenied, match='fresh_server_identity'):
        open_b1(setup,b1_envelope(setup,b0,stale),b0,stale)


def test_user_B1_full_engine_three_branches_stays_explicitly_offline(setup, tmp_path, monkeypatch):
    from risk_agent.intervention import live_experiment_launch as launch
    from risk_agent.intervention.live_production_adapter import LiveProductionAdapter
    from risk_agent.intervention.pilot_mock_provider import PublicPilotMockProvider
    from production_adapter_helpers import local_binding
    import httpx2
    binding=local_binding(tmp_path,setup[0]); pair=(binding,setup[1])
    b0, raw = b0_receipt(pair), server_record(pair)
    e=b1_envelope(pair,b0,raw)
    def adapter(**kwargs):
        return LiveProductionAdapter(**kwargs,transport=httpx2.MockTransport(PublicPilotMockProvider()))
    monkeypatch.setattr(launch,'LiveProductionAdapter',adapter)
    out=tmp_path/'full_engine';out.mkdir()
    result=launch.execute_b1(root=ROOT,binding=binding,settings=setup[1],approval=e.proof,
        b0_attestation=b0,server_attestation=raw,output=out,approval_reference='OFFLINE_B1_FIXTURE',approval_mode='user-confirmed')
    assert len(result['branches'])==3 and result['stop_reason'] is None
    assert result['approval_mode']=='user-confirmed' and result['independent_signature_required'] is False
    assert result['evidence_role']=='offline_or_admission_failure_not_formal'
    assert not (out/'b2_execution_plan.json').exists()
    assert all(row['source_unchanged'] and row['client_closed'] and row['y']==1 for row in result['branches'])
    assert result['branches'][2]['controller_retry_count']==1


def test_cli_continuation_or_skip_alone_cannot_start_B0_or_B1():
    import subprocess
    import sys
    for mode in ('b0','b1'):
        p=subprocess.run([sys.executable,str(ROOT/'scripts/run_live_pilot.py'),'--mode',mode,
            '--approval-mode','user-confirmed','--output','unused-output-never-created'],capture_output=True,text=True)
        assert p.returncode==2 and 'Separate explicit' in p.stderr
        assert not Path('unused-output-never-created').exists()
