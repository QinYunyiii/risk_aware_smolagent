from dataclasses import replace,asdict
from datetime import datetime,timedelta,timezone
import base64,hashlib,json,os,runpy
from pathlib import Path
from types import SimpleNamespace

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
import httpx2
import pytest

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import ApprovalEnvelope,AuthorizationSession,LiveAdmissionDenied,NonceLedger
from risk_agent.intervention.live_preflight import admission_expectations
from risk_agent.intervention.trusted_operator_verifier import (Ed25519B1ApprovalVerifier,Ed25519B0ApprovalVerifier,
    signing_document_b1,canonical_bytes,decode_signed_approval,source_pilot_ceilings)
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from risk_agent.intervention.live_experiment_launch import paired_outcomes,branch_summary
from risk_agent.intervention.model_backed_schema import Action
from risk_agent.intervention.live_pilot_admission import run_live_branch
from risk_agent.intervention.server_identity_attestation import (expected_weights,validate_metadata,attestation_document,
    verify_attestation,TrustedServerIdentityVerifier,decode_server_evidence,SERVER_DOMAIN,B0_RECEIPT_DOMAIN)
from live_gate_helpers import ROOT,no_live_network,authorization,setup_live

NOW=datetime(2026,12,3,0,0,tzinfo=timezone.utc)


@pytest.fixture(scope='module')
def binding(tmp_path_factory):return load_pilot_bindings(ROOT,tmp_path_factory.mktemp('launch_binding')/'tasks')[0]


@pytest.fixture
def settings():return RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')


def signed_b1(binding,settings,**changes):
    a=authorization(binding,settings,now=NOW,expires_at=(NOW+timedelta(seconds=3550)).isoformat(),**changes)
    prereq={'b0_receipt_sha256':'a'*64,'server_attestation_sha256':'b'*64,'maximum_total_tokens':144849}
    key=Ed25519PrivateKey.generate();public=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
    doc=signing_document_b1(a,'offline-key','offline-generation',prereq)
    doc['signature']=base64.b64encode(key.sign(canonical_bytes(doc))).decode()
    verifier=Ed25519B1ApprovalVerifier(public_key=public,key_id='offline-key',operator_id=a.approved_by,
        ledger_id='offline-generation',expected=admission_expectations(ROOT,binding,settings),
        source_ceilings=source_pilot_ceilings(binding),prerequisites=prereq,utc_clock=lambda:NOW)
    return decode_signed_approval(canonical_bytes(doc)),verifier,prereq,public


def test_B1_signature_separate_domain_and_complete_source_caps(binding,settings):
    e,v,p,k=signed_b1(binding,settings);assert v.verify(e)
    b0=Ed25519B0ApprovalVerifier(public_key=k,key_id=v.key_id,operator_id=e.authorization.approved_by,
        ledger_id=v.ledger_id,expected=v.expected,utc_clock=lambda:NOW)
    with pytest.raises(LiveAdmissionDenied):b0.verify(e)


@pytest.mark.parametrize('change',[{'maximum_model_requests':28,'maximum_network_requests':28},
    {'maximum_prompt_tokens':144850},{'maximum_completion_tokens':27649},{'maximum_wall_time':2700},
    {'candidate_ids':('pilot_day4_02',)},{'permitted_actions':('RETRY','CONTINUE','REPLAN')},
    {'maximum_branch_count':2},{'worker_id':'worker-0'},{'checkpoint_ids':('other',)}])
def test_valid_B1_signature_cannot_override_bounds(binding,settings,change):
    e,v,p,k=signed_b1(binding,settings,**change)
    with pytest.raises(LiveAdmissionDenied):v.verify(e)


def test_joint_token_reservation_enforced_before_send(tmp_path,binding,settings):
    e,v,p,k=signed_b1(binding,settings)
    s=AuthorizationSession(e,verifier=v,ledger=NonceLedger(tmp_path/'n.sqlite'),expected=v.expected,
        maximum_total_tokens=9216,utc_clock=lambda:NOW)
    ticket=s.reserve_request(prompt=8192,completion=1024,timeout=1,model=True)
    s.settle(ticket,prompt=8000,completion=1000,elapsed=.1)
    with pytest.raises(LiveAdmissionDenied):s.reserve_request(prompt=8192,completion=1024,timeout=1,model=True)


@pytest.mark.parametrize('action',[Action.CONTINUE,Action.REPLAN,Action.RETRY])
def test_signed_B1_mock_uses_original_full_engine(tmp_path,binding,settings,action):
    b,adapter,runner,provider=setup_live(tmp_path,binding,action)
    e,v,p,k=signed_b1(b,settings)
    s=AuthorizationSession(e,verifier=v,ledger=NonceLedger(tmp_path/'signed.sqlite'),expected=v.expected,
        maximum_total_tokens=p['maximum_total_tokens'],utc_clock=lambda:NOW)
    # Same UTC for Fake identity and signed test Session; no actual trust root is installed.
    adapter.server_evidence=replace(adapter.server_evidence,observed_at=(NOW-timedelta(seconds=1)).isoformat(),expires_at=(NOW+timedelta(hours=1)).isoformat())
    s.begin_branch(b.record['pilot_candidate_id'],b.checkpoint.checkpoint_id,action.value);adapter.session=s
    result=run_live_branch(runner,b,action,adapter)
    assert result['status']=='VERIFIED' and result['source_unchanged'] and result['six_hashes_match']
    assert result['real_network_requests']==0 and result['evidence_role']=='offline_fixture_not_formal'
    summary=branch_summary(result,b);assert summary['client_closed'] and summary['request_response_audit_hash']
    if action==Action.RETRY:assert summary['controller_retry_count']==1
    assert summary['agent_initiated_retry_count']<=summary['agent_initiated_repeat_count']


def test_fake_B1_session_cannot_construct_real_backend(tmp_path,binding):
    from risk_agent.intervention.live_production_adapter import LiveProductionAdapter
    b,a,r,p=setup_live(tmp_path,binding)
    with pytest.raises(LiveAdmissionDenied,match='trusted_B1_production_admission_required'):
        LiveProductionAdapter(root=ROOT,binding=b,settings=a.settings,session=a.session,action='CONTINUE',
            server_evidence=a.server_evidence,server_verifier=a.server_verifier)
    assert not p.requests


@pytest.mark.parametrize('c,i,expected',[(0,1,'RESCUE'),(1,0,'HARM'),(1,1,'BOTH_SUCCESS'),(0,0,'BOTH_FAILURE')])
def test_paired_classification(c,i,expected):
    rows=[{'action':'CONTINUE','status':'VERIFIED','y':c},{'action':'REPLAN','status':'VERIFIED','y':i}]
    assert paired_outcomes(rows)['REPLAN']==expected


@pytest.mark.parametrize('status',['SAFETY_VETO','NOT_APPLICABLE','INFRASTRUCTURE_CENSORING'])
def test_censoring_never_becomes_failure(status):
    assert paired_outcomes([{'action':'CONTINUE','status':'VERIFIED','y':1},{'action':'RETRY','status':status,'y':None}])['RETRY'].startswith('UNAVAILABLE')


def test_installer_idempotence_and_no_nonce_reset(tmp_path):
    install=runpy.run_path(str(ROOT/'scripts/install_operator_environment.py'))['_install']
    raw=b'p'*32;kw=dict(key_dir=tmp_path/'keys',ledger=tmp_path/'state'/'nonces.sqlite3',public_key=raw,
        fingerprint='sha256:'+hashlib.sha256(raw).hexdigest(),agent_uid=os.getuid()+1,agent_gid=os.getgid(),
        operator_uid=os.getuid(),key_id='offline-key',operator_id='offline-operator',source_id='offline-only')
    first=install(**kw);before=kw['ledger'].read_bytes();second=install(**kw)
    assert first['ledger_id']==second['ledger_id'] and second['status']=='ALREADY_INSTALLED_VERIFIED' and kw['ledger'].read_bytes()==before
    kw['ledger'].unlink()
    with pytest.raises(Exception):install(**kw)
    assert not kw['ledger'].exists()


@pytest.mark.parametrize('case',['wrong_fingerprint','partial','different_identity','symlink'])
def test_installer_failure_does_not_publish_or_reset(tmp_path,case):
    install=runpy.run_path(str(ROOT/'scripts/install_operator_environment.py'))['_install']
    raw=b'p'*32;kw=dict(key_dir=tmp_path/'keys',ledger=tmp_path/'state'/'nonces.sqlite3',public_key=raw,
        fingerprint='sha256:'+hashlib.sha256(raw).hexdigest(),agent_uid=os.getuid()+1,agent_gid=os.getgid(),
        operator_uid=os.getuid(),key_id='offline-key',operator_id='offline-operator',source_id='offline-only')
    if case=='wrong_fingerprint':kw['fingerprint']='sha256:'+'0'*64
    elif case=='partial':kw['ledger'].parent.mkdir()
    elif case=='symlink':
        target=tmp_path/'target';target.mkdir();kw['key_dir'].symlink_to(target)
    else:
        install(**kw);kw['key_id']='different'
    before=kw['ledger'].read_bytes() if kw['ledger'].exists() else None
    with pytest.raises(Exception):install(**kw)
    assert (kw['ledger'].read_bytes() if kw['ledger'].exists() else None)==before


def metadata():
    return {'hostname':'36f825bcc5da','uid':0,'worker_id':'worker-1','host':'127.0.0.1','port':8001,'model_id':'Qwen/Qwen3-8B',
        'context_window':8192,'weights':expected_weights(ROOT),'process_alive_before_after':True,'listener_owned_by_process':True,
        'deployment_ownership_verified':True,'weight_files_predate_process_start':True,'automatic_tool_choice':True,
        'tool_call_parser':'hermes','dtype':'bfloat16','gpu_uuid':'offline-gpu','process_start_time':'2026-12-02T00:00:00+00:00',
        'vllm_version':'offline-vllm','peer_certificate_sha256':'a'*64,'ca_sha256':'b'*64,'worker_process_identity_sha256':'c'*64,
        'observed_at':NOW.isoformat()}


@pytest.mark.parametrize('field,value',[('weights',{}),('listener_owned_by_process',False),('weight_files_predate_process_start',False),
    ('worker_id','worker-0'),('context_window',4096),('deployment_ownership_verified',False)])
def test_server_metadata_rejects_unproven_identity(field,value):
    m=metadata();m[field]=value
    with pytest.raises(LiveAdmissionDenied):validate_metadata(m,ROOT)


def test_signed_server_attestation_and_wrong_domain(settings,monkeypatch):
    from risk_agent.intervention import server_identity_attestation as module
    from risk_agent.intervention.live_preflight import configuration_identity
    from risk_agent.intervention.live_preflight import ServerIdentityEvidence
    key=Ed25519PrivateKey.generate();policy=SimpleNamespace(key_id='offline',ledger_id='offline-gen',
        public_key=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw),revalidate=lambda:None)
    monkeypatch.setattr(module,'load_operator_policy',lambda:policy)
    m=metadata();e=ServerIdentityEvidence(configuration_identity(settings,'worker-1'),m['ca_sha256'],m['peer_certificate_sha256'],
        hashlib.sha256(canonical_bytes(m['weights'])).hexdigest(),m['worker_process_identity_sha256'],8192,NOW.isoformat(),
        (NOW+timedelta(hours=1)).isoformat(),'offline-collected',b'')
    doc=attestation_document({'evidence':{k:v for k,v in asdict(e).items() if k!='proof'},'metadata':m},SERVER_DOMAIN,policy.key_id,policy.ledger_id)
    doc['signature']=base64.b64encode(key.sign(canonical_bytes(doc))).decode();raw=canonical_bytes(doc)
    assert TrustedServerIdentityVerifier(ROOT,settings,'worker-1').verify(decode_server_evidence(raw))
    with pytest.raises(LiveAdmissionDenied):verify_attestation(raw,B0_RECEIPT_DOMAIN)


def test_orchestration_keeps_pairing_after_ordinary_task_failure(tmp_path,binding,settings,monkeypatch):
    from risk_agent.intervention import live_experiment_launch as launch
    from risk_agent.intervention.live_production_adapter import LiveProductionAdapter
    from risk_agent.intervention.pilot_mock_provider import PublicPilotMockProvider
    from live_gate_helpers import FakeIdentityVerifier
    b,a,r,p=setup_live(tmp_path,binding)
    e,v,prereq,key=signed_b1(b,settings)
    session=AuthorizationSession(e,verifier=v,ledger=NonceLedger(tmp_path/'signed.sqlite'),expected=v.expected,
        maximum_total_tokens=144849,utc_clock=lambda:NOW)
    fake=replace(a.server_evidence,observed_at=(NOW-timedelta(seconds=1)).isoformat(),expires_at=(NOW+timedelta(hours=1)).isoformat())
    monkeypatch.setattr(launch,'open_b1_operator_session',lambda **kw:session)
    monkeypatch.setattr(launch,'decode_server_evidence',lambda raw:fake)
    monkeypatch.setattr(launch,'TrustedServerIdentityVerifier',lambda *args:FakeIdentityVerifier())
    def adapter(**kwargs):
        provider=PublicPilotMockProvider();action=kwargs['action']
        def handler(request):
            response=provider(request);body=response.json()
            if action==Action.CONTINUE:
                for c in body.get('choices',[{}])[0].get('message',{}).get('tool_calls',[]):
                    if c['function']['name']=='final_answer':c['function']['arguments']=json.dumps({'answer':json.dumps({'deliberately_wrong':True})})
            return httpx2.Response(200,json=body)
        return LiveProductionAdapter(**kwargs,transport=httpx2.MockTransport(handler))
    monkeypatch.setattr(launch,'LiveProductionAdapter',adapter)
    out=tmp_path/'orchestration';out.mkdir()
    result=launch.execute_b1(root=ROOT,binding=b,settings=settings,approval=e.proof,b0_attestation=b'only-fixture',
        server_attestation=b'only-fixture',output=out,approval_reference='OFFLINE_TEST_ONLY')
    assert len(result['branches'])==3 and result['stop_reason'] is None
    assert result['branches'][0]['y']==0 and all(row['y']==1 for row in result['branches'][1:])
    assert result['paired_outcomes']=={'REPLAN':'RESCUE','RETRY':'RESCUE'}
    assert result['evidence_role']=='offline_or_admission_failure_not_formal' and not (out/'b2_execution_plan.json').exists()
    assert result['branches'][2]['controller_retry_count']==1
    assert all(row['source_unchanged'] and row['client_closed'] for row in result['branches'])
