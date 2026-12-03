from dataclasses import replace
import json
import httpx2
import pytest

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import AuthorizationSession,LiveAdmissionDenied,NonceLedger
from risk_agent.intervention.live_preflight import admission_expectations,models_preflight
from risk_agent.intervention.live_pilot_admission import open_live_session
from risk_agent.intervention.b0_operator_admission import open_b0_operator_session
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from b0_signed_helpers import make_test_authorization,sign_fixture,initialize_test_store,open_test_store
from live_gate_helpers import ROOT,no_live_network


@pytest.fixture(scope='module')
def binding(tmp_path_factory):return load_pilot_bindings(ROOT,tmp_path_factory.mktemp('signed_e2e')/'tasks')[0]


@pytest.fixture
def settings():return RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')


def signed_session(tmp_path,binding,settings,**changes):
    a=make_test_authorization(binding,settings,**changes);envelope,verifier,document,_=sign_fixture(a)
    path=tmp_path/'nonce.sqlite3';pins=initialize_test_store(path)
    ledger=open_test_store(path,pins)
    s=AuthorizationSession(envelope,verifier=verifier,ledger=ledger,expected=admission_expectations(ROOT,binding,settings))
    return s,envelope,verifier,ledger


def test_signed_B0_mock_full_chain_one_GET_close_replay_and_no_B1(tmp_path,binding,settings):
    s,e,v,ledger=signed_session(tmp_path,binding,settings);requests=[]
    def handler(request):
        requests.append((request.method,str(request.url)))
        return httpx2.Response(200,json={'data':[{'id':settings.model_id}]})
    transport=httpx2.MockTransport(handler)
    result=models_preflight(s,settings,root=ROOT,binding=binding,transport=transport)
    assert result['client_closed'] and result['model_generations']==0 and result['models_get_count']==1
    assert requests==[('GET','https://localhost:8001/v1/models')]
    assert s.model_requests==s.prompt_tokens==s.completion_tokens==0
    (tmp_path/'offline_mock_receipt.json').write_text(json.dumps({'evidence_role':'offline_signed_fixture_not_formal','result':result,'session':s.receipt()},indent=2))
    with pytest.raises(LiveAdmissionDenied):models_preflight(s,settings,root=ROOT,binding=binding,transport=transport)
    with pytest.raises(LiveAdmissionDenied):s.begin_branch('pilot_day4_01',binding.checkpoint.checkpoint_id,'CONTINUE')
    with pytest.raises(LiveAdmissionDenied):AuthorizationSession(e,verifier=v,ledger=ledger,expected=admission_expectations(ROOT,binding,settings))
    assert len(requests)==1


@pytest.mark.parametrize('failure',['TLS','401','503','timeout','wrong_model','redirect','close'])
def test_signed_mock_failure_no_retry_and_nonce_stays_spent(tmp_path,binding,settings,failure,monkeypatch):
    s,e,v,ledger=signed_session(tmp_path,binding,settings);requests=[]
    def handler(request):
        requests.append(request)
        if failure=='TLS':raise httpx2.ConnectError('offline TLS validation failure')
        if failure=='timeout':raise httpx2.ReadTimeout('offline timeout')
        if failure in ('401','503'):return httpx2.Response(int(failure),json={'error':'fixture'})
        if failure=='redirect':return httpx2.Response(302,headers={'location':'https://other.invalid/v1/chat/completions'})
        return httpx2.Response(200,json={'data':[{'id':'other' if failure=='wrong_model' else settings.model_id}]})
    transport=httpx2.MockTransport(handler)
    if failure=='close':
        def close_failed():raise RuntimeError('offline close failed')
        monkeypatch.setattr(transport,'close',close_failed)
    with pytest.raises(Exception):models_preflight(s,settings,root=ROOT,binding=binding,transport=transport)
    assert len(requests)==1 and s.failed
    with pytest.raises(LiveAdmissionDenied):AuthorizationSession(e,verifier=v,ledger=ledger,expected=admission_expectations(ROOT,binding,settings))


def test_test_signature_cannot_enter_real_transport(tmp_path,binding,settings,monkeypatch):
    s,e,v,ledger=signed_session(tmp_path,binding,settings);created=[]
    def transport(*args,**kwargs):created.append(1);raise AssertionError('Real HTTP transport must not be constructed')
    monkeypatch.setattr(httpx2,'HTTPTransport',transport)
    with pytest.raises(LiveAdmissionDenied,match='trusted_operator_B0_production_admission_required'):
        models_preflight(s,settings,root=ROOT,binding=binding)
    assert not created and s.requests==0


def test_generic_injected_verifier_entry_cannot_open_B0(tmp_path,binding,settings):
    s,e,v,ledger=signed_session(tmp_path,binding,settings)
    with pytest.raises(LiveAdmissionDenied,match='B0_requires_open_b0_operator_session'):
        open_live_session(root=ROOT,binding=binding,settings=settings,envelope=e,ledger=ledger,verifier=v)


def test_production_entry_missing_anchor_is_blocked(tmp_path,binding,settings,monkeypatch):
    from risk_agent.intervention import b0_operator_admission as admission
    from risk_agent.intervention import operator_trust_store as store
    def missing(path):raise FileNotFoundError('offline missing independent policy')
    monkeypatch.setattr(store,'_read_protected',missing)
    monkeypatch.setattr(admission,'require_clean_worktree',lambda root:None)
    e,v,d,k=sign_fixture(make_test_authorization(binding,settings))
    with pytest.raises(LiveAdmissionDenied,match='BLOCKED_BY_OPERATOR_TRUST_ANCHOR'):
        open_b0_operator_session(root=ROOT,binding=binding,settings=settings,envelope=e)


def test_B0_signature_cannot_cover_B1_branch_semantics(binding,settings):
    from live_gate_helpers import authorization
    e,v,d,k=sign_fixture(authorization(binding,settings))
    with pytest.raises(LiveAdmissionDenied):v.verify(e)


def _restart_signed_session(envelope,verifier,ledger_path,pins,expected,queue):
    try:
        AuthorizationSession(envelope,verifier=verifier,ledger=open_test_store(ledger_path,pins),expected=expected)
        queue.put('UNEXPECTED_ACCEPT')
    except LiveAdmissionDenied:queue.put('REPLAY_REJECTED')


def test_signed_authorization_replay_in_another_process_is_rejected(tmp_path,binding,settings):
    import multiprocessing
    a=make_test_authorization(binding,settings);e,v,d,key=sign_fixture(a)
    path=tmp_path/'nonce.sqlite3';pins=initialize_test_store(path)
    expected=admission_expectations(ROOT,binding,settings)
    s=AuthorizationSession(e,verifier=v,ledger=open_test_store(path,pins),expected=expected)
    s.close()
    context=multiprocessing.get_context('fork');queue=context.Queue()
    p=context.Process(target=_restart_signed_session,args=(e,v,path,pins,expected,queue));p.start();p.join(10)
    try:
        assert p.exitcode==0 and queue.get(timeout=3)=='REPLAY_REJECTED'
    finally:
        if p.is_alive():p.terminate();p.join()
        queue.close();queue.join_thread()
