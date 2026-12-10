"""Owned SDK/Wire binding over the existing zero-retry production transport."""
from __future__ import annotations

import copy
import json
import types

from risk_agent.agent.agent_state_adapter import canonical_hash, serialize_chat_message
from risk_agent.collection.final_answer_contract import typed_wire_tools, wire_for_domain
from risk_agent.intervention import live_production_adapter as transport_core
from risk_agent.intervention.live_preflight import configuration_identity
from risk_agent.intervention.model_backed_runner import write_json
from risk_agent_d9.d9_provider import D9Provider
from risk_agent_epr.integration.harness import scoped
from risk_agent_epr.integration.planner import PlanGenerator, CandidateTool, planning_messages
from risk_agent_epr.integration.context import build_context
from risk_agent_epr.integration.context_budget import render_hash
from .admission import SingleTaskParent
from .contracts import require


class SingleTaskProvider(D9Provider):
    def __init__(self, *, parent, phase, transport=None):
        require(type(parent) is SingleTaskParent and parent.active is not None
            and parent.active['name'] == phase and parent.proof is not None, 'provider_parent_phase')
        # Reuse the D9 construction/body with a new *exact* parent type. This
        # does not weaken the old D9 or offline admission functions.
        parent.active['binding'] = parent.binding
        parent.active['proof'] = parent.proof
        parent.active['contract'] = parent.contract
        parent.active['phase'] = parent.active
        parent.active['source_runtime_budget'] = getattr(parent, 'source_runtime', None)
        # D9 constructor expects active['phase'] and active['binding']; restore
        # no legacy batch grant, action allowlist or admission identity.
        scoped(D9Provider.__init__, D9Batch=SingleTaskParent)(self,
            batch=parent, binding=parent.binding, phase=phase, transport=transport)
        parent.active.pop('phase')
        self.parent = parent
        if phase == 'source': self._source['max_latency_seconds'] = 90
        self._base_wire = wire_for_domain(parent.task.domain, parent.contract)
        self._expected_wire = self._base_wire
        self._dynamic_context = None

    def _validate(self):
        from risk_agent.intervention.live_preflight import tls_metadata, verify_server_identity
        parent = self.batch
        try:
            parent.check()
            p = parent.active
            require(p is not None and p['adapter'] is self and p['session'] is self.session
                and p['name'] == self.phase, 'provider_session_owner')
            require(parent.proof is not None, 'verified_identity_before_client')
            parent.preflight.verify(parent.binding, parent.proof)
            self.session.check()
            require(configuration_identity(self.settings,'worker-0') == self._identity, 'provider_identity_changed')
            tls, context = tls_metadata(self.settings)
            verify_server_identity(self.server_evidence,self.server_verifier,self._identity,tls['ca_sha256'],parent.utc())
            return tls, context
        except BaseException:
            parent.abort(); raise

    def bind_agent(self, agent, model):
        require(self._agent is None and any(model.underlying is m for m in self.models) and agent.model is model,
                'unbound_model_client_or_agent')
        self._agent = agent
        self.batch.active.update(agent=agent, runtime=model.live_runtime)
        original = agent.process_tool_calls
        def dispatch(this, message, memory):
            self.batch.check()
            p = self.batch.active; source = self.batch.source or {}
            count = sum(c.function.name != 'final_answer' for c in message.tool_calls or [])
            used = model.live_runtime.budget.tool_calls_used-source.get('tool_attempts',0)
            require(used+count <= p['caps']['tool_attempts'], 'phase_tool_limit')
            require(this.step_number-source.get('agent_steps',0) <= p['caps']['agent_steps'], 'phase_step_limit')
            yield from original(message, memory)
        agent.process_tool_calls = types.MethodType(dispatch, agent)

    def acquire(self):
        self.lease = super().acquire()
        return self.lease

    def require_owned_client(self, client, task):
        self._validate()
        require(any(client is m for m in self.models) and task is self.batch.task
            and client.client is self.models[0].client, 'arbitrary_or_offline_client')

    def bind_source_agent(self, agent):
        # bind_agent already registered ownership; preserve the D9 source checks.
        require(self.phase == 'source' and agent is self._agent and not agent.memory.steps, 'empty_source_required')
        self._source_system = agent.memory.system_prompt.system_prompt
        self._schema = copy.deepcopy(typed_wire_tools(list(agent.tools.values()), self.contract))

    def register_context(self, context, state):
        self._validate()
        p = self.batch.active
        require(self.phase == 'EPR' and self._dynamic_context is None
            and state.agent is self._agent and context.hashes['source_prefix_hash'] == self.batch.pair['source_prefix_hash']
            and context.view.view_hash == self.batch.manifest['task']['public_task_view_hash'], 'EPR_context_owner')
        authoritative, _, _ = build_context(public_task=self.contract.public_task, agent=state.agent,
            runtime=state.runtime, tools=list(state.agent.tools.values()), checkpoint_id=self.batch.checkpoint.checkpoint_id,
            budget=state.budget.frame(planning=True, sync=False))
        require(authoritative == context, "planning_projection_not_bound_to_restore")
        self._epr_budget = state.budget
        schema = PlanGenerator(self.root).bound_schema(authoritative)
        tools = [*state.agent.tools.values(), CandidateTool(schema)]
        self._expected_wire = typed_wire_tools(tools, self.contract)
        schema_hash = canonical_hash(schema)
        require(schema['properties']['checkpoint_id']['const'] == self.batch.checkpoint.checkpoint_id, 'dynamic_checkpoint_binding')
        self._dynamic_context = context
        p['context'], p['dynamic_schema'] = context.hashes, schema_hash
        write_json(self.batch.output/'actual_dynamic_schema.json', dict(
            checkpoint_id=self.batch.checkpoint.checkpoint_id, context_hash=context.hashes['context_hash'],
            candidate_schema_hash=schema_hash, wire_schema_hash=canonical_hash(self._expected_wire),
            schema=schema, recorded_before_candidate_send=True,
            synthetic_fixture=self.batch.offline))

    def bind_recorder(self, recorder):
        # The original transport ContextVar is still the one-shot send permit.
        super().bind_recorder(recorder)
        original = recorder.generate
        def generate(messages, *args, **kwargs):
            self._validate()
            require(self._agent is not None and self._agent.model is recorder, 'agent_not_bound')
            actual = [serialize_chat_message(m) for m in messages]
            current = self._agent.write_memory_to_messages()
            if self.phase == "EPR" and not self.wire_records:
                require(self._dynamic_context is not None, "dynamic_schema_not_registered")
                require(canonical_hash([serialize_chat_message(m) for m in current]) ==
                        self.batch.pair["source_prefix_hash"], "source_prefix_changed")
                current = planning_messages(self._dynamic_context)
            require(actual == [serialize_chat_message(m) for m in current], 'request_not_live_agent_memory')
            wire = typed_wire_tools(kwargs.get('tools_to_call_from') or [], self.contract)
            require(wire == self._expected_wire, 'dynamic_or_base_schema_mismatch')
            if self.phase == 'EPR':
                require(self._dynamic_context is not None and self.batch.active['dynamic_schema'] is not None,
                        'dynamic_schema_not_registered')
                require(self.batch.active['dynamic_schema'] == canonical_hash(PlanGenerator(self.root).bound_schema(self._dynamic_context))
                    and self.batch.active['context'] == self._dynamic_context.hashes, 'dynamic_schema_hash_or_context_changed')
                index = len(self.wire_records)
                expected = 'epr_candidate_plan' if index == 0 else 'final_answer'
                require(index < 2 and kwargs.get('tool_choice') == {'type':'function','function':{'name':expected}}, 'EPR_request_role_or_count')
            return original(messages, *args, **kwargs)
        recorder.generate = generate

    def _send(self, request, backend):
        require(self._recorder is not None and self._agent is not None, 'unbound_model_client')
        body = json.loads(request.content)
        require(body.get('tools') == self._expected_wire, 'actual_wire_schema_mismatch')
        if self.phase == 'EPR':
            allowed = {"model", "messages", "tools", "tool_choice", "max_tokens", "chat_template_kwargs",
                       "temperature", "seed", "stream"}
            require(set(body) <= allowed and render_hash(body) == self._epr_budget.wire_hash, 'unmetered_EPR_wire')
        return super()._send(request, backend)

    def identity(self):
        return {**super().identity(), 'evidence_role': 'SYNTHETIC_AUTH_FIXTURE_NOT_LIVE_AUTHORIZATION'
            if self._is_mock else 'live_d10c_single_task_engineering',
            'remote_identity_status':'SYNTHETIC_V2_IDENTITY_FIXTURE' if self._is_mock else 'LOCAL_ACCOUNT_CHALLENGE_TIME_V2_VERIFIED',
            'independent_server_attestation':False, 'research_dataset_eligible':False}
