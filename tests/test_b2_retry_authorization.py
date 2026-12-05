"""One explicit new B2 attempt; every provider/process here is an offline fake."""
from pathlib import Path
import json

import pytest

from live_gate_helpers import ROOT,no_live_network
from test_frozen_batch_admission import ctx,bindings,prerequisites
from test_frozen_batch_launch import transports,verify_manifests
from risk_agent.intervention import frozen_batch_admission as batch
from risk_agent.intervention import standing_preflight as preflight
from risk_agent.intervention import user_confirmed_admission as user
from risk_agent.intervention.frozen_batch_launch import execute_frozen_batch
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.standing_authorization import (
    REFERENCE,RETRY_REFERENCE,RETRY_CONFIG,load_standing_grant,approved_batch_ceilings,cumulative_ceilings)


def manager(ctx,ref=RETRY_REFERENCE):
    ctx.monkeypatch.setattr(preflight,'require_clean_worktree',lambda root:None)
    return preflight.StandingPreflight(root=ROOT,output=ctx.tmp/ref,settings=ctx.settings,
        bindings=ctx.bindings,approval_reference=ref)


def proof(ctx):
    caps=approved_batch_ceilings(ROOT,RETRY_REFERENCE,ctx.caps)
    return batch.make_batch_approval(root=ROOT,bindings=ctx.bindings,settings=ctx.settings,
        approval_reference=RETRY_REFERENCE,run_id='offline_new_B2',limits=caps,
        confirm_b2=True,allow_unknown_engineering=True)


def test_retry_grant_exact_baseline_manifest_scope_and_finite_budget():
    grant=load_standing_grant(ROOT,approval_reference=RETRY_REFERENCE)
    assert grant['execution_baseline']=='41b646335cb02b7e6de64fa2e85bbd7cb5de0899'
    assert grant['pilot_manifest_sha256']=='de5acfa60be5c660cf693b3aa1f047fc6bb3f26fd8d55858484fa720dd15cad5'
    assert grant['preflight']['maximum_ssh_attempts']==12
    assert grant['preflight']['maximum_models_gets']==12
    assert grant['maximum_provider_wall_seconds']==24255.126684
    assert grant['source_expansion_authorized'] is False
    with pytest.raises(LiveAdmissionDenied):cumulative_ceilings(ROOT,approval_reference=RETRY_REFERENCE)


def test_frozen_provider_cap_not_rounded_up_for_new_approval(ctx):
    with pytest.raises(LiveAdmissionDenied,match='budget_exceeds'):
        batch.make_batch_approval(root=ROOT,bindings=ctx.bindings,settings=ctx.settings,
            approval_reference=RETRY_REFERENCE,run_id='offline_new_B2',limits=ctx.caps,confirm_b2=True,
            allow_unknown_engineering=True)
    document=json.loads(proof(ctx).proof)
    assert document['limits']['maximum_compute_or_cost_budget']==24255.126684
    assert document['limits']['maximum_model_requests']==243
    assert document['limits']['maximum_total_tokens']==1299770
    assert document['limits']['maximum_tool_calls']==297


@pytest.mark.parametrize('kind',['ssh','get'])
def test_new_approval_limits_12_and_blocks_13_before_any_operation(ctx,kind):
    m=manager(ctx)
    for _ in range(12):m._next(kind,'worker-0')
    with pytest.raises(LiveAdmissionDenied):m._next(kind,'worker-0')
    assert len(m.quota.receipt()['claims'])==12
    assert m.quota.receipt()['scope']==RETRY_REFERENCE+':preflight'


def test_new_reference_does_not_reset_or_replay_previous_grant(ctx):
    old=manager(ctx,REFERENCE);old.quota.stop()
    current=manager(ctx)
    assert current.quota.receipt()['limits']=={'ssh':12,'get':12}
    assert old.quota.receipt()['stopped']
    with pytest.raises(LiveAdmissionDenied):manager(ctx)
    with pytest.raises(LiveAdmissionDenied):manager(ctx,REFERENCE)


@pytest.mark.parametrize('key,value',[('maximum_model_requests',244),('maximum_joint_tokens',1299771),
    ('source_expansion_authorized',True),('research_dataset_eligible',True),('execution_baseline','a'*40)])
def test_new_grant_cannot_be_widened_or_promoted(monkeypatch,key,value):
    import yaml
    original=Path.read_bytes
    def read(path):
        raw=original(path)
        if path==ROOT/RETRY_CONFIG:
            document=yaml.safe_load(raw);document[key]=value;return yaml.safe_dump(document).encode()
        return raw
    monkeypatch.setattr(Path,'read_bytes',read)
    with pytest.raises(LiveAdmissionDenied):load_standing_grant(ROOT,approval_reference=RETRY_REFERENCE)


def test_new_parent_single_use_and_scope_stays_full_12(ctx):
    approval=proof(ctx)
    first=batch.open_batch_user_session(root=ROOT,bindings=ctx.bindings,settings=ctx.settings,
        approval=approval,approval_reference=RETRY_REFERENCE,run_id='offline_new_B2')
    assert len(first.document['contracts'])==12
    first.close()
    with pytest.raises(LiveAdmissionDenied):
        batch.open_batch_user_session(root=ROOT,bindings=ctx.bindings,settings=ctx.settings,
            approval=proof(ctx),approval_reference=RETRY_REFERENCE,run_id='offline_new_B2')


def test_full_12_CP_27_actions_use_new_grant_existing_production_entry_and_two_workers(ctx):
    m=manager(ctx)
    def ssh(worker):
        m._next('ssh',worker)
        b=next(b for b in ctx.bindings if b.record['worker_id']==worker)
        p=prerequisites(ctx,b)
        return {'metadata':json.loads(p['server_evidence'])['metadata'],'server_evidence':p['server_evidence']}
    def get(worker):
        m._next('get',worker)
        b=next(b for b in ctx.bindings if b.record['worker_id']==worker)
        raw=prerequisites(ctx,b)['b0_receipt']
        return {'b0':json.loads(raw),'b0_bytes':raw}
    ctx.monkeypatch.setattr(m,'_ssh',ssh);ctx.monkeypatch.setattr(m,'_get',get)
    result=execute_frozen_batch(root=ROOT,bindings=ctx.bindings,settings=ctx.settings,approval=proof(ctx),
        approval_reference=RETRY_REFERENCE,run_id='offline_new_B2',prerequisites=m,
        output=ctx.tmp/'new_fake_batch',_offline_transports=transports(ctx))
    assert result['status']=='ENGINEERING_COMPLETED',result['stop_detail']
    assert result['batch']['completed_CP_count']==12
    assert len(result['branches'])==27 and len(result['not_applicable'])==9
    assert all(r['client_closed'] and r['six_hashes_match'] and r['source_unchanged'] for r in result['branches'])
    assert result['real_model_requests']==0
    assert result['research_dataset_eligible'] is False
    assert len(m.quota.receipt()['claims'])==4
    assert verify_manifests(ctx.tmp/'new_fake_batch')>300
