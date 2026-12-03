from dataclasses import replace
from datetime import datetime,timedelta,timezone
import pytest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import ApprovalEnvelope,LiveAdmissionDenied
from risk_agent.intervention.trusted_operator_verifier import (
    canonical_bytes,decode_signed_approval,signing_message,Ed25519B0ApprovalVerifier,TrustedOperatorApprovalVerifier)
from risk_agent.intervention.operator_trust_store import load_operator_policy,assert_operator_path
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from b0_signed_helpers import make_test_authorization as make_auth,sign_fixture,admission_expectations_for
from live_gate_helpers import ROOT,no_live_network


@pytest.fixture(scope='module')
def binding(tmp_path_factory):return load_pilot_bindings(ROOT,tmp_path_factory.mktemp('signed_binding')/'tasks')[0]


@pytest.fixture
def settings():return RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')


def test_crypto_full_payload_positive_and_canonical_format(binding,settings):
    a=make_auth(binding,settings);e,v,d,key=sign_fixture(a)
    assert v.verify(e) is True
    assert signing_message(a,v.key_id,v.ledger_id)==canonical_bytes({k:x for k,x in d.items() if k!='signature'})
    assert 'authorization_nonce' in d['authorization_payload']
    assert len(d['authorization_payload'])==len(a.__dataclass_fields__)


@pytest.mark.parametrize('field,value',[
    ('schema_version',2),('signature_algorithm','HS256'),('signature_algorithm','ed25519'),
    ('key_id','different'),('domain_separation','risk-agent-live-gate-b1-approval-v1'),
    ('authorization_digest','0'*64),('ledger_id','different-ledger'),('signature',''),
    ('signature','not-base64'),('public_key','untrusted-key')])
def test_proof_field_tampering_rejected(binding,settings,field,value):
    e,v,d,_=sign_fixture(make_auth(binding,settings));d[field]=value
    with pytest.raises(LiveAdmissionDenied):v.verify(ApprovalEnvelope(e.authorization,canonical_bytes(d)))


@pytest.mark.parametrize('field,value',[
    ('repository_commit','0'*40),('pilot_manifest_sha256','0'*64),('candidate_ids',('pilot_day4_02',)),
    ('checkpoint_ids',('different',)),('endpoint','https://localhost:8000/v1'),('worker_id','worker-0'),
    ('model_id','other'),('model_version','other'),('binding_hash','0'*64),('authorization_nonce','other'),
    ('maximum_wall_time',31),('maximum_compute_or_cost_budget',31),('maximum_network_requests',2),
    ('maximum_model_requests',1),('maximum_prompt_tokens',1),('maximum_completion_tokens',1),('maximum_branch_count',1)])
def test_authorization_tampering_cannot_reuse_signature(binding,settings,field,value):
    e,v,d,_=sign_fixture(make_auth(binding,settings))
    with pytest.raises(LiveAdmissionDenied):v.verify(ApprovalEnvelope(replace(e.authorization,**{field:value}),e.proof))


@pytest.mark.parametrize('change',[{'maximum_wall_time':31},{'maximum_compute_or_cost_budget':31},
    {'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()}])
def test_valid_signature_does_not_override_budget_freeze(binding,settings,change):
    e,v,d,_=sign_fixture(make_auth(binding,settings,**change))
    with pytest.raises(LiveAdmissionDenied):v.verify(e)


@pytest.mark.parametrize('offset',[-1000,1000])
def test_expired_and_future_signed_approval(binding,settings,offset):
    start=datetime.now(timezone.utc)+timedelta(seconds=offset)
    e,v,d,_=sign_fixture(make_auth(binding,settings,issued_at=start.isoformat(),expires_at=(start+timedelta(seconds=600)).isoformat()))
    with pytest.raises(LiveAdmissionDenied):v.verify(e)


def test_wrong_trusted_public_key(binding,settings):
    e,v,d,_=sign_fixture(make_auth(binding,settings))
    other=Ed25519PrivateKey.generate().public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
    wrong=Ed25519B0ApprovalVerifier(public_key=other,key_id=v.key_id,operator_id=e.authorization.approved_by,
        ledger_id=v.ledger_id,expected=admission_expectations_for(e.authorization))
    with pytest.raises(LiveAdmissionDenied):wrong.verify(e)


def test_unsigned_duplicate_JSON_and_algorithm_confusion(binding,settings):
    e,v,d,_=sign_fixture(make_auth(binding,settings))
    for raw in [b'',b'{"key_id":"a","key_id":"b"}',b'{"x":NaN}']:
        with pytest.raises(LiveAdmissionDenied):decode_signed_approval(raw)
    d.pop('signature')
    with pytest.raises(LiveAdmissionDenied):v.verify(ApprovalEnvelope(e.authorization,canonical_bytes(d)))


def test_no_independent_anchor_environment_cannot_enable_production(monkeypatch,tmp_path):
    from risk_agent.intervention import operator_trust_store as store
    def missing(path):raise FileNotFoundError('offline missing independent policy')
    monkeypatch.setattr(store,'_read_protected',missing)
    monkeypatch.setenv('RISK_AGENT_OPERATOR_PUBLIC_KEY',str(tmp_path/'untrusted.pub'))
    monkeypatch.setenv('RISK_AGENT_OPERATOR_VERIFIER','tests.FakeApprovalVerifier')
    with pytest.raises(LiveAdmissionDenied,match='BLOCKED_BY_OPERATOR_TRUST_ANCHOR'):load_operator_policy()
    with pytest.raises(LiveAdmissionDenied):TrustedOperatorApprovalVerifier()


@pytest.mark.parametrize('kind',['same_uid','symlink','writable_parent'])
def test_untrusted_file_location_is_never_a_production_anchor(tmp_path,kind):
    path=tmp_path/'key.pub';path.write_bytes(b'x'*32)
    if kind=='symlink':
        target=tmp_path/'linked.pub';target.symlink_to(path);path=target
    with pytest.raises(LiveAdmissionDenied):assert_operator_path(path)


def test_core_binding_check_rejects_even_a_new_valid_signature(binding,settings):
    a=make_auth(binding,settings);e,v,d,key=sign_fixture(a)
    changed=replace(a,repository_commit='0'*40)
    other,_,_,_=sign_fixture(changed,key=key)
    with pytest.raises(LiveAdmissionDenied):v.verify(other)


@pytest.mark.parametrize('case',['fingerprint','key_path','ledger_path','schema','key_bytes','missing_source'])
def test_fixed_policy_parser_does_not_accept_replacement_inputs(monkeypatch,case):
    from risk_agent.intervention import operator_trust_store as store
    import hashlib
    public=b'p'*32
    document={'schema_version':1,'key_id':'operator-b0-example','operator_id':'external-operator',
        'source_id':'independent-channel-fingerprint-confirmation','public_key_path':'/etc/risk-agent/operator/key.raw',
        'public_key_fingerprint':'sha256:'+hashlib.sha256(public).hexdigest(),
        'ledger_path':str(store.LEDGER_PATH),'ledger_id':'operator-generation',
        'ledger_device':1,'ledger_inode':2,'journal_device':1,'journal_inode':3}
    if case=='fingerprint':document['public_key_fingerprint']='sha256:'+'0'*64
    elif case=='key_path':document['public_key_path']='/tmp/untrusted.pub'
    elif case=='ledger_path':document['ledger_path']='/tmp/nonce.sqlite'
    elif case=='schema':document['schema_version']=True
    elif case=='key_bytes':public=b'wrong-size'
    else:document['source_id']=''
    def fake_read(path):return canonical_bytes(document) if path==store.POLICY_PATH else public
    monkeypatch.setattr(store,'_read_protected',fake_read)
    with pytest.raises(LiveAdmissionDenied):store.load_operator_policy()


def test_policy_replacement_after_verifier_construction_is_rejected(monkeypatch):
    from risk_agent.intervention import operator_trust_store as store
    p=store.OperatorB0Policy('operator-b0-a','op','independent','sha256:'+'1'*64,'generation',
                            (1,2),(1,3),'a'*64,b'p'*32)
    monkeypatch.setattr(store,'load_operator_policy',lambda:replace(p,policy_sha256='b'*64))
    with pytest.raises(LiveAdmissionDenied,match='operator_trust_policy_changed'):p.revalidate()
