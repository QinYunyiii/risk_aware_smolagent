"""Saved-Source admission on the existing strict, zero-retry SDK wire path."""
from __future__ import annotations

import json
import copy
from pathlib import Path
from typing import Any

import httpx2
from risk_agent.agent import ModelRequestRejected
from risk_agent.agent.agent_state_adapter import canonical_hash, serialize_chat_message
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.live_preflight import configuration_identity, tls_metadata, verify_server_identity
from risk_agent.intervention.live_production_adapter import LiveProductionAdapter
from .exploratory_admission import ExpansionBatchSession, expectations
from .exploratory_contract import SourceCaseBinding
from .exploratory_wire import PROFILE, install_json_answer_schema, assert_wire_profile, wire_tools


class ExploratoryProviderAdapter(LiveProductionAdapter):
    """Only the consumed new cohort scope can start a NORMAL Source recorder.

    HTTP dispatch, TLS peer checking, SDK retries, provider usage settlement and
    resource ownership are inherited without duplication. The old restored-only
    adapter's default remains VERIFIED. No fake checkpoint is used for Source.
    """
    def __init__(self, *, batch: ExpansionBatchSession, binding: SourceCaseBinding,
                 session: Any, phase: str, server_evidence: Any, server_verifier: Any,
                 checkpoint_path: Path | None = None, transport: httpx2.MockTransport | None = None) -> None:
        if type(batch) is not ExpansionBatchSession or type(binding) is not SourceCaseBinding:
            raise LiveAdmissionDenied('typed_expansion_binding_required')
        batch.assert_adapter(binding,session,phase)
        if (batch.offline != (type(transport) is httpx2.MockTransport)
                or (transport is not None and type(transport) is not httpx2.MockTransport)):
            raise LiveAdmissionDenied('fixture_and_live_transport_cannot_mix')
        if phase not in ('source','reference_continue') or ((phase == 'source') != (checkpoint_path is None)):
            raise LiveAdmissionDenied('expansion_phase_checkpoint_mismatch')
        leases = batch.active.setdefault('adapters',set())
        if phase in leases:
            raise LiveAdmissionDenied('expansion_phase_client_replayed')
        leases.add(phase)
        self.batch, self.phase, self.root, self.binding = batch, phase, batch.root, binding
        self.session, self.settings, self.action = session, batch.settings, 'CONTINUE'
        self.worker = next(w for w in self.settings.workers if w.worker_id == binding.case.worker_id)
        self.server_evidence, self.server_verifier = server_evidence, server_verifier
        self._injected_transport, self._is_mock = transport, batch.offline
        self.http_clients, self.models, self.wire_records, self.constructor_cleanup_failures = [], [], [], []
        self._recorder = None
        self._agent = None
        self._source_permit = False
        self._identity = configuration_identity(self.settings,self.worker.worker_id)
        self._checkpoint_path = checkpoint_path
        self._source = (json.loads((checkpoint_path/'manifest.json').read_text())['runtime_state']['budget_state']
            if checkpoint_path else dict(max_model_calls=10,model_calls_used=0,
                max_latency_seconds=900,latency_seconds_used=0))
        # One task clock for both phases, including local capture/restore time.
        self._branch_started = session.started
        if checkpoint_path:
            self._source = {**self._source,'latency_seconds_used':0}
        self._validate()

    def _validate(self):
        self.batch.assert_adapter(self.binding,self.session,self.phase)
        if not self.batch.offline:
            proof = self.batch.active['prerequisites']
            if self.server_evidence is not proof['evidence'] or self.server_verifier is not proof['verifier']:
                raise LiveAdmissionDenied('expansion_server_proof_not_sealed_to_task_session')
        expected = expectations(self.root,self.binding,self.settings,self.batch.commit)
        if any(getattr(self.session.authorization,k) != v for k,v in expected.items()):
            raise LiveAdmissionDenied('exploratory_binding_or_worker_changed')
        ident = configuration_identity(self.settings,self.worker.worker_id)
        frozen = RemoteModelSettings.from_yaml(self.root/'configs/remote_model_continue_v2_2.yaml')
        if ident != self._identity or ident != configuration_identity(frozen,self.worker.worker_id):
            raise LiveAdmissionDenied('exploratory_frozen_model_generation_changed')
        if self._checkpoint_path:
            manifest = json.loads((self._checkpoint_path/'manifest.json').read_text())
            identity = manifest['identity']
            if (identity['checkpoint_id'] != self.binding.checkpoint_ids[0]
                    or identity['run_id'] != self.binding.run_id or identity['task_id'] != self.binding.case.task.task_id
                    or identity['worker_id'] != self.worker.worker_id):
                raise LiveAdmissionDenied('exploratory_primary_checkpoint_binding_changed')
            payload = json.loads((self._checkpoint_path/'agent/agent_state.json').read_text())['payload']
            if payload['model']['generation'] != ident['generation_config']:
                raise LiveAdmissionDenied('exploratory_checkpoint_generation_changed')
        tls, context = tls_metadata(self.settings)
        verify_server_identity(self.server_evidence,self.server_verifier,ident,tls['ca_sha256'],self.session._utc_clock())
        return tls, context

    def acquire(self):
        lease = super().acquire()
        try:
            install_json_answer_schema(self.models[0])
            return lease
        except BaseException:
            lease.close()
            self.constructor_cleanup_failures.extend(lease.receipt()['cleanup_errors'])
            self.session.abort()
            raise

    def identity(self) -> dict:
        return {**super().identity(), 'final_answer_wire_profile': PROFILE}

    def _send(self, request, backend):
        assert_wire_profile(self.models[0])
        if json.loads(request.content).get('tools') != getattr(self, '_request_wire_tools', None):
            self.session.abort()
            raise LiveAdmissionDenied('exploratory_wire_tool_schema_changed')
        return super()._send(request, backend)

    def bind_source_agent(self, agent: Any) -> None:
        if self.phase != 'source' or self._agent is not None or agent.memory.steps:
            raise LiveAdmissionDenied('source_agent_must_be_empty_and_single_owner')
        self._agent = agent
        from risk_agent.agent.recording_model import _public_tool_schema
        self._source_schema = copy.deepcopy(_public_tool_schema(list(agent.tools.values())))
        self._source_system_prompt = agent.memory.system_prompt.system_prompt

    def bind_recorder(self, recorder: Any) -> None:
        super().bind_recorder(recorder)
        generated = recorder.generate
        def budgeted(messages,*args,**kwargs):
            self._request_wire_tools = wire_tools(kwargs.get('tools_to_call_from') or [])
            runtime = recorder._runtime_state
            if runtime.budget.max_tokens-runtime.budget.tokens_used < 8192+1024:
                raise ModelRequestRejected('token_budget')
            return generated(messages,*args,**kwargs)
        recorder.generate = budgeted
        if self.phase != 'source':
            return
        original = recorder.generate
        def generate(messages, *args, **kwargs):
            agent = self._agent
            if agent is None or agent.model is not recorder or recorder._contract_state != recorder._NORMAL:
                raise LiveAdmissionDenied('source_recorder_agent_or_contract_changed')
            actual = [serialize_chat_message(m) for m in messages]
            prepared = [serialize_chat_message(m) for m in agent.write_memory_to_messages()]
            goals = [getattr(s,'task',None) for s in agent.memory.steps if type(s).__name__ == 'TaskStep']
            if actual != prepared or goals != [self.binding.case.task.prompt]:
                raise LiveAdmissionDenied('source_goal_or_prepared_input_changed')
            from risk_agent.agent.recording_model import _public_tool_schema
            if (_public_tool_schema(kwargs.get('tools_to_call_from')) != self._source_schema
                    or agent.memory.system_prompt.system_prompt != self._source_system_prompt):
                raise LiveAdmissionDenied('source_tool_schema_changed')
            self._source_permit = True
            try:return original(messages,*args,**kwargs)
            finally:self._source_permit = False
        recorder.generate = generate

    def _recorder_boundary_verified(self, recorder: Any) -> bool:
        if self.phase == 'source':
            return self._source_permit and recorder._contract_state == recorder._NORMAL and self._agent.model is recorder
        return super()._recorder_boundary_verified(recorder)
