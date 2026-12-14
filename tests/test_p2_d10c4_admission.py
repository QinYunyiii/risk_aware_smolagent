"""Synthetic authorization/identity/SDK fixtures, no live consent or nonce."""
from datetime import datetime, timedelta, timezone
import copy
import json
from pathlib import Path
import socket
import sys
import uuid
import re

import certifi
import httpx2
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from risk_agent.intervention.live_gate_authorization import NonceLedger, LiveAdmissionDenied
from risk_agent.intervention.live_preflight import git_head
from risk_agent_epr.live.contracts import ROLE, bindings, sha, validate_grant, receipt_scope
from risk_agent_epr.live.proposal import manifest_v2
from risk_agent_epr.live.admission import _open, open_live_parent
from risk_agent_epr.live.preflight import SinglePreflight
from risk_agent_epr.live.runner import SingleTaskRunner
from risk_agent_epr.integration.fixtures import ordinary_client, fake_candidate, final_from_observations, texts
from test_p2_d93_production import FakeIdentity


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args,**kwargs):raise AssertionError('D10C4_FIXTURE_NO_REAL_NETWORK')
    monkeypatch.setattr(socket.socket,'connect',deny)
    monkeypatch.setattr(socket.socket,'connect_ex',deny)
    monkeypatch.setattr(socket,'getaddrinfo',deny)
    monkeypatch.setenv('RISK_AGENT_API_KEY','offline-d10c4-placeholder')
    monkeypatch.setenv('RISK_AGENT_CA_BUNDLE',certifi.where())


def proposal():return manifest_v2(ROOT,code_freeze_commit='f'*40)


def fixture_grant(m,raw,**changes):
    import hashlib
    from risk_agent.agent.worker_router import RemoteModelSettings
    settings=RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')
    now=datetime.now(timezone.utc)
    g=dict(bindings(m,hashlib.sha256(raw).hexdigest(),git_head(ROOT),settings),
        reference='fixture:'+uuid.uuid4().hex,nonce='fixture:'+uuid.uuid4().hex,
        # Keep this synthetic grant active across short WSL UTC steps, preserving its 14,402 s lifetime.
        issued_at=(now-timedelta(seconds=8)).isoformat(),expires_at=(now+timedelta(hours=4,seconds=-6)).isoformat(),evidence_role=ROLE)
    return {**g,**changes}


def setup(tmp_path,**changes):
    m=proposal();raw=json.dumps(m).encode();g=fixture_grant(m,raw,**changes)
    ledger=NonceLedger(tmp_path/'fixture_nonces.sqlite3')
    p=_open(root=ROOT,directory=tmp_path/'fixture_parent',manifest=m,raw_manifest=raw,
        grant=g,witness=None,offline=True,ledger=ledger)
    return p,m,raw,g,ledger


class SDKFixture:
    def __init__(self,parent,*,mutation=None):
        self.parent,self.mutation=parent,mutation;self.calls=[];self.providers={}

    def __call__(self,phase):
        ordinary=ordinary_client(self.parent.task.prompt,initial_read=True)
        def reply(request):
            body=json.loads(request.content);self.calls.append((phase,body))
            messages=[{**m,'role':'tool-response' if m['role']=='tool' else m['role']} for m in body['messages']]
            # The real SDK can concatenate tool-response text into user content.
            # Project only actually observed JSON for this scripted fixture.
            observations=[]
            for text in texts(body['messages']):
                for match in re.finditer(r'Observation:\s*',text):
                    try:value,_=json.JSONDecoder().raw_decode(text[match.end():])
                    except ValueError:continue
                    observations.append({'role':'tool-response','content':'Observation:\n'+json.dumps(value)})
            messages.extend(observations)
            if phase=='EPR':
                candidate=body['tool_choice']['function']['name']=='epr_candidate_plan'
                msg=fake_candidate(messages,'missing_evidence' if self.mutation=='reject_plan' else 'valid') if candidate else final_from_observations(messages)
            else:msg=ordinary.generate(messages)
            usage=dict(prompt_tokens=24,completion_tokens=12,total_tokens=36)
            if self.mutation=='unknown_usage':usage={}
            return httpx2.Response(200,json=dict(id='fixture-response',model='Qwen/Qwen3-8B',
                choices=[dict(index=0,finish_reason='tool_calls',message=dict(role='assistant',content=None,
                    tool_calls=[dict(id=phase+'_'+str(len(self.calls))+'_'+c.id,type='function',function=dict(name=c.function.name,
                        arguments=json.dumps(c.function.arguments))) for c in msg.tool_calls]))],usage=usage))
        self.providers[phase]=ordinary
        return httpx2.MockTransport(reply)


def ready(tmp_path):
    p,*_=setup(tmp_path)
    identity=FakeIdentity(p);preflight=SinglePreflight(p,tmp_path/'preflight',fixture=identity.fixture())
    proof=preflight(p.binding);p.accept_preflight(preflight,proof)
    return p,identity


def test_native_parent_and_phase_are_fixture_only(tmp_path):
    p,*_=setup(tmp_path)
    assert p.session.authorization.permitted_actions==('CONTINUE','REPLAN','EPR')
    assert p.session.authorization.approved_by==ROLE and p.offline
    with pytest.raises(LiveAdmissionDenied):p.begin_phase('source')


def test_mock_V2_identity_then_native_source_restore_three_branches(tmp_path):
    p,identity=ready(tmp_path)
    sdk=SDKFixture(p);runner=SingleTaskRunner(p,fixture_provider=sdk)
    result=runner.run()
    assert p.closed and not p.failed and result['status']=='PAIRED_SINGLE_TASK_COMPLETE'
    assert len(identity.ssh)==2 and len(identity.gets)==1
    assert [r['action'] for r in result['branches']]==['CONTINUE','EPR','REPLAN']
    assert len(sdk.calls)==p.session.model_requests<=19
    assert all(r['initial_hashes']==p.pair['six_hashes'] for r in result['branches'])
    assert all(r['y']==1 for r in result['branches'])
    assert p.quota.receipt()['limits']['joint_tokens']==118432
    assert json.loads((p.output/'actual_dynamic_schema.json').read_text())['recorded_before_candidate_send']
    costs=[r['cost'] for r in p.receipts]
    assert [r['phase'] for r in p.receipts]==['source','CONTINUE','EPR','REPLAN']
    assert sum(c['model_requests'] for c in costs)==p.session.model_requests
    assert sum(c['joint_tokens'] for c in costs)==p.session.prompt_tokens+p.session.completion_tokens
    assert all(r['session']['closed'] for r in p.receipts)
    assert len({json.dumps(r['initial_budget'],sort_keys=True) for r in result['branches']})==1
    assert all(c.is_closed for a in runner.clients for c in a.http_clients)
    assert all(a.identity()['independent_server_attestation'] is False for a in runner.clients)
    assert result['sources'][0]['evidence_role']==ROLE
    assert len({id(a.session) for a in runner.clients[1:]})==3
    assert len({id(a._recorder.live_runtime) for a in runner.clients[1:]})==3


@pytest.mark.parametrize('field',[
    'final_head','code_freeze_commit','manifest_sha256','task_id','task_spec_hash','fixture_hash',
    'answer_contract_hash','public_task_view_hash','epr_schema_hash','candidate_schema_hash','tool_schema_hash',
    'verifier_hash','model_id','worker_id','generation_config_hash','run_id','budget_hash','nonce_scope'])
def test_wrong_grant_binding_never_claims_nonce(tmp_path,field):
    m=proposal();raw=json.dumps(m).encode();grant=fixture_grant(m,raw);grant[field]='WRONG'
    ledger=NonceLedger(tmp_path/'fixture_denied.sqlite3')
    with pytest.raises(LiveAdmissionDenied):
        _open(root=ROOT,directory=tmp_path/'denied',manifest=m,raw_manifest=raw,
            grant=grant,witness=None,offline=True,ledger=ledger)
    import sqlite3
    with sqlite3.connect(ledger.path) as db:assert db.execute('SELECT COUNT(*) FROM claims').fetchone()[0]==0
    assert not (tmp_path/'denied').exists()


@pytest.mark.parametrize('mutation',['actions','budget','sampling','prompt','identity','expired','role','unknown_field'])
def test_expanded_or_expired_grants_fail_closed(tmp_path,mutation):
    m=proposal();raw=json.dumps(m).encode();g=fixture_grant(m,raw)
    if mutation=='actions':g['actions'].append('RETRY')
    elif mutation=='budget':g['budget_hash']='0'*64
    elif mutation=='sampling':g['sampling']['source_attempts']=2
    elif mutation=='prompt':g['prompt_hashes']['original_replan']='0'*64
    elif mutation=='identity':g['identity_requirements']['strict_TLS_CA_and_hostname']=False
    elif mutation=='expired':g['expires_at']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
    elif mutation=='role':g['evidence_role']='USER_CONFIRMED_LOCAL_NOT_INDEPENDENTLY_SIGNED'
    else:g['approved']=True
    ledger=NonceLedger(tmp_path/'fixture_denied.sqlite3')
    with pytest.raises(LiveAdmissionDenied):
        _open(root=ROOT,directory=tmp_path/'denied',manifest=m,raw_manifest=raw,grant=g,witness=None,offline=True,ledger=ledger)
    assert not (tmp_path/'denied').exists()


@pytest.mark.parametrize('which',['reference','nonce','run'])
def test_durable_replay_rejected_in_new_parent_instance(tmp_path,which):
    p,m,raw,g,ledger=setup(tmp_path)
    second=copy.deepcopy(g)
    if which!='reference':second['reference']='fixture:'+uuid.uuid4().hex
    if which=='run':second['nonce']='fixture:'+uuid.uuid4().hex
    reopened=NonceLedger(ledger.path)
    with pytest.raises(LiveAdmissionDenied):
        _open(root=ROOT,directory=tmp_path/'replay',manifest=m,raw_manifest=raw,grant=second,witness=None,offline=True,ledger=reopened)
    assert not (tmp_path/'replay').exists()


@pytest.mark.parametrize('witness',[None,{}, {'approved':True,'trusted_user_confirmation_receipt':'self-filled'}])
def test_self_filled_file_or_missing_user_confirmation_cannot_open_live(tmp_path,witness,monkeypatch):
    import risk_agent_epr.live.admission as admission
    def denied():raise AssertionError('must not open production ledger')
    monkeypatch.setattr(admission,'_open_local_ledger',denied)
    m=proposal();raw=json.dumps(m).encode();g=fixture_grant(m,raw)
    from risk_agent.collection.day5_gate import checkpoint_inventory
    target = ROOT/m['private_output']
    before = checkpoint_inventory(target) if target.exists() else None
    with pytest.raises(LiveAdmissionDenied):
        open_live_parent(root=ROOT,grant_bytes=json.dumps(g).encode(),confirmation_witness=witness)
    assert (checkpoint_inventory(target) if target.exists() else None) == before


def test_native_old_scope_cannot_register_EPR(tmp_path):
    from dataclasses import replace
    p,*_=setup(tmp_path)
    auth=replace(p.session.authorization,approval_scope='GATE_B1_SINGLE_CHECKPOINT')
    with pytest.raises(LiveAdmissionDenied):auth.validate()


def test_native_session_rejects_an_arbitrary_verifier_for_EPR(tmp_path):
    from risk_agent.intervention.live_gate_authorization import AuthorizationSession,ApprovalEnvelope
    p,*_=setup(tmp_path)
    class FakeVerifier:
        def verify(self,envelope):return True
    with pytest.raises(LiveAdmissionDenied,match='consumed_parent'):
        AuthorizationSession(ApprovalEnvelope(p.session.authorization,b'fake'),verifier=FakeVerifier(),
            ledger=p.ledger,expected={})


@pytest.mark.parametrize('mutation',['child_counter','parent_counter','old_session','phase_budget','source_floor','producer',
    'fixture_promotion','fault','binding_worker','binding_action'])
def test_counter_scope_and_parent_mutations_stop_batch(tmp_path,mutation):
    p,_=ready(tmp_path)
    p.begin_phase('source')
    if mutation=='child_counter':p.active['session'].model_requests=1
    elif mutation=='parent_counter':p.session.model_requests=1
    elif mutation=='old_session':p.active['session']=p.session
    elif mutation=='phase_budget':p.active['caps']['tool_attempts']=99
    elif mutation=='producer':p.preflight=object()
    elif mutation=='fixture_promotion':p.offline=False
    elif mutation=='fault':p.fault['fault_type']='F0_NO_FAULT'
    elif mutation=='binding_worker':p.binding.case.worker_id='worker-1'
    elif mutation=='binding_action':p.binding.case.slot['branch_order'].append('RETRY')
    else:p.source={'joint_tokens':0};p._source_seal='not_the_source_hash'
    with pytest.raises(LiveAdmissionDenied):p.check()
    assert p.failed and p.quota.receipt()['stopped']


def test_restore_required_before_intervention(tmp_path):
    p,_=ready(tmp_path)
    with pytest.raises(LiveAdmissionDenied):p.begin_phase('EPR')
    assert p.checkpoint is None


@pytest.mark.parametrize('client_kind',['offline','arbitrary','SDK_to_offline'])
def test_client_boundaries_keep_offline_and_live_separate(tmp_path,client_kind):
    from risk_agent_epr.live.provider import SingleTaskProvider
    from risk_agent_epr.integration.harness import admit_offline
    from risk_agent.intervention.offline_provider import OfflineScriptedModel
    p,_=ready(tmp_path);p.begin_phase('source');sdk=SDKFixture(p)
    adapter=SingleTaskProvider(parent=p,phase='source',transport=sdk('source'));lease=adapter.acquire()
    try:
        if client_kind=='SDK_to_offline':
            with pytest.raises(PermissionError):admit_offline(lease.model,p.task)
        else:
            client=OfflineScriptedModel([]) if client_kind=='offline' else object()
            with pytest.raises(LiveAdmissionDenied):adapter.require_owned_client(client,p.task)
        assert not sdk.calls
    finally:lease.close();p.abort()


@pytest.mark.parametrize('bad',['TLS','identity','V2_nonce'])
def test_unverified_identity_or_TLS_stops_before_model(tmp_path,bad):
    from risk_agent_epr.live.provider import SingleTaskProvider
    if bad=='V2_nonce':
        p,*_=setup(tmp_path);fake=FakeIdentity(p,bad_nonce=True)
        pre=SinglePreflight(p,tmp_path/'preflight',fixture=fake.fixture())
        with pytest.raises(LiveAdmissionDenied):pre(p.binding)
        assert p.failed and len(fake.ssh)==1 and not fake.gets
    else:
        p,_=ready(tmp_path);p.begin_phase('source')
        if bad=='TLS':p.proof['b0']['TLS_verified']=False
        else:p.proof['evidence'].identity['model_id']='wrong-model'
        with pytest.raises(LiveAdmissionDenied):SingleTaskProvider(parent=p,phase='source',transport=SDKFixture(p)('source'))
        assert p.failed


def test_unknown_usage_retains_reservations_and_stops_without_tools(tmp_path):
    p,_=ready(tmp_path);sdk=SDKFixture(p,mutation='unknown_usage');r=SingleTaskRunner(p,fixture_provider=sdk)
    with pytest.raises(BaseException):r.run()
    assert p.failed and len(sdk.calls)==1
    assert p.session.prompt_tokens+p.session.completion_tokens==9216
    q=p.quota.receipt();assert q['stopped'] and 'actual' not in q['claims']['source']
    assert all(c.is_closed for a in r.clients for c in a.http_clients)


def test_candidate_reject_is_abstention_without_correction_or_fallback(tmp_path):
    p,_=ready(tmp_path);sdk=SDKFixture(p,mutation='reject_plan');result=SingleTaskRunner(p,fixture_provider=sdk).run()
    e=next(r for r in result['branches'] if r['action']=='EPR')
    assert e['status']=='REJECT' and e['y'] is None and e['tool_attempts']==0
    assert sum(phase=='EPR' for phase,_ in sdk.calls)==1 and p.closed


def test_dynamic_schema_changed_after_registration_stops_before_candidate_send(tmp_path,monkeypatch):
    from risk_agent_epr.integration.planner import PlanGenerator
    original=PlanGenerator.bound_schema;calls=0
    def changed(self,context):
        nonlocal calls
        calls+=1;result=original(self,context)
        if calls>=2:result['properties']['checkpoint_id']['const']='FAKE_CONTEXT_ID'
        return result
    monkeypatch.setattr(PlanGenerator,'bound_schema',changed)
    p,_=ready(tmp_path);sdk=SDKFixture(p);r=SingleTaskRunner(p,fixture_provider=sdk)
    with pytest.raises(LiveAdmissionDenied):r.run()
    assert p.failed and not any(phase=='EPR' for phase,_ in sdk.calls)
    assert all(c.is_closed for a in r.clients for c in a.http_clients)


def test_live_CLI_without_host_witness_cannot_read_grant_or_create_run(tmp_path,monkeypatch):
    import importlib.util
    spec=importlib.util.spec_from_file_location('c4_cli',ROOT/'scripts/run_p2_d10c4_single_task.py')
    cli=importlib.util.module_from_spec(spec);spec.loader.exec_module(cli)
    monkeypatch.setattr(sys,'argv',['c4','--mode','live','--grant',str(tmp_path/'not_read.json')])
    with pytest.raises(LiveAdmissionDenied,match='trusted_user_event'):cli.main()


def test_phase_limit_rejection_retains_quota_and_stops_without_network(tmp_path):
    p,_=ready(tmp_path);s=p.begin_phase('source')
    for _ in range(3):s.reserve_request(prompt=8192,completion=1024,timeout=1,model=True)
    with pytest.raises(LiveAdmissionDenied):s.reserve_request(prompt=8192,completion=1024,timeout=1,model=True)
    assert p.failed and p.quota.receipt()['stopped']
    assert 'actual' not in p.quota.receipt()['claims']['source']


def test_cleanup_failure_stops_before_any_paired_branch(tmp_path,monkeypatch):
    from risk_agent_epr.live.provider import SingleTaskProvider
    original=SingleTaskProvider.acquire;created=[]
    def acquire(self):
        lease=original(self)
        client=self.http_clients[0];close=client.close
        def fail():raise RuntimeError('synthetic owned pool close failed')
        client.close=fail;created.append((client,close))
        return lease
    monkeypatch.setattr(SingleTaskProvider,'acquire',acquire)
    p,_=ready(tmp_path);sdk=SDKFixture(p);runner=SingleTaskRunner(p,fixture_provider=sdk)
    try:
        with pytest.raises(BaseException):runner.run()
        assert p.failed and len(sdk.calls)==1 and not runner.results
        assert runner.clients[0].lease.receipt()['cleanup_errors']
    finally:
        for client,close in created:client.close=close;close()


def test_unbound_exposed_HTTP_client_cannot_send(tmp_path):
    from risk_agent_epr.live.provider import SingleTaskProvider
    p,_=ready(tmp_path);p.begin_phase('source');sdk=SDKFixture(p)
    adapter=SingleTaskProvider(parent=p,phase='source',transport=sdk('source'));lease=adapter.acquire()
    try:
        with pytest.raises(LiveAdmissionDenied,match='unbound_model_client'):
            adapter.http_clients[0].post(adapter.worker.base_url+'/chat/completions',json={})
        assert not sdk.calls
    finally:lease.close();p.abort()


def test_fabricated_dynamic_hash_cannot_replace_actual_registration(tmp_path,monkeypatch):
    from risk_agent_epr.live.provider import SingleTaskProvider
    original=SingleTaskProvider.register_context
    def change(self,context,state):
        original(self,context,state);self.batch.active['dynamic_schema']='0'*64
    monkeypatch.setattr(SingleTaskProvider,'register_context',change)
    p,_=ready(tmp_path);sdk=SDKFixture(p);runner=SingleTaskRunner(p,fixture_provider=sdk)
    with pytest.raises(LiveAdmissionDenied):runner.run()
    assert p.failed and not any(phase=='EPR' for phase,_ in sdk.calls)


def test_proposal_does_not_embed_fixture_or_future_checkpoint_hashes():
    m=proposal()
    assert all(m['checkpoint'][k] is None for k in ('checkpoint_id','checkpoint_hash','source_prefix_hash',
        'six_hashes','evidence_ledger_hash','obligation_ledger_hash','candidate_wire_schema_hash'))
    assert m['dynamic_schema_rule']['actual_hash'] is None
    assert m['approval_received'] is False and not m['run_created'] and m['nonce'] is None
    assert m['research_dataset_eligible'] is False


def test_duck_typed_parent_cannot_mint_native_EPR_verifier():
    from risk_agent_epr.live.admission import D10CSessionVerifier
    with pytest.raises(LiveAdmissionDenied):D10CSessionVerifier(object(),'f'*64,'parent')


def test_forged_witness_object_is_not_registered_as_user_confirmation():
    from risk_agent.intervention.user_confirmed_admission import UserConfirmationWitness,require_user_confirmation_witness
    with pytest.raises(LiveAdmissionDenied):UserConfirmationWitness()
    forged=UserConfirmationWitness.__new__(UserConfirmationWitness)
    forged.record={'approved':True}
    with pytest.raises(LiveAdmissionDenied):
        require_user_confirmation_witness(forged,scope_hash='a'*64,now=datetime.now(timezone.utc))


def test_negative_user_message_does_not_issue_a_confirmation_witness():
    from risk_agent.intervention.user_confirmed_admission import witness_user_message
    now=datetime.now(timezone.utc)
    with pytest.raises(LiveAdmissionDenied):
        witness_user_message(user_message='不批准执行 P2-D10-C4 '+('a'*40)+' '+('b'*64)+' USER_CONFIRMED_P2_D10C4_FAKE',
            user_event_id='user:synthetic-negative-event',final_head='a'*40,manifest_sha256='b'*64,
            approval_reference='USER_CONFIRMED_P2_D10C4_FAKE',scope_hash='c'*64,
            issued_at=now.isoformat(),expires_at=(now+timedelta(hours=1)).isoformat())


def test_v2_manifest_validates_without_external_schema_refs():
    import subprocess
    schema=json.loads((ROOT/'schemas/p2_d10c_live_admission_v1.schema.json').read_text())
    payload=json.dumps(dict(schema=schema,documents=[proposal()]))
    p=subprocess.run(['/usr/bin/python3',str(ROOT/'scripts/validate_p2_d10b_json.py')],input=payload,
                     text=True,capture_output=True,check=True)
    assert json.loads(p.stdout)['external_requests']==0
