from __future__ import annotations

from dataclasses import replace
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import socket
import time

import certifi
import pytest

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.collection.exploratory_admission import open_expansion_batch
from risk_agent.collection.exploratory_collection import ExploratoryCollector
from risk_agent.collection.exploratory_contract import load_contract, MANIFEST, sha
from risk_agent.collection.exploratory_fixture import PublicTrajectoryFixture
from risk_agent.collection.exploratory_sampling import PublicBoundary, PublicDecisionSampler
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied, NonceLedger
from risk_agent.intervention.live_preflight import ServerIdentityEvidence, configuration_identity, tls_metadata

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.timeout(240)
_UTC_ANCHOR = datetime.now(timezone.utc)
_MONO_ANCHOR = time.monotonic()

class FixtureClock(datetime):
    @classmethod
    def now(cls,tz=None):
        value = _UTC_ANCHOR + timedelta(seconds=time.monotonic()-_MONO_ANCHOR)
        return value.astimezone(tz) if tz else value.replace(tzinfo=None)

def patch_utc(p):
    import risk_agent.collection.exploratory_admission as admission
    import risk_agent.intervention.live_gate_authorization as authorization
    p.setattr(admission,'datetime',FixtureClock)
    p.setattr(authorization,'datetime',FixtureClock)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    patch_utc(monkeypatch)
    def deny(*args,**kw):raise AssertionError('offline_no_network')
    monkeypatch.setattr(socket,'getaddrinfo',deny)
    monkeypatch.setattr(socket.socket,'connect',deny)
    monkeypatch.setenv('RISK_AGENT_API_KEY','offline-expansion-fixture')
    monkeypatch.setenv('RISK_AGENT_CA_BUNDLE',certifi.where())


class FakeIdentity:
    def verify(self,e):return e.proof == b'offline-expansion-proof'


def proof(settings,binding,seconds):
    now = FixtureClock.now(timezone.utc)
    tls,_ = tls_metadata(settings)
    return {'evidence':ServerIdentityEvidence(configuration_identity(settings,binding.case.worker_id),
        tls['ca_sha256'],'a'*64,'b'*64,'c'*64,8192,(now-timedelta(seconds=1)).isoformat(),
        (now+timedelta(hours=1)).isoformat(),'offline_fixture',b'offline-expansion-proof'),
        'verifier':FakeIdentity()}


def setup(tmp_path,run='fixture_expansion',provider=None):
    tmp_path.mkdir(parents=True,exist_ok=True)
    settings = RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')
    batch = open_expansion_batch(root=ROOT,output=tmp_path/'authorization',run_id=run,settings=settings,
        approval_reference='offline-'+run,offline_ledger=NonceLedger(tmp_path/'nonce.sqlite3'))
    fixture = PublicTrajectoryFixture() if provider is None else provider
    collector = ExploratoryCollector(root=ROOT,directory=tmp_path/'collection',run_id=run,
        batch=batch,preflight=lambda binding,seconds:proof(settings,binding,seconds),fixture_provider=fixture)
    return collector,batch,fixture


def test_sampler_four_distinct_boundaries_and_merged_reasons():
    s = PublicDecisionSampler()
    cases = [PublicBoundary(1,(('a',{}),)),PublicBoundary(2,(('b',{}),),tool_error=True),
        PublicBoundary(3,(('c',{}),)),PublicBoundary(4,(('a',{}),))]
    tags=[]
    for c in cases:
        tags.append(s.observe(c));s.captured()
    assert tags == [('first_eligible',),('first_public_tool_error',),('fixed_tool_batch',),('first_repeat_or_no_progress',)]
    assert s.observe(PublicBoundary(5,(('a',{}),))) == ()
    merged=PublicDecisionSampler()
    assert merged.observe(PublicBoundary(1,(('a',{}),),True,True)) == ('first_eligible','first_public_tool_error','first_repeat_or_no_progress')
    merged.captured();assert merged.captures == 1


def test_parser_final_and_batched_calls_do_not_inflate_counter():
    s=PublicDecisionSampler()
    assert not s.observe(PublicBoundary(1,()))
    assert not s.observe(PublicBoundary(2,(),terminal=True))
    assert s.batches==0
    s.observe(PublicBoundary(3,(('a',{}),('b',{}))))
    assert s.batches==1
    with pytest.raises(ValueError,match='replayed'):s.observe(PublicBoundary(3,(('b',{}),)))


def test_no_live_grant_by_default(tmp_path):
    settings=RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')
    with pytest.raises(LiveAdmissionDenied,match='new_explicit'):
        open_expansion_batch(root=ROOT,output=tmp_path,run_id='no_live',settings=settings,approval_reference='')


def test_one_real_engineering_chain(tmp_path):
    collector,batch,provider=setup(tmp_path)
    row=collector.run_task(batch.bindings[0].case.task.task_id)
    assert not row['batch_must_stop'],row
    assert row['resources_released'] and row['provider_audit']['complete']
    assert row['component']['first_input_exact'] and row['component']['complete_chain']
    assert row['component']['model_requests_added']+1 == row['cost']['model_requests']
    assert row['cost']['model_requests']==5
    assert all(c['actual_next_input_exact'] for c in row['checkpoints'])
    assert all(c['reference_suffix_y']==row['y_continue'] for c in row['checkpoints'])
    assert sum(c['independent_rollout'] for c in row['checkpoints'])==1
    assert len(row['checkpoints']) >= 2


@pytest.fixture(scope='module')
def all48(tmp_path_factory):
    # Module-scoped fixture explicitly sets its own offline environment and guard.
    with pytest.MonkeyPatch.context() as p:
        patch_utc(p)
        p.setenv('RISK_AGENT_API_KEY','offline-expansion-fixture')
        p.setenv('RISK_AGENT_CA_BUNDLE',certifi.where())
        def deny(*a,**kw):raise AssertionError('offline_no_network')
        p.setattr(socket,'getaddrinfo',deny);p.setattr(socket.socket,'connect',deny)
        root=tmp_path_factory.mktemp('expansion48')
        c,b,f=setup(root,'fixture_all48')
        result=c.run()
    return root,result,f


def test_all48_four_domains_faults_and_manifest(all48):
    root,result,provider=all48
    assert result['status']=='PASS',result['tasks'][-1]
    assert result['source_attempts']==48 and result['template_clusters']==24
    assert result['independent_continue_rollouts']==48
    assert len({r['domain'] for r in result['tasks']})==4
    assert len({r['planned_fault_type'] for r in result['tasks']})==7
    assert sum(r['worker_id']=='worker-0' for r in result['tasks'])==24
    assert len(provider.calls)==240
    for row in result['tasks']:
        assert row['resources_released'] and not row['research_dataset_eligible']
        assert row['source_unchanged'] and row['component']['complete_chain']
        assert all(row['component']['restore_hashes'].values())
        for cp in row['checkpoints']:
            assert cp['actual_next_input_exact']
            base=root/'collection/tasks'/row['task_id']/'checkpoints'/cp['checkpoint_id']
            features=json.loads((base/'features.json').read_text())
            assert features['values']['token_budget_fraction']==cp['agent_step']*50/50000
            probe=json.loads((base/'restore_probe.json').read_text())
            assert probe['model_sends']==0 and probe['fault_state_restored']
            assert all(probe['restore_hashes'].values())
    from risk_agent.collection.day5_gate import checkpoint_inventory
    manifest=json.loads((root/'collection/artifact_manifest.json').read_text())
    actual=checkpoint_inventory(root/'collection')
    assert all(actual[k]==v for k,v in manifest.items())


def test_source_budget_and_saved_hashes_unchanged():
    config,manifest,cases=load_contract(ROOT)
    assert manifest['budget']['total']['model_requests']==480
    assert manifest['budget']['total']['joint_tokens']==2400000
    assert manifest['budget']['maximum_checkpoints']==192
    assert all(c.task.split.value=='train' for c in cases)


def test_intervention_selection_ignores_suffix_labels(all48,monkeypatch):
    import copy
    from risk_agent.collection import exploratory_quality as quality
    root,result,_=all48
    actual=json.loads((root/'collection/quality_report.json').read_text())['paired_candidates']
    changed=copy.deepcopy(result)
    for row in changed['tasks']:
        row['y_continue']=1
        for cp in row['checkpoints']:cp['reference_suffix_y']=1
    monkeypatch.setattr(quality,'write_json',lambda *a,**kw:None)
    other=quality.quality_report(root/'collection',changed)
    assert actual==other['paired_candidates']
    assert max(__import__('collections').Counter(r['template_id'] for r in actual).values())<=2


def test_task_scope_worker_and_nonce_replay(tmp_path):
    c,b,_=setup(tmp_path)
    with pytest.raises(LiveAdmissionDenied,match='out_of_order'):b.open_task(b.bindings[1].case.task.task_id)
    assert b.failed and b.quota.receipt()['stopped']
    with pytest.raises(LiveAdmissionDenied):setup(tmp_path,'fixture_expansion')
