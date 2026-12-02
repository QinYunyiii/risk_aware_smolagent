from dataclasses import replace
import json
from pathlib import Path
import ssl

import httpx2
import pytest
from risk_agent.agent import agent_factory
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.live_pilot_admission import run_live_branch
from risk_agent.intervention.live_preflight import ServerIdentityEvidence
from risk_agent.intervention.live_production_adapter import LiveProductionAdapter
from risk_agent.intervention.model_backed_schema import Action
from risk_agent.intervention.production_adapter import ProductionAdapter, MockProductionExecutionConfig
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from live_gate_helpers import ROOT, setup_live, no_live_network


@pytest.fixture(scope="module")
def bound(tmp_path_factory):return load_pilot_bindings(ROOT,tmp_path_factory.mktemp("live_adapter_binding")/"tasks")[0]


@pytest.mark.parametrize("action",[Action.CONTINUE,Action.REPLAN,Action.RETRY])
def test_fake_live_admission_same_engine_end_to_end(tmp_path,bound,action):
    b,adapter,runner,provider=setup_live(tmp_path,bound,action)
    result=run_live_branch(runner,b,action,adapter)
    assert result['status']=='VERIFIED' and result['y']==1,result
    assert result['six_hashes_match'] and result['source_unchanged'] and result['first_input_contract_verified']
    assert result['evidence_role']=='offline_fixture_not_formal' and result['real_network_requests']==0
    assert all(c.is_closed for c in adapter.http_clients)
    assert len(provider.requests)==adapter.session.model_requests==len(adapter.wire_records)
    if action is Action.CONTINUE:assert result['actual_first_model_input_hash']==result['baseline_next_input_hash']
    if action is Action.RETRY:assert result['retry']['controller_attempts']==1 and result['retry']['original_arguments_hash']==result['retry']['retry_arguments_hash']
    assert 'reference_steps' not in json.dumps(provider.requests)


def test_direct_SDK_bypass_blocked(tmp_path,bound):
    b,a,r,p=setup_live(tmp_path,bound);lease=a.acquire()
    try:
        with pytest.raises(Exception):lease.model.client.chat.completions.create(model=a.settings.model_id,messages=[{'role':'user','content':'bypass'}])
        assert not p.requests and a.session.requests==0
    finally:lease.close()


@pytest.mark.parametrize("field",['identity','ca_sha256','context_window','proof','expires_at'])
def test_server_evidence_mismatch_blocked_before_client(tmp_path,bound,field):
    b,a,r,p=setup_live(tmp_path,bound)
    changes={'identity':{},'ca_sha256':'0'*64,'context_window':4096,'proof':b'wrong','expires_at':'2020-01-01T00:00:00+00:00'}
    a.server_evidence=replace(a.server_evidence,**{field:changes[field]})
    with pytest.raises(LiveAdmissionDenied):a.acquire()
    assert not a.http_clients and not p.requests


@pytest.mark.parametrize("kind",['sdk','smolagents','generation','TLS'])
def test_retry_generation_TLS_guards(tmp_path,bound,kind,monkeypatch):
    b,a,r,p=setup_live(tmp_path,bound)
    if kind=='generation':
        a.settings=replace(a.settings,inference={**a.settings.inference,'max_tokens':2048})
        with pytest.raises(LiveAdmissionDenied):a.acquire()
    elif kind=='TLS':
        def unsafe(*args,**kwargs):
            c=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT);c.check_hostname=False;c.verify_mode=ssl.CERT_NONE;return c
        monkeypatch.setattr(ssl,'create_default_context',unsafe)
        with pytest.raises(LiveAdmissionDenied):a.acquire()
    else:
        original=a.acquire
        def bad():
            lease=original()
            if kind=='sdk':lease.model.client.max_retries=1
            else:lease.model.retryer.max_attempts=2
            return lease
        monkeypatch.setattr(a,'acquire',bad)
        result=run_live_branch(r,b,Action.CONTINUE,a)
        assert result['y'] is None and result['status']=='INFRASTRUCTURE_CENSORING'
    assert not p.requests
    assert all(c.is_closed for c in a.http_clients)


@pytest.mark.parametrize("failure",['ConnectTimeout','ReadTimeout','401','503','usage','wrong_model','malformed'])
def test_provider_failure_censors_and_closes_without_retry(tmp_path,bound,failure):
    attempts=[]
    def handler(request):
        attempts.append(1)
        if failure in ('ConnectTimeout','ReadTimeout'):raise getattr(httpx2,failure)('offline fake transport')
        if failure in ('401','503'):return httpx2.Response(int(failure),json={'error':'offline'})
        if failure=='malformed':return httpx2.Response(200,content=b'not json')
        return httpx2.Response(200,json={'id':'offline','model':'wrong' if failure=='wrong_model' else 'Qwen/Qwen3-8B','choices':[],
            **({'usage':{'prompt_tokens':1,'completion_tokens':1}} if failure!='usage' else {})})
    b,a,r,_=setup_live(tmp_path,bound,handler=handler)
    result=run_live_branch(r,b,Action.CONTINUE,a)
    assert attempts==[1] and result['status']=='INFRASTRUCTURE_CENSORING' and result['y'] is None
    assert a.session.failed and all(c.is_closed for c in a.http_clients)
    assert a.wire_records[0]['transport_error_type']


def test_constructor_failure_preserves_error_and_closes(tmp_path,bound,monkeypatch):
    b,a,r,p=setup_live(tmp_path,bound)
    def fail(*args,**kwargs):raise RuntimeError('offline SDK creation failed')
    monkeypatch.setattr(agent_factory,'OpenAIServerModel',fail)
    with pytest.raises(RuntimeError,match='SDK creation failed'):a.acquire()
    assert all(c.is_closed for c in a.http_clients) and a.session.failed


def test_mock_and_live_admission_are_separate(tmp_path,bound):
    b,a,r,p=setup_live(tmp_path,bound)
    with pytest.raises(PermissionError):r.run_bound_checkpoint(b,Action.CONTINUE,a,MockProductionExecutionConfig())
    with pytest.raises(PermissionError):ProductionAdapter(settings=a.settings,worker_id=a.worker.worker_id,transport=object())
    assert not a.http_clients


def test_exception_cannot_leak_API_credential(tmp_path,bound):
    import os
    def handler(request):raise httpx2.ConnectError('unexpected '+os.environ['RISK_AGENT_API_KEY'])
    b,a,r,p=setup_live(tmp_path,bound,handler=handler)
    result=run_live_branch(r,b,Action.CONTINUE,a)
    secret=os.environ['RISK_AGENT_API_KEY']
    for path in Path(result['directory']).rglob('*'):
        if path.is_file():assert secret.encode() not in path.read_bytes(),path


def test_per_approval_request_budget_stops_before_next_send(tmp_path,bound):
    b,a,r,p=setup_live(tmp_path,bound,action=Action.REPLAN,authorization_changes={'maximum_model_requests':1,'maximum_network_requests':1})
    result=run_live_branch(r,b,Action.REPLAN,a)
    assert result['y'] is None and len(p.requests)==1 and a.session.requests==1
    assert all(c.is_closed for c in a.http_clients)


def test_response_credential_echo_is_blocked_before_SDK_and_redacted(tmp_path,bound):
    import os
    def handler(request):
        return httpx2.Response(200,json={'id':'fake','model':'Qwen/Qwen3-8B','echo':os.environ['RISK_AGENT_API_KEY']})
    b,a,r,p=setup_live(tmp_path,bound,handler=handler)
    result=run_live_branch(r,b,Action.CONTINUE,a)
    assert result['y'] is None and a.session.failed
    for path in Path(result['directory']).rglob('*'):
        if path.is_file():assert os.environ['RISK_AGENT_API_KEY'].encode() not in path.read_bytes(),path


def test_cleanup_failure_retains_primary_execution_error(tmp_path,bound,monkeypatch):
    def handler(request):raise httpx2.ReadTimeout('offline primary timeout')
    b,a,r,p=setup_live(tmp_path,bound,handler=handler);original=a.acquire;cleanup=[]
    def bad():
        lease=original();cleanup.append(lease.model.client.close)
        def fail():raise RuntimeError('offline close failure')
        monkeypatch.setattr(lease.model.client,'close',fail);return lease
    monkeypatch.setattr(a,'acquire',bad)
    try:
        result=run_live_branch(r,b,Action.CONTINUE,a)
        assert result['status']=='INFRASTRUCTURE_CENSORING' and result['y'] is None
        assert result['exception_chain'] and result['resource_release']['cleanup_errors']
        assert 'ReadTimeout' in json.dumps(result['exception_chain'])
    finally:
        for close in cleanup:close()


def test_nested_direct_SDK_send_cannot_reuse_recording_context(tmp_path,bound):
    from risk_agent.intervention.pilot_mock_provider import PublicPilotMockProvider
    requests=[];nested_rejected=[];holder={};provider=PublicPilotMockProvider()
    def handler(request):
        requests.append(request)
        if len(requests)==1:
            with pytest.raises(Exception):
                holder['adapter'].models[0].client.chat.completions.create(model='Qwen/Qwen3-8B',messages=[{'role':'user','content':'bypass'}])
            nested_rejected.append(True)
        return provider(request)
    b,a,r,p=setup_live(tmp_path,bound,handler=handler);holder['adapter']=a
    result=run_live_branch(r,b,Action.CONTINUE,a)
    assert nested_rejected==[True] and result['status']=='VERIFIED'
    assert len(requests)==len(a.wire_records)==a.session.model_requests
