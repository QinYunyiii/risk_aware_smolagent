"""Existing production SDK factory under MockTransport, never live admission."""
import json
import ssl
from pathlib import Path

import certifi
import httpx2
import openai
import pytest
from smolagents.models import ChatMessage

from risk_agent.agent import RecordingModel, ModelRequestRejected
from risk_agent.agent import agent_factory
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.collection.day5_gate import expected_request_from_checkpoint
from risk_agent.intervention.model_backed_schema import Action, OfflineExecutionConfig
from risk_agent.intervention.model_backed_runner import ModelBackedInterventionRunner
from risk_agent.monitoring import BudgetState,RuntimeState,ProviderResponseAudit,ProviderAuditContext
from risk_agent.tools.calculation_tools import CalculatorTool
from model_backed_helpers import ROOT


def mocked_provider(monkeypatch,handler):
    settings=RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')
    worker=settings.workers[0];contexts=[];clients=[]
    monkeypatch.setattr(RemoteModelSettings,'resolve_api_key',lambda self:'offline-fixture-placeholder')
    monkeypatch.setattr(RemoteModelSettings,'resolve_ca_bundle',lambda self:Path(certifi.where()))
    def http_client(config,ca):
        context=agent_factory._ssl_context(ca)
        assert context.check_hostname and context.verify_mode==ssl.CERT_REQUIRED
        contexts.append(context)
        client=httpx2.Client(transport=httpx2.MockTransport(handler),verify=context,trust_env=False,
            timeout=httpx2.Timeout(config.request_timeout_seconds,connect=config.connect_timeout_seconds))
        clients.append(client);return client
    monkeypatch.setattr(agent_factory,'_http_client',http_client)
    provider=agent_factory._create_openai_server_model(settings,worker)
    return settings,worker,provider,clients,contexts


def response():
    return {'id':'offline-provider-response-1','object':'chat.completion','created':1,'model':'Qwen/Qwen3-8B',
        'choices':[{'index':0,'finish_reason':'tool_calls','message':{'role':'assistant','content':None,
            'tool_calls':[{'id':'mock-call-1','type':'function','function':{'name':'calculator','arguments':'{"expression":"2+2"}'}}]}}],
        'usage':{'prompt_tokens':23,'completion_tokens':12,'total_tokens':35}}


def test_real_sdk_request_and_response_audited_through_recording_model(tmp_path,monkeypatch):
    captured=[]
    def handler(request):
        captured.append((str(request.url),json.loads(request.content)))
        assert request.headers.get('authorization')=='Bearer offline-fixture-placeholder'
        return httpx2.Response(200,json=response(),headers={'x-request-id':'offline-request-1'})
    settings,worker,provider,clients,contexts=mocked_provider(monkeypatch,handler)
    runtime=RuntimeState(seed=1,budget=BudgetState(50000,12,900))
    audit=ProviderResponseAudit(tmp_path/'audit')
    context=ProviderAuditContext('mock_review','mock_task',1,worker.worker_id,settings.model_id,
        settings.model_version,worker.base_url,'offline_client_review')
    recording=RecordingModel(provider,runtime_state=runtime,max_model_calls=10,
        provider_audit=audit,provider_audit_context=context)
    messages=[ChatMessage(role='user',content=[{'type':'text','text':'Use the public calculator for 2+2.'}])]
    result=recording.generate(messages,tools_to_call_from=[CalculatorTool()])
    recording.record_parsing_outcome(result,parsing_status='success')
    provider.client.close()
    assert len(captured)==1 and clients[0].is_closed
    url,body=captured[0]
    assert url=='https://localhost:8000/v1/chat/completions'
    assert body['model']==settings.model_id and body['max_tokens']==1024
    assert body['seed']==20261118 and body['temperature']==0.0
    assert body['chat_template_kwargs']=={'enable_thinking':False}
    assert body['tools'][0]['function']['name']=='calculator'
    assert runtime.budget.tokens_used==35 and recording.model_calls_used==1
    rows=[json.loads(line) for line in audit.response_path.read_text().splitlines()]
    assert len(rows)==1 and rows[0]['provider_request_id']=='offline-request-1'
    assert rows[0]['provider_response_id']=='offline-provider-response-1'
    assert rows[0]['prompt_tokens']==23 and rows[0]['completion_tokens']==12
    assert rows[0]['input_hash']==recording.requests[0].input_hash
    assert 'offline-fixture-placeholder' not in audit.response_path.read_text()
    assert provider.client.max_retries==0 and provider.retryer.max_attempts==1
    assert provider.client.timeout.connect==30.0 and provider.client.timeout.read==120.0


@pytest.mark.parametrize('status',[401,429,503])
def test_sdk_http_failures_have_exactly_one_attempt_and_owned_cleanup(tmp_path,monkeypatch,status):
    requests=[]
    def handler(request):
        requests.append(1)
        return httpx2.Response(status,json={'error':{'message':'offline simulated failure','type':'fixture'}})
    settings,worker,provider,clients,contexts=mocked_provider(monkeypatch,handler)
    recording=RecordingModel(provider,runtime_state=RuntimeState(seed=1,budget=BudgetState(50000,12,900)),max_model_calls=10)
    with pytest.raises(openai.APIStatusError):
        try:recording.generate([ChatMessage(role='user',content='public fixture')])
        finally:provider.client.close()
    assert requests==[1] and clients[0].is_closed and recording.model_calls_used==1


def test_sdk_timeout_has_no_transport_or_sdk_retry(monkeypatch):
    requests=[]
    def handler(request):
        requests.append(1);raise httpx2.ReadTimeout('offline simulated timeout',request=request)
    settings,worker,provider,clients,contexts=mocked_provider(monkeypatch,handler)
    with pytest.raises(openai.APITimeoutError):
        try:provider.generate([{'role':'user','content':'public fixture'}])
        finally:provider.client.close()
    assert requests==[1] and clients[0].is_closed


def test_production_provider_still_rejected_by_offline_runner(tmp_path,monkeypatch):
    def forbidden(request):raise AssertionError('No request permitted')
    settings,worker,provider,clients,contexts=mocked_provider(monkeypatch,forbidden)
    runner=ModelBackedInterventionRunner(root=ROOT,output_directory=tmp_path/'runner')
    try:
        with pytest.raises(ValueError,match='offline fixture admission'):
            runner.run_checkpoint(None,Action.CONTINUE,provider,OfflineExecutionConfig())
    finally:provider.client.close()
    assert clients[0].is_closed


def test_existing_http_factory_keeps_certificate_checks_proxy_isolation_and_timeout(monkeypatch):
    settings=RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')
    captured={}
    def inspect(**kwargs):captured.update(kwargs);return object()
    monkeypatch.setattr(agent_factory.httpx2,'Client',inspect)
    agent_factory._http_client(settings,Path(certifi.where()))
    assert captured['verify'].check_hostname and captured['verify'].verify_mode==ssl.CERT_REQUIRED
    assert captured['trust_env'] is False
    assert captured['timeout'].connect==30.0 and captured['timeout'].read==120.0


@pytest.mark.parametrize('unsafe_layer',['sdk','smolagents'])
def test_recording_model_rejects_implicit_retry_configuration(monkeypatch,unsafe_layer):
    hits=[]
    def handler(request):hits.append(1);return httpx2.Response(200,json=response())
    settings,worker,provider,clients,contexts=mocked_provider(monkeypatch,handler)
    if unsafe_layer=='sdk':provider.client.max_retries=1
    else:provider.retryer.max_attempts=2
    try:
        with pytest.raises(ModelRequestRejected):
            RecordingModel(provider,runtime_state=RuntimeState(seed=1,budget=BudgetState(50000,12,900)),max_model_calls=10)
    finally:provider.client.close()
    assert not hits and clients[0].is_closed
