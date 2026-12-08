"""D9 production admission on the existing zero-retry, audited TLS transport."""
import copy
import json
import httpx2

from risk_agent.agent import ModelRequestRejected
from risk_agent.agent.agent_state_adapter import canonical_hash, serialize_chat_message
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.live_preflight import configuration_identity,tls_metadata,verify_server_identity
from risk_agent.intervention.live_production_adapter import LiveProductionAdapter
from .d9_admission import D9Batch
from risk_agent.collection.final_answer_contract import install_typed_wire,typed_wire_tools


def is_transient_failure(adapter) -> bool:
    """Only bounded service/transport failures, never identity/auth/audit denial."""
    if not adapter.wire_records:return False
    row=adapter.wire_records[-1]
    if '[REDACTED]' in json.dumps(row.get('raw_response_snapshot')):return False
    status=row.get('http_status')
    return (status==429 or (type(status) is int and 500<=status<=599)
        or (status is None and row.get('transport_error_type') in
            {'ReadTimeout','ReadError','WriteTimeout','WriteError','RemoteProtocolError'}))


class D9Provider(LiveProductionAdapter):
    def __init__(self,*,batch,binding,phase,transport=None):
        if type(batch) is not D9Batch or batch.active['binding'] is not binding:
            raise LiveAdmissionDenied('D9_parent_binding_required')
        if batch.offline!=(type(transport) is httpx2.MockTransport):
            raise LiveAdmissionDenied('D9_live_fixture_transport_mismatch')
        p=batch.active['phase']
        if p['name']!=phase or p['adapter'] is not None:raise LiveAdmissionDenied('D9_phase_adapter_replay')
        p['adapter']=self
        self.batch,self.root,self.binding,self.phase=batch,batch.root,binding,phase
        self.settings,self.session=batch.settings,p['session']
        self.action='CONTINUE' if phase=='source' else phase
        self.worker=next(w for w in self.settings.workers if w.worker_id=='worker-0')
        proof=batch.active['proof']
        self.server_evidence,self.server_verifier=proof['evidence'],proof['verifier']
        self._injected_transport,self._is_mock=transport,batch.offline
        self.http_clients=[];self.models=[];self.wire_records=[];self.constructor_cleanup_failures=[]
        self._recorder=None;self._agent=None;self._source_permit=False
        self._identity=configuration_identity(self.settings,'worker-0')
        self._source=(batch.active['source_runtime_budget'] if phase!='source' else
            dict(max_model_calls=3,model_calls_used=0,max_latency_seconds=180,latency_seconds_used=0))
        self._branch_started=self.session.started
        self.contract=batch.active['contract']
        self._validate()

    def _validate(self):
        self.batch.check()
        p=self.batch.active['phase']
        if p['adapter'] is not self or p['session'] is not self.session or p['name']!=self.phase:
            self.batch.abort();raise LiveAdmissionDenied('D9_client_session_scope_changed')
        self.session.check()
        if configuration_identity(self.settings,'worker-0')!=self._identity:
            self.batch.abort();raise LiveAdmissionDenied('D9_identity_changed')
        tls,context=tls_metadata(self.settings)
        verify_server_identity(self.server_evidence,self.server_verifier,self._identity,
            tls['ca_sha256'],self.session._utc_clock())
        return tls,context

    def acquire(self):
        lease=super().acquire()
        try:install_typed_wire(lease.model,self.contract);return lease
        except BaseException:lease.close();self.batch.abort();raise

    def bind_source_agent(self,agent):
        if self.phase!='source' or self._agent is not None or agent.memory.steps:
            raise LiveAdmissionDenied('D9_empty_source_required')
        self._agent=agent
        self._source_system=agent.memory.system_prompt.system_prompt
        self._schema=copy.deepcopy(typed_wire_tools(list(agent.tools.values()),self.contract))

    def bind_recorder(self,recorder):
        super().bind_recorder(recorder)
        original=recorder.generate
        def generate(messages,*args,**kwargs):
            self.batch.check()
            if self.batch.clock()-self.session.started>=self.session.authorization.maximum_wall_time:
                raise ModelRequestRejected('task_wall_clock_budget')
            if self.phase=='source':
                s=self.session
                if s.model_requests>=3:raise ModelRequestRejected('source_model_request_limit')
                if s.prompt_tokens+s.completion_tokens+9216>27648:raise ModelRequestRejected('source_token_limit')
                if self.batch.clock()-s.started>=180:raise ModelRequestRejected('source_wall_limit')
                agent=self._agent
                if (agent is None or agent.model is not recorder or recorder._contract_state!=recorder._NORMAL
                        or [serialize_chat_message(m) for m in messages]!=[serialize_chat_message(m) for m in agent.write_memory_to_messages()]
                        or [s.task for s in agent.memory.steps if type(s).__name__=='TaskStep']!=[self.binding.case.task.prompt]
                        or agent.memory.system_prompt.system_prompt!=self._source_system):
                    self.batch.abort();raise LiveAdmissionDenied('D9_source_public_prefix_changed')
                self._source_permit=True
            self._wire_tools=typed_wire_tools(kwargs.get('tools_to_call_from') or [],self.contract)
            try:return original(messages,*args,**kwargs)
            finally:self._source_permit=False
        recorder.generate=generate

    def _recorder_boundary_verified(self,recorder):
        if self.phase=='source':return self._source_permit and recorder._contract_state==recorder._NORMAL
        return super()._recorder_boundary_verified(recorder)

    def _send(self,request,backend):
        body=json.loads(request.content)
        if (self.models[0]._prepare_completion_kwargs is not self.models[0]._d7_wire_method
                or body.get('tools')!=self._wire_tools):
            self.batch.abort();raise LiveAdmissionDenied('D9_typed_wire_changed')
        if self.phase=='source' and self._wire_tools!=self._schema:
            self.batch.abort();raise LiveAdmissionDenied('D9_source_tool_schema_changed')
        return super()._send(request,backend)

    def identity(self):
        return {**super().identity(),'answer_contract_hash':self.contract.digest,
            'prompt_version':self.settings.prompt_version,'research_dataset_eligible':False,
            'evidence_role':'offline_fixture_not_formal' if self._is_mock else 'live_exploratory_expansion48_not_formal'}
