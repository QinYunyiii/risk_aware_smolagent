"""D7-only Source/CONTINUE adapter on the existing zero-retry wire transport."""
import copy,json
from risk_agent.agent import ModelRequestRejected
from risk_agent.agent.agent_state_adapter import serialize_chat_message,canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_production_adapter import LiveProductionAdapter
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.live_preflight import configuration_identity,tls_metadata,verify_server_identity
import httpx2
from .d7_admission import D7Session,D7Binding
from .final_answer_contract import install_typed_wire,typed_wire_tools
from .answer_contracts import PROFILE


class D7ProviderAdapter(LiveProductionAdapter):
    def __init__(self,*,batch,binding,session,phase,server_evidence,server_verifier,checkpoint_path=None,transport=None):
        if type(batch) is not D7Session or type(binding) is not D7Binding:raise LiveAdmissionDenied('d7_typed_parent_required')
        batch.assert_adapter(binding,session,phase)
        if (phase=='source')!=(checkpoint_path is None):raise LiveAdmissionDenied('d7_phase_checkpoint_mismatch')
        if batch.offline!=(type(transport) is httpx2.MockTransport):raise LiveAdmissionDenied('d7_fixture_live_mix')
        if phase in batch.active['adapters']:raise LiveAdmissionDenied('d7_phase_client_replay')
        batch.active['adapters'].add(phase)
        self.batch,self.root,self.binding,self.settings=batch,batch.root,binding,batch.settings
        self.session,self.phase,self.action=session,phase,'CONTINUE'
        self.worker=next(w for w in self.settings.workers if w.worker_id==binding.case.worker_id)
        self.server_evidence,self.server_verifier=server_evidence,server_verifier
        self._injected_transport,self._is_mock=transport,batch.offline
        self.http_clients=[];self.models=[];self.wire_records=[];self.constructor_cleanup_failures=[]
        self._recorder=self._agent=None;self._source_permit=False
        self._identity=configuration_identity(self.settings,self.worker.worker_id)
        self._checkpoint_path=checkpoint_path
        self._source=json.loads((checkpoint_path/'manifest.json').read_text())['runtime_state']['budget_state'] if checkpoint_path else dict(max_model_calls=10,model_calls_used=0,max_latency_seconds=180,latency_seconds_used=0)
        # Preserve checkpoint budget fields. The offset prevents charging the
        # same Source latency twice; the global session deadline is unchanged.
        self._branch_started=session.started+(self._source['latency_seconds_used'] if checkpoint_path else 0)
        self._validate()

    def _validate(self):
        self.batch.assert_adapter(self.binding,self.session,self.phase)
        if not self.batch.offline:
            proof=self.batch.active['prerequisites']
            if self.server_evidence is not proof['evidence'] or self.server_verifier is not proof['verifier']:
                raise LiveAdmissionDenied('d7_identity_proof_not_sealed_to_preflight')
        ident=configuration_identity(self.settings,self.worker.worker_id)
        base=configuration_identity(RemoteModelSettings.from_yaml(self.root/'configs/remote_model_continue_v2_2.yaml'),self.worker.worker_id)
        if ident!=self._identity or any(ident[k]!=v for k,v in base.items() if k!='prompt_version'):
            raise LiveAdmissionDenied('d7_generation_or_identity_changed')
        if self._checkpoint_path:
            m=json.loads((self._checkpoint_path/'manifest.json').read_text());identity=m['identity']
            if identity['checkpoint_id']!=self.binding.checkpoint_ids[0] or identity['run_id']!=self.binding.run_id or identity['worker_id']!=self.worker.worker_id or identity['task_id']!=self.binding.case.task.task_id:
                raise LiveAdmissionDenied('d7_checkpoint_binding_changed')
        tls,context=tls_metadata(self.settings)
        verify_server_identity(self.server_evidence,self.server_verifier,ident,tls['ca_sha256'],self.session._utc_clock())
        return tls,context

    def acquire(self):
        lease=super().acquire()
        try:install_typed_wire(lease.model,self.batch.contract);return lease
        except BaseException:
            lease.close();self.constructor_cleanup_failures.extend(lease.receipt()['cleanup_errors']);self.session.abort();raise

    def identity(self):return {**super().identity(),'answer_contract_hash':self.batch.contract.digest,'answer_profile':PROFILE,'research_dataset_eligible':False}

    def bind_source_agent(self,agent):
        if self.phase!='source' or self._agent is not None or agent.memory.steps:raise LiveAdmissionDenied('d7_empty_source_required')
        from risk_agent.agent.recording_model import _public_tool_schema
        self._agent=agent;self._source_schema=copy.deepcopy(_public_tool_schema(list(agent.tools.values())))
        self._source_system=agent.memory.system_prompt.system_prompt

    def bind_recorder(self,recorder):
        super().bind_recorder(recorder)
        original=recorder.generate
        def generate(messages,*args,**kwargs):
            try:self.batch.active['budget'].reserve_send()
            except LiveAdmissionDenied as exc:
                self.batch.active['phase_budget_failure']=str(exc)
                raise ModelRequestRejected('source_phase_budget') from exc
            self._request_wire_tools=typed_wire_tools(kwargs.get('tools_to_call_from') or [],self.batch.contract)
            runtime=recorder._runtime_state
            if runtime.budget.max_tokens-runtime.budget.tokens_used<9216:raise ModelRequestRejected('token_budget')
            if self.phase=='source':
                from risk_agent.agent.recording_model import _public_tool_schema
                a=self._agent
                if (a is None or a.model is not recorder or recorder._contract_state!=recorder._NORMAL
                    or [serialize_chat_message(m) for m in messages]!=[serialize_chat_message(m) for m in a.write_memory_to_messages()]
                    or [s.task for s in a.memory.steps if type(s).__name__=='TaskStep']!=[self.binding.case.task.prompt]
                    or _public_tool_schema(kwargs.get('tools_to_call_from'))!=self._source_schema or a.memory.system_prompt.system_prompt!=self._source_system):
                    raise LiveAdmissionDenied('d7_source_public_input_changed')
                self._source_permit=True
            try:return original(messages,*args,**kwargs)
            finally:self._source_permit=False
        recorder.generate=generate

    def _recorder_boundary_verified(self,recorder):
        if self.phase=='source':return self._source_permit and recorder._contract_state==recorder._NORMAL and self._agent.model is recorder
        return super()._recorder_boundary_verified(recorder)

    def _send(self,request,backend):
        model=self.models[0]
        if (model._prepare_completion_kwargs is not model._d7_wire_method or json.loads(request.content).get('tools')!=self._request_wire_tools or
                canonical_hash(self._request_wire_tools)!=self.batch.expected_wire_schema_hash):
            self.session.abort();raise LiveAdmissionDenied('d7_wire_contract_changed')
        return super()._send(request,backend)
