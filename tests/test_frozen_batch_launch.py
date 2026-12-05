"""Fake SDK + real existing local Agent engine; never a live B2 experiment."""
import collections
import hashlib
import json
from pathlib import Path
import runpy,sys
import os

import httpx2
import pytest

from live_gate_helpers import ROOT,no_live_network
from test_frozen_batch_admission import ctx,bindings,approval,prerequisites
from risk_agent.intervention.frozen_batch_launch import execute_frozen_batch
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.pilot_mock_provider import PublicPilotMockProvider


@pytest.fixture(autouse=True)
def preserve_cli_process_umask():
    # runpy runs CLI main() in pytest's process; a real CLI child cannot change
    # its parent's mask. Preserve it even when legacy argparse exits early.
    original=os.umask(0o077)
    os.umask(original)
    try:yield
    finally:os.umask(original)


def transports(ctx,handlers=None):
    result={}
    for b,c in zip(ctx.bindings,ctx.contracts):
        for action in c['actions']:
            key=(b.record['pilot_candidate_id'],action)
            handler=(handlers or {}).get(key,PublicPilotMockProvider())
            result[key]=httpx2.MockTransport(handler)
    return result


def execute(ctx,handlers=None,**changes):
    supplied={b.record['pilot_candidate_id']:prerequisites(ctx,b) for b in ctx.bindings}
    options=dict(root=ROOT,bindings=ctx.bindings,settings=ctx.settings,approval=approval(ctx),
        approval_reference='OFFLINE_B2_FIXTURE_ONLY',run_id='offline_batch_fixture',prerequisites=supplied,
        output=ctx.tmp/'fake_batch',_offline_transports=transports(ctx,handlers))
    options.update(changes)
    return execute_frozen_batch(**options)


def verify_manifests(directory):
    count=0
    for path in directory.rglob('artifact_manifest.json'):
        for name,row in json.loads(path.read_text()).items():
            target=path.parent/name
            assert target.stat().st_size==row['size_bytes']
            assert hashlib.sha256(target.read_bytes()).hexdigest()==row['sha256']
            count+=1
    return count


def test_all_12_CP_27_branches_use_production_admission_and_original_engine(ctx):
    report=execute(ctx)
    assert report['status']=='ENGINEERING_COMPLETED',report.get('stop_detail')
    assert report['evidence_role']=='offline_fixture_not_formal'
    assert report['B2_executed'] is False and report['real_model_requests']==0
    assert len(report['branches'])==27 and len(report['not_applicable'])==9
    assert collections.Counter(r['worker_id'] for r in report['branches'])=={'worker-0':12,'worker-1':15}
    assert collections.Counter(r['action'] for r in report['branches'])=={'CONTINUE':12,'REPLAN':12,'RETRY':3}
    assert all(r['y'] is None and r['model_requests']==0 for r in report['not_applicable'])
    assert sum(r['controller_retry_count'] for r in report['branches'])==3
    assert all(r['sdk_http_automatic_retries']==0 for r in report['branches'])
    assert report['mock_model_requests']==report['batch']['used']['maximum_model_requests']
    assert report['mock_model_requests']>27
    assert report['batch']['completed_CP_count']==12 and report['batch']['closed'] and not report['batch']['failed']
    assert all(v==0 for v in report['batch']['reserved_unknown_or_active_CP'].values())
    workspaces=[];inodes=[]
    hashes={}
    for r in report['branches']:
        assert r['source_unchanged'] and r['client_closed'] and r['six_hashes_match']
        assert r['cleanup_errors']==[] and r['transport_mode']=='MockTransport'
        raw=json.loads((Path(r['directory'])/'result.json').read_text())
        if r['candidate_id'] in hashes:assert hashes[r['candidate_id']]==raw['initial_hashes']
        hashes[r['candidate_id']]=raw['initial_hashes']
        workspaces.append(raw['workspace']);inodes.append(raw['sqlite_inode'])
        assert raw['initial_budget']['max_tokens']==50000
        assert raw['first_input_contract_verified']
        if r['action']=='CONTINUE':assert r['actual_first_model_input_hash']==r['baseline_next_input_hash']
    assert len(set(workspaces))==27 and len(set(inodes))==27
    assert sum(r['total_tokens'] for r in report['branches'])==report['batch']['used']['maximum_total_tokens']
    assert verify_manifests(ctx.tmp/'fake_batch')>300


def wrong_answer_handler():
    provider=PublicPilotMockProvider()
    def handle(request):
        body=provider(request).json()
        for call in body['choices'][0]['message']['tool_calls']:
            if call['function']['name']=='final_answer':call['function']['arguments']=json.dumps({'answer':{'deliberately_wrong':True}})
        return httpx2.Response(200,json=body)
    return handle


def test_ordinary_task_failure_continues_pairing_and_next_checkpoint(ctx):
    r=execute(ctx,{('pilot_day4_01','CONTINUE'):wrong_answer_handler()})
    assert r['status']=='ENGINEERING_COMPLETED',r['stop_detail']
    assert r['branches'][0]['y']==0
    assert r['paired_outcomes']['pilot_day4_01']=={'REPLAN':'RESCUE','RETRY':'RESCUE'}
    assert r['batch']['completed_CP_count']==12


def test_provider_outage_stops_after_one_attempt_keeps_unknown_usage_null(ctx):
    r=execute(ctx,{('pilot_day4_01','CONTINUE'):lambda request:httpx2.Response(503,json={'error':{'message':'offline unavailable'}})})
    assert r['status']=='BLOCKED_OR_PARTIAL' and r['batch']['failed']
    assert len(r['branches'])==1 and r['branches'][0]['y'] is None
    assert r['branches'][0]['prompt_tokens'] is None and not r['branches'][0]['usage_complete']
    assert r['branches'][0]['model_requests']==1
    assert r['batch']['reserved_unknown_or_active_CP']['maximum_model_requests']==27
    assert r['batch']['active_session']['closed'] and r['automatic_retries']==0
    assert verify_manifests(ctx.tmp/'fake_batch')>1


def test_resource_cleanup_failure_stops_next_action(ctx,monkeypatch):
    from risk_agent.intervention.production_adapter import ResourceLease
    original=ResourceLease.close
    def bad_close(self):
        already=self.closed
        original(self)
        if not already:self.errors.append({'resource':'offline_test_client','error_type':'FixtureCloseFailure'})
    monkeypatch.setattr(ResourceLease,'close',bad_close)
    r=execute(ctx)
    assert r['status']=='BLOCKED_OR_PARTIAL' and len(r['branches'])==1 and r['batch']['failed']
    assert r['branches'][0]['cleanup_errors']
    assert r['branches'][0]['y'] is None


def test_expired_identity_of_worker0_stops_before_its_actions(ctx):
    from datetime import timedelta
    supplied={b.record['pilot_candidate_id']:prerequisites(ctx,b) for b in ctx.bindings}
    supplied['pilot_day4_02']=prerequisites(ctx,ctx.bindings[1],observed_at=(ctx.clock.now-timedelta(seconds=601)).isoformat())
    r=execute(ctx,prerequisites=supplied)
    assert len(r['branches'])==3 and r['batch']['completed_CP_count']==1
    assert r['status']=='BLOCKED_OR_PARTIAL' and r['batch']['failed']
    assert not any(row['worker_id']=='worker-0' for row in r['branches'])


def test_cumulative_spent_plus_next_CP_reservation_stops_before_next_CP(ctx):
    caps=ctx.contracts[0]['limits']['maximum_total_tokens']
    r=execute(ctx,approval=approval(ctx,maximum_total_tokens=caps))
    assert len(r['branches'])==3 and r['batch']['completed_CP_count']==1
    assert r['batch']['used']['maximum_total_tokens']>0
    assert 'cumulative_budget' in r['stop_detail']


def test_no_second_executor_or_shared_transport_injection(ctx):
    t=httpx2.MockTransport(PublicPilotMockProvider())
    shared={key:t for key in transports(ctx)}
    with pytest.raises(LiveAdmissionDenied):execute(ctx,_offline_transports=shared)
    assert not (ctx.tmp/'fake_batch').exists()


def test_existing_output_never_overwritten_on_failure(ctx):
    path=ctx.tmp/'fake_batch';path.mkdir();original=path/'history';original.write_bytes(b'keep')
    with pytest.raises(FileExistsError):execute(ctx)
    assert list(path.iterdir())==[original] and original.read_bytes()==b'keep'


def test_cli_without_B2_confirmation_denies_before_output_or_network(ctx,monkeypatch):
    output=ctx.tmp/'unapproved_cli'
    monkeypatch.setattr(sys,'argv',['run_frozen_pilot_batch.py','--mode','b2','--output',str(output)])
    with pytest.raises(SystemExit) as exc:runpy.run_path(str(ROOT/'scripts/run_frozen_pilot_batch.py'),run_name='__main__')
    assert exc.value.code==2 and not output.exists()
    assert not output.with_name(output.name+'_private_bindings').exists()


def test_default_batch_CLI_plan_has_no_authorization_or_credentials(ctx,monkeypatch):
    from risk_agent.agent.worker_router import RemoteModelSettings
    def deny(*args):raise AssertionError('offline plan cannot read a model credential')
    monkeypatch.setattr(RemoteModelSettings,'resolve_api_key',deny)
    output=ctx.tmp/'offline_cli_plan'
    monkeypatch.setattr(sys,'argv',['run_frozen_pilot_batch.py','--output',str(output)])
    original_mask=os.umask(0o077)
    try:
        with pytest.raises(SystemExit) as exc:runpy.run_path(str(ROOT/'scripts/run_frozen_pilot_batch.py'),run_name='__main__')
        assert exc.value.code==0
    finally:os.umask(original_mask)
    plan=json.loads((output/'batch_plan.json').read_text())
    assert plan['execute'] is False and plan['B0_B1_B2_authorized'] is False
    assert len(plan['contracts'])==12 and plan['real_model_requests']==0
    assert not __import__('risk_agent.intervention.user_confirmed_admission',fromlist=['state_directory']).state_directory().exists()


def test_worker0_CLI_does_not_expand_B1_or_start_unapproved_B0(ctx,monkeypatch):
    for mode in ('b0','b1','plan'):
        output=ctx.tmp/('unapproved_'+mode)
        monkeypatch.setattr(sys,'argv',['run_live_pilot.py','--candidate-id','pilot_day4_02','--mode',mode,'--output',str(output)])
        with pytest.raises(SystemExit) as exc:runpy.run_path(str(ROOT/'scripts/run_live_pilot.py'),run_name='__main__')
        assert exc.value.code==2 and not output.exists()
