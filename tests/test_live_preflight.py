from dataclasses import replace
import json
import socket
import ssl
import httpx2
import pytest

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.live_preflight import (build_b1_plan, dry_run, models_preflight,
    tls_metadata, verify_server_identity, configuration_identity)
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from live_gate_helpers import ROOT, session, evidence, FakeIdentityVerifier, no_live_network


@pytest.fixture(scope='module')
def bindings(tmp_path_factory):return load_pilot_bindings(ROOT,tmp_path_factory.mktemp('preflight_bindings')/'tasks')


@pytest.fixture
def settings():return RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')


def b0_session(tmp_path,b,settings):
    return session(tmp_path,b,settings,approval_scope='GATE_B0_MODELS_PREFLIGHT',permitted_actions=(),
        maximum_branch_count=0,maximum_model_requests=0,maximum_network_requests=1,
        maximum_prompt_tokens=0,maximum_completion_tokens=0)


def test_dry_run_offline_and_approval_still_blocked(tmp_path,settings):
    report=dry_run(ROOT,tmp_path/'dry')
    assert report['local_checks']=='PASS' and report['bindings_verified']==12
    assert report['real_network_requests']==report['real_qwen_calls']==0
    assert report['authorization_status']=='BLOCKED_BY_OPERATOR_APPROVAL'
    assert report['real_execution_authorized'] is report['live_gate_b_authorized'] is False
    assert not report['SDK_client_created'] and not report['nonce_consumed']


def test_first_public_retry_candidate_and_joint_source_bounds(bindings,settings):
    plan=build_b1_plan(ROOT,bindings,settings)
    assert plan['candidate_id']=='pilot_day4_01'
    limits=plan['combined_upper_bounds']
    assert limits['model_requests']==27 and limits['joint_prompt_plus_completion_tokens']==144849
    assert limits['completion_tokens']==27648
    assert plan['branch_order']==['CONTINUE','REPLAN','RETRY']
    assert plan['operator_budget_status']=='BLOCKED_BY_OPERATOR_BUDGET'


def test_B0_one_GET_no_generation_and_no_automatic_B1(tmp_path,bindings,settings):
    s=b0_session(tmp_path,bindings[0],settings);requests=[]
    def handler(request):
        requests.append((request.method,str(request.url)))
        return httpx2.Response(200,json={'data':[{'id':settings.model_id}]})
    result=models_preflight(s,settings,root=ROOT,binding=bindings[0],transport=httpx2.MockTransport(handler))
    assert result['http_status']==200 and not result['ready_to_execute_B1']
    assert result['client_closed'] is True
    assert requests==[('GET',s.authorization.endpoint+'/models')]
    with pytest.raises(LiveAdmissionDenied):models_preflight(s,settings,root=ROOT,binding=bindings[0],transport=httpx2.MockTransport(handler))
    assert len(requests)==1


@pytest.mark.parametrize('failure',['401','503','wrong_model','TLS','timeout','redirect'])
def test_B0_failure_no_retry_or_failover(tmp_path,bindings,settings,failure):
    s=b0_session(tmp_path,bindings[0],settings);requests=[]
    def handler(request):
        requests.append(request)
        if failure=='TLS':raise ssl.SSLError('offline TLS fixture')
        if failure=='timeout':raise httpx2.ConnectTimeout('offline timeout fixture')
        if failure in ('401','503'):return httpx2.Response(int(failure),json={'error':'fixture'})
        if failure=='redirect':return httpx2.Response(302,headers={'location':'https://different.invalid/v1/models'})
        return httpx2.Response(200,json={'data':[{'id':'different-model'}]})
    with pytest.raises(Exception):models_preflight(s,settings,root=ROOT,binding=bindings[0],transport=httpx2.MockTransport(handler))
    assert len(requests)==1 and s.failed


def test_B1_approval_cannot_authorize_B0_GET(tmp_path,bindings,settings):
    s=session(tmp_path,bindings[0],settings)
    with pytest.raises(LiveAdmissionDenied):models_preflight(s,settings,root=ROOT,binding=bindings[0],transport=httpx2.MockTransport(lambda r:None))
    assert s.requests==0


def test_missing_credentials_are_local_blockers(settings,monkeypatch):
    monkeypatch.delenv('RISK_AGENT_API_KEY')
    with pytest.raises(Exception):tls_metadata(settings)
    monkeypatch.setenv('RISK_AGENT_API_KEY','offline-fake-value')
    monkeypatch.setenv('RISK_AGENT_CA_BUNDLE','/nonexistent/offline-test-ca.pem')
    with pytest.raises(Exception):tls_metadata(settings)


def test_declared_identity_is_not_a_server_attestation(settings):
    e=evidence(settings,'worker-0');expected=configuration_identity(settings,'worker-0')
    from datetime import datetime,timezone
    with pytest.raises(LiveAdmissionDenied):verify_server_identity(e,None,expected,e.ca_sha256,datetime.now(timezone.utc))


def test_B0_commit_drift_after_approval_blocked_before_GET(tmp_path,bindings,settings,monkeypatch):
    from risk_agent.intervention import live_preflight
    s=b0_session(tmp_path,bindings[0],settings);calls=[]
    monkeypatch.setattr(live_preflight,'git_head',lambda root:'0'*40)
    with pytest.raises(LiveAdmissionDenied):
        models_preflight(s,settings,root=ROOT,binding=bindings[0],transport=httpx2.MockTransport(lambda req:calls.append(req)))
    assert not calls and s.requests==0


@pytest.mark.parametrize('primary_error',[False,True])
def test_B0_close_failure_cannot_mask_original_error(tmp_path,bindings,settings,monkeypatch,primary_error):
    s=b0_session(tmp_path,bindings[0],settings)
    def handler(request):
        if primary_error:raise httpx2.ReadTimeout('offline original preflight timeout')
        return httpx2.Response(200,json={'data':[{'id':settings.model_id}]})
    transport=httpx2.MockTransport(handler)
    def failed_close():raise RuntimeError('offline closing failure')
    monkeypatch.setattr(transport,'close',failed_close)
    expected=httpx2.ReadTimeout if primary_error else LiveAdmissionDenied
    with pytest.raises(expected) as error:
        models_preflight(s,settings,root=ROOT,binding=bindings[0],transport=transport)
    if primary_error:assert 'original preflight timeout' in str(error.value)
    assert s.failed
