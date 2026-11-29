"""Fail-closed production SDK wiring; Day 4.1 admits only MockTransport.

The existing factory's code is reused with a per-call dependency namespace for
the HTTP constructor. No global monkeypatch, environment authorization or live
transport is installed. A future live gate must provide an independently reviewed
authorization verifier; this module cannot mint or accept live approval today.
"""
from __future__ import annotations

import contextvars
import copy
import hashlib
from importlib.metadata import version
from pathlib import Path
import ssl
import time
from datetime import datetime,timezone
import types
from dataclasses import dataclass
from typing import Any

import certifi
import httpx2
from risk_agent.agent import RecordingModel
from risk_agent.agent import agent_factory
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.monitoring.provider_response_audit import sanitize_audit_value

_RECORDED_REQUEST=contextvars.ContextVar('production_recorded_request',default=None)


@dataclass(frozen=True)
class MockProductionExecutionConfig:
    evidence_role: str='offline_fixture_not_formal'

    def __post_init__(self) -> None:
        if self.evidence_role!='offline_fixture_not_formal':raise ValueError('Mock admission cannot authorize live execution')


class ResourceLease:
    """Explicit ownership, idempotent close and non-masking cleanup receipts."""
    def __init__(self, model: Any, owned: bool=True) -> None:
        self.model=model;self.owned=owned;self.closed=False
        self.errors:list[dict[str,str]]=[]

    def close(self) -> None:
        if self.closed:return
        self.closed=True
        if self.owned:
            try:self.model.client.close()
            except BaseException as exc:
                self.errors.append({'resource':'provider_client','error_type':type(exc).__name__,
                                    'message':'owned client close failed; original execution error retained'})

    def close_stream(self, stream: Any) -> None:
        if stream is not None:
            try:stream.close()
            except BaseException as exc:
                self.errors.append({'resource':'agent_stream','error_type':type(exc).__name__,
                                    'message':'stream close failed; original execution error retained'})

    def receipt(self) -> dict:
        try:
            state=getattr(self.model.client,'is_closed',getattr(self.model.client,'closed',None))
            if callable(state):state=state()
        except BaseException as exc:
            state=None
            if not any(e['resource']=='client_state' for e in self.errors):
                self.errors.append({'resource':'client_state','error_type':type(exc).__name__,
                                    'message':'client closure could not be verified'})
        if self.owned and self.closed and state is not True and not self.errors:
            self.errors.append({'resource':'provider_client','error_type':'ClientStillOpen',
                                'message':'owned client close did not release the pool'})
        return {'owned':self.owned,'close_attempted':self.closed and self.owned,
                'closed':state,'cleanup_errors':copy.deepcopy(self.errors),
                'external_client_preserved':not self.owned}


class _MockSettings:
    def __init__(self, settings: RemoteModelSettings) -> None:self.settings=settings
    def __getattr__(self, key: str) -> Any:return getattr(self.settings,key)
    def resolve_ca_bundle(self) -> Path:return Path(certifi.where())
    def resolve_api_key(self) -> str:return 'offline-fixture-placeholder'


class ProductionAdapter:
    """A production factory/SDK path with an enforced, non-network backend."""
    def __init__(self, *, settings: RemoteModelSettings, worker_id: str,
                 transport: httpx2.MockTransport) -> None:
        if type(transport) is not httpx2.MockTransport:
            raise PermissionError('BLOCKED_BY_LIVE_GATE: only exact MockTransport is admitted')
        self.settings=settings
        self.worker=next(w for w in settings.workers if w.worker_id==worker_id)
        self.transport=transport
        self.http_clients:list[Any]=[];self.models:list[Any]=[]
        self.recorders:list[Any]=[]
        self.constructor_cleanup_failures:list[dict[str,str]]=[]
        self.wire_records:list[dict[str,Any]]=[]
        self._token=object()

    def identity(self) -> dict:
        return {'model_id':self.settings.model_id,'model_version':self.settings.model_version,
            'endpoint':self.worker.base_url,'endpoint_id':canonical_hash({'worker_id':self.worker.worker_id,'endpoint':self.worker.base_url}),
            'worker_id':self.worker.worker_id,'worker_runtime_version':None,
            'prompt_version':self.settings.prompt_version,
            'remote_identity_status':'DECLARED_NOT_LIVE_VERIFIED','worker_runtime_status':'BLOCKED_BY_LIVE_GATE',
            'sdk_version':version('openai'),'smolagents_version':version('smolagents'),
            'generation_config':{'seed':self.settings.inference['seed'],'temperature':self.settings.inference['temperature'],
                'max_tokens':self.settings.inference['max_tokens'],
                'extra_body':{'chat_template_kwargs':self.settings.inference['chat_template_kwargs']}},
            'transport_mode':'MockTransport','evidence_role':'offline_fixture_not_formal'}

    def validate_binding(self, binding: Any, root: Path) -> None:
        binding.validate(root);row=binding.record
        for key,value in [('model_id',self.settings.model_id),('model_version',self.settings.model_version),('worker_id',self.worker.worker_id)]:
            if row[key]!=value:raise PermissionError('production_identity_mismatch:'+key)
        frozen=RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
        expected=next(w for w in frozen.workers if w.worker_id==self.worker.worker_id)
        if self.worker.base_url!=expected.base_url:raise PermissionError('production_endpoint_identity_mismatch')
        payload=__import__('json').loads((binding.checkpoint.checkpoint_path/'agent/agent_state.json').read_text())['payload']
        if self.identity()['generation_config']!=payload['model']['generation']:
            raise PermissionError('production_generation_config_mismatch')

    def acquire(self) -> ResourceLease:
        """Capture each newly owned HTTP pool even if SDK initialization fails."""
        if self.models:raise PermissionError('Each branch requires its own adapter/client state')
        created=[]
        def guarded(request: Any):
            if _RECORDED_REQUEST.get() is not self._token:
                raise PermissionError('RecordingModel boundary required before SDK send')
            import json
            body=json.loads(request.content)
            started=time.perf_counter()
            row={'wire_request_index':len(self.wire_records)+1,
                'request_timestamp':datetime.now(timezone.utc).isoformat(),
                'sdk_messages_hash':canonical_hash(body.get('messages')),
                'sdk_tool_schema_hash':canonical_hash(body.get('tools')),
                'http_status':None,'wire_provider_request_id':None,'wire_provider_response_id':None,
                'raw_response_snapshot':None,'transport_error_type':None}
            try:
                response=self.transport.handle_request(request)
                response.read()
                row['http_status']=response.status_code
                row['wire_provider_request_id']=response.headers.get('x-request-id')
                try:snapshot=response.json()
                except (ValueError,UnicodeError):snapshot={'unparsed_body_sha256':hashlib.sha256(response.content).hexdigest()}
                row['raw_response_snapshot']=sanitize_audit_value(snapshot)
                row['wire_provider_response_id']=snapshot.get('id') if isinstance(snapshot,dict) else None
                return response
            except BaseException as exc:
                row['transport_error_type']=type(exc).__name__
                raise
            finally:
                row['response_timestamp']=datetime.now(timezone.utc).isoformat()
                row['request_latency']=time.perf_counter()-started
                self.wire_records.append(row)
        def http_client(settings: Any, ca: Path):
            context=agent_factory._ssl_context(ca)
            if context.verify_mode!=ssl.CERT_REQUIRED or not context.check_hostname:
                raise PermissionError('TLS verification must remain enabled')
            client=httpx2.Client(verify=context,trust_env=False,
                timeout=httpx2.Timeout(settings.request_timeout_seconds,connect=settings.connect_timeout_seconds),
                transport=httpx2.MockTransport(guarded))
            created.append(client);self.http_clients.append(client);return client
        original=agent_factory._create_openai_server_model
        # Same audited factory bytecode, isolated HTTP dependency injection. Original
        # module and frozen function/source stay untouched for concurrent callers.
        factory=types.FunctionType(original.__code__,{**original.__globals__,'_http_client':http_client},
            original.__name__,original.__defaults__,original.__closure__)
        try:
            model=factory(_MockSettings(self.settings),self.worker)
        except BaseException:
            for client in created:
                try:client.close()
                except BaseException as cleanup:
                    self.constructor_cleanup_failures.append({'resource':'http_pool_during_constructor',
                        'error_type':type(cleanup).__name__,'primary_exception_preserved':True})
            raise
        self.models.append(model)
        return ResourceLease(model,owned=True)

    def bind_recorder(self, recorder: RecordingModel) -> None:
        if not isinstance(recorder,RecordingModel) or recorder.underlying not in self.models:
            raise PermissionError('RecordingModel ownership mismatch')
        self.recorders.append(recorder)
        original=recorder.generate
        def recorded(this: Any,*args: Any,**kwargs: Any):
            marker=_RECORDED_REQUEST.set(self._token)
            try:return original(*args,**kwargs)
            finally:_RECORDED_REQUEST.reset(marker)
        recorder.generate=types.MethodType(recorded,recorder)

    def request_live(self, authorization: Any=None) -> None:
        raise PermissionError('BLOCKED_BY_LIVE_GATE: no live authorization verifier has been supplied')
