"""Offline-only standing authority, conservative budgets and version downgrade."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from test_frozen_batch_admission import ctx, bindings, prerequisites, finished_rows
from risk_agent.intervention import frozen_batch_admission as batch
from risk_agent.intervention import standing_preflight as preflight
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.live_pilot_admission import require_b1_production_session
from risk_agent.intervention.standing_authorization import (
    DurableQuota, REFERENCE, cumulative_ceilings, load_standing_grant,
)
from live_gate_helpers import ROOT, no_live_network


def test_exact_cumulative_budgets():
    caps = cumulative_ceilings(ROOT, approval_reference=REFERENCE)
    source = caps['source_and_continue']; b2 = caps['b2']
    assert source == dict(maximum_model_requests=480, maximum_joint_tokens=2400000,
        maximum_completion_tokens=491520, maximum_tool_calls=576, maximum_wall_seconds=43200)
    assert source['maximum_model_requests'] + b2['maximum_model_requests'] == 723
    assert source['maximum_joint_tokens'] + b2['maximum_joint_tokens'] == 3699770
    assert source['maximum_wall_seconds'] + b2['maximum_wall_seconds'] == pytest.approx(67455.12668404577)


def test_standing_reference_not_implicit():
    with pytest.raises(LiveAdmissionDenied): load_standing_grant(ROOT, approval_reference='')


def test_quota_persists_reservation_replay_and_unknown_charge(tmp_path):
    path = tmp_path / 'quota.json'
    quota = DurableQuota(path, limits={'calls': 10, 'tokens': 100}, scope='offline')
    quota.reserve('cp1', {'calls': 8, 'tokens': 80})
    second = DurableQuota(path, limits={'calls': 10, 'tokens': 100}, scope='offline')
    with pytest.raises(LiveAdmissionDenied): second.reserve('cp1', {'calls': 1, 'tokens': 1})
    with pytest.raises(LiveAdmissionDenied): second.reserve('cp2', {'calls': 3, 'tokens': 10})
    quota.settle('cp1', {'calls': 2, 'tokens': 20})
    second.reserve('cp2', {'calls': 8, 'tokens': 80})
    with pytest.raises(LiveAdmissionDenied): quota.settle('cp1', {'calls': 1, 'tokens': 1})
    assert len(second.receipt()['claims']) == 2


@pytest.mark.parametrize('bad', [float('nan'), float('inf'), -1, True, '1'])
def test_quota_refuses_invalid_numbers(tmp_path, bad):
    quota = DurableQuota(tmp_path/'q.json', limits={'calls': 2}, scope='offline')
    with pytest.raises(LiveAdmissionDenied): quota.reserve('x', {'calls': bad})
    quota.reserve('x', {'calls': 2})
    with pytest.raises(LiveAdmissionDenied): quota.settle('x', {'calls': bad})


def test_quota_stop_and_changed_scope_fail_closed(tmp_path):
    path = tmp_path/'q.json'
    quota = DurableQuota(path, limits={'calls': 62}, scope='offline')
    quota.reserve('first', {'calls': 1}); quota.stop()
    with pytest.raises(LiveAdmissionDenied): quota.reserve('second', {'calls': 1})
    with pytest.raises(LiveAdmissionDenied): DurableQuota(path, limits={'calls': 63}, scope='offline')
    with pytest.raises(LiveAdmissionDenied): DurableQuota(path, limits={'calls': 62}, scope='other')


def test_62_attempts_maximum_across_restart(tmp_path):
    path = tmp_path/'q.json'
    for i in range(62):
        DurableQuota(path, limits={'ssh': 62, 'get': 62}, scope='offline').reserve(str(i), {'ssh':1,'get':1})
    with pytest.raises(LiveAdmissionDenied):
        DurableQuota(path, limits={'ssh':62,'get':62}, scope='offline').reserve('63', {'ssh':1,'get':0})


def test_unknown_batch_explicit_sealed_policy_and_original_guard(ctx):
    proof = batch.make_batch_approval(root=ROOT, bindings=ctx.bindings, settings=ctx.settings,
        approval_reference=REFERENCE, run_id='offline_standing', limits=ctx.caps,
        confirm_b2=True, allow_unknown_engineering=True)
    b = batch.open_batch_user_session(root=ROOT, bindings=ctx.bindings, settings=ctx.settings,
        approval=proof, approval_reference=REFERENCE, run_id='offline_standing')
    assert b.allows_unknown_engineering
    evidence = prerequisites(ctx, allow_unknown=True, vllm_version='UNKNOWN', vllm_version_status='UNKNOWN',
        engineering_pilot_only=True, research_dataset_eligible=False,
        vllm_version_audit=dict(status='UNKNOWN', version='UNKNOWN', reason='METADATA_MATCH_COUNT_NOT_ONE', match_count=2))
    session, server_evidence, verifier = b.open_checkpoint('pilot_day4_01', **evidence)
    require_b1_production_session(session, server_evidence, verifier)
    verifier.allow_unknown_vllm_version = False
    with pytest.raises(LiveAdmissionDenied): require_b1_production_session(session, server_evidence, verifier)
    verifier.allow_unknown_vllm_version = True
    b.finish_checkpoint(session, finished_rows(ctx,session)); b.close()
    assert b.receipt()['research_dataset_eligible'] is False


def test_unknown_extension_requires_this_exact_standing_approval(ctx):
    with pytest.raises(LiveAdmissionDenied):
        batch.make_batch_approval(root=ROOT, bindings=ctx.bindings, settings=ctx.settings,
            approval_reference='unapproved', run_id='offline', limits=ctx.caps,
            confirm_b2=True, allow_unknown_engineering=True)


def manager(ctx):
    ctx.monkeypatch.setattr(preflight, 'require_clean_worktree', lambda root:None)
    return preflight.StandingPreflight(root=ROOT, output=ctx.tmp/'preflight', settings=ctx.settings,
        bindings=ctx.bindings, approval_reference=REFERENCE)


def test_scheduled_cache_refresh_no_unnecessary_GET(ctx):
    m = manager(ctx)
    counts = {'ssh':0, 'get':0}
    def ssh(worker):
        counts['ssh'] += 1
        return {'metadata': {'observed_at':datetime.now(timezone.utc).isoformat()}, 'server_evidence':b'offline'}
    def get(worker):
        counts['get'] += 1
        return {'b0': {'completed_at':datetime.now(timezone.utc).isoformat()}, 'b0_bytes':b'offline'}
    ctx.monkeypatch.setattr(m, '_ssh', ssh);ctx.monkeypatch.setattr(m, '_get', get)
    m.ensure('worker-0');m.ensure('worker-0');assert counts == {'ssh':1,'get':1}
    m.cache['worker-0']['metadata']['observed_at']=(datetime.now(timezone.utc)-timedelta(seconds=601)).isoformat()
    m.ensure('worker-0', required_seconds=2694.978);assert counts == {'ssh':2,'get':1}
    m.ensure('worker-1');assert counts == {'ssh':3,'get':2}


def test_preflight_failure_durably_stops_without_retry(ctx):
    m = manager(ctx)
    def fail(worker):
        m._next('ssh',worker)
        raise LiveAdmissionDenied('offline_connection_failure')
    ctx.monkeypatch.setattr(m, '_ssh', fail)
    with pytest.raises(LiveAdmissionDenied): m.ensure('worker-0')
    assert m.quota.receipt()['stopped']
    with pytest.raises(LiveAdmissionDenied): m.ensure('worker-0')
    assert len(m.quota.receipt()['claims'])==1


def test_proxy_receipt_missing_never_touches_other_processes():
    assert preflight.StandingPreflight._release_proxy(b'no receipt') == {
        'released':False,'reason':'owned_proxy_receipt_missing','other_processes_touched':False}


def test_real_ssh_path_with_fake_process_preserves_byte_receipt(ctx):
    m = manager(ctx)
    proof = json.loads(prerequisites(ctx, ctx.bindings[1])['server_evidence'])
    raw = proof['raw_metadata_utf8'].encode()
    calls = []
    class FakeProcess:
        pid = 987654
        returncode = 0
        def communicate(self, *, input=None, timeout=None):
            assert input == (ROOT/'scripts/collect_worker1_identity.py').read_bytes()
            assert timeout == 120
            return raw, b'offline proxy receipt'
        def poll(self): return 0
    def popen(command, **kwargs):
        calls.append(command)
        Path(command[command.index('-E')+1]).write_text('Authenticated using "publickey".\nExit status 0\n')
        assert command[-1] == 'python3 - --worker-id worker-0 --engineering-pilot'
        assert all(x not in command for x in ('-L','-R','-D','-N'))
        return FakeProcess()
    ctx.monkeypatch.setattr(preflight.subprocess, 'Popen', popen)
    ctx.monkeypatch.setattr(m, '_release_proxy', lambda stderr: {'released':True,'offline_fixture':True})
    evidence = m._ssh('worker-0')
    assert len(calls) == 1
    assert json.loads(evidence['server_evidence'])['raw_metadata_utf8'].encode() == raw
    assert m.quota.receipt()['claims']['000_worker-0_ssh']['reserved'] == {'ssh':1,'get':0}
    from test_frozen_batch_launch import verify_manifests
    assert verify_manifests(ctx.tmp/'preflight') >= 5


def test_preflight_nonce_not_renewed_by_new_directory(ctx):
    manager(ctx)
    ctx.monkeypatch.setattr(preflight, 'require_clean_worktree', lambda root:None)
    with pytest.raises(LiveAdmissionDenied):
        preflight.StandingPreflight(root=ROOT, output=ctx.tmp/'other_preflight', settings=ctx.settings,
            bindings=ctx.bindings, approval_reference=REFERENCE)


def test_all_exact_frozen_CP_validity_reservations_are_supported(ctx):
    m = manager(ctx)
    ctx.monkeypatch.setattr(m, '_ssh', lambda worker: {
        'metadata': {'observed_at':datetime.now(timezone.utc).isoformat()}, 'server_evidence':b'offline'})
    ctx.monkeypatch.setattr(m, '_get', lambda worker: {
        'b0': {'completed_at':datetime.now(timezone.utc).isoformat()}, 'b0_bytes':b'offline'})
    assert ctx.contracts[1]['limits']['maximum_wall_time'] > 2695
    for binding, contract in zip(ctx.bindings,ctx.contracts):
        assert m(binding,contract) == {'b0_receipt':b'offline','server_evidence':b'offline'}


@pytest.mark.parametrize('bad',[3600, float('nan'), float('inf'), True, -1])
def test_invalid_validity_cannot_reach_network(ctx,bad):
    m = manager(ctx)
    ctx.monkeypatch.setattr(m,'_ssh',lambda worker: pytest.fail('network boundary reached'))
    with pytest.raises(LiveAdmissionDenied): m.ensure('worker-0',required_seconds=bad)


def test_whole_batch_with_scheduled_checks_uses_original_production_entry(ctx):
    from test_frozen_batch_launch import transports
    from risk_agent.intervention.frozen_batch_launch import execute_frozen_batch
    m = manager(ctx)
    def evidence(worker):
        binding = next(b for b in ctx.bindings if b.record['worker_id']==worker)
        p = prerequisites(ctx,binding)
        return {'metadata':json.loads(p['server_evidence'])['metadata'], 'server_evidence':p['server_evidence']}
    def b0(worker):
        binding = next(b for b in ctx.bindings if b.record['worker_id']==worker)
        raw = prerequisites(ctx,binding)['b0_receipt']
        return {'b0':json.loads(raw),'b0_bytes':raw}
    ctx.monkeypatch.setattr(m,'_ssh',evidence);ctx.monkeypatch.setattr(m,'_get',b0)
    proof = batch.make_batch_approval(root=ROOT,bindings=ctx.bindings,settings=ctx.settings,
        approval_reference=REFERENCE,run_id='offline_scheduled_batch',limits=ctx.caps,
        confirm_b2=True,allow_unknown_engineering=True)
    result = execute_frozen_batch(root=ROOT,bindings=ctx.bindings,settings=ctx.settings,approval=proof,
        approval_reference=REFERENCE,run_id='offline_scheduled_batch',prerequisites=m,
        output=ctx.tmp/'scheduled_batch',_offline_transports=transports(ctx))
    assert result['status']=='ENGINEERING_COMPLETED',result['stop_detail']
    assert result['batch']['completed_CP_count']==12 and len(result['branches'])==27
    assert result['real_model_requests']==0
