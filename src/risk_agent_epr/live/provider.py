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
from risk_agent_epr.integration.planner import CandidateTool, planning_messages
from risk_agent_epr.integration.context import build_context
from risk_agent_epr.integration.context_budget import render_hash, wire_input, ContextBlocked
from risk_agent_epr.integration.recorder import ResultRecorder, CandidateAuditFailure
from .admission import SingleTaskParent
from .contracts import D17, D18, D19, epr_phase, require, planner_for, ROLE, remote_protocol, c6_protocol


class SingleTaskProvider(D9Provider):
    def _require(self,ok,reason):
        parent = getattr(self,'batch',None)
        if not ok and parent is not None and c6_protocol(parent.protocol):
            parent.abort()
        require(ok,reason)

    def __init__(self, *, parent, phase, transport=None):
        self._require(type(parent) is SingleTaskParent and parent.active is not None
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
        if epr_phase(parent.protocol,phase):
            self.action = 'EPR'
        if phase == 'source': self._source['max_latency_seconds'] = 90
        self._base_wire = wire_for_domain(parent.task.domain, parent.contract)
        self._expected_wire = self._base_wire
        self._dynamic_context = None
        self._window_admission = None
        if c6_protocol(parent.protocol):
            directory = parent.output/'context_windows'
            directory.mkdir(mode=0o700,exist_ok=True)
            self._window_recorder = ResultRecorder(directory)

    def _validate(self):
        from risk_agent.intervention.live_preflight import tls_metadata, verify_server_identity
        parent = self.batch
        try:
            parent.check()
            p = parent.active
            self._require(p is not None and p['adapter'] is self and p['session'] is self.session
                and p['name'] == self.phase, 'provider_session_owner')
            self._require(parent.proof is not None, 'verified_identity_before_client')
            parent.preflight.verify(parent.binding, parent.proof)
            self.session.check()
            self._require(configuration_identity(self.settings,'worker-0') == self._identity, 'provider_identity_changed')
            tls, context = tls_metadata(self.settings)
            verify_server_identity(self.server_evidence,self.server_verifier,self._identity,tls['ca_sha256'],parent.utc())
            return tls, context
        except BaseException:
            parent.abort(); raise

    def bind_agent(self, agent, model):
        self._require(self._agent is None and any(model.underlying is m for m in self.models) and agent.model is model,
                'unbound_model_client_or_agent')
        self._agent = agent
        self.batch.active.update(agent=agent, runtime=model.live_runtime)
        original = agent.process_tool_calls
        def dispatch(this, message, memory):
            self.batch.check()
            p = self.batch.active; source = self.batch.source or {}
            count = sum(c.function.name != 'final_answer' for c in message.tool_calls or [])
            used = model.live_runtime.budget.tool_calls_used-source.get('tool_attempts',0)
            if self.batch.protocol in (D18,D19) and self.phase in ('CONTINUE', 'REPLAN'):
                from risk_agent.agent import ModelRequestRejected
                from .d18 import TOOL_LIMIT
                steps = this.step_number - source['agent_steps']
                limit = p['caps']['tool_attempts']
                self._require(p['name'] == self.phase and not p['pending'] and not p['session'].failed
                              and 0 <= used <= limit and 0 < steps <= p['caps']['agent_steps']
                              and len(model.live_runtime.tool_history) == used + source['tool_attempts'],
                              'ordinary_phase_integrity')
                if used + count > limit:
                    # Reject the entire proposed call set before any tool can be dispatched.
                    self._require(bool(self.wire_records) and len(self.wire_records) == p["session"].model_requests,
                                  "ordinary_response_count")
                    last = self.wire_records[-1]["raw_response_snapshot"]
                    proposed = [c.function.name for c in message.tool_calls]
                    calls = last["choices"][0]["message"]["tool_calls"]
                    self._require(proposed == [c["function"]["name"] for c in calls], "ordinary_tool_binding")
                    write_json(self.batch.output/(self.phase + "_tool_limit.json"),
                               dict(phase=self.phase, reason=TOOL_LIMIT, used=used, limit=limit,
                                    proposed=proposed, step=this.step_number, response_hash=canonical_hash(last)))
                    raise ModelRequestRejected(TOOL_LIMIT)
            self._require(used+count <= p['caps']['tool_attempts'], 'phase_tool_limit')
            self._require(this.step_number-source.get('agent_steps',0) <= p['caps']['agent_steps'], 'phase_step_limit')
            yield from original(message, memory)
        agent.process_tool_calls = types.MethodType(dispatch, agent)

    def acquire(self):
        self.lease = super().acquire()
        return self.lease

    def require_owned_client(self, client, task):
        self._validate()
        self._require(any(client is m for m in self.models) and task is self.batch.task
            and client.client is self.models[0].client, 'arbitrary_or_offline_client')

    def bind_source_agent(self, agent):
        # bind_agent already registered ownership; preserve the D9 source checks.
        self._require(self.phase == 'source' and agent is self._agent and not agent.memory.steps, 'empty_source_required')
        self._source_system = agent.memory.system_prompt.system_prompt
        self._schema = copy.deepcopy(typed_wire_tools(list(agent.tools.values()), self.contract))

    @property
    def planner_type(self):
        if self.batch.protocol is D19:
            from .d19_wire import planner_class
            return planner_class(self.phase,self.batch.run_id)
        return planner_for(self.batch.protocol)

    def epr_provenance(self):
        return dict(evidence_role=ROLE if self.batch.offline else 'live_d10c_single_task_engineering',
                    real_qwen_calls=0 if self.batch.offline else len(self.wire_records))

    def register_context(self, context, state):
        self._validate()
        p = self.batch.active
        self._require(epr_phase(self.batch.protocol,self.phase) and self._dynamic_context is None
            and state.agent is self._agent and context.hashes['source_prefix_hash'] == self.batch.pair['source_prefix_hash']
            and context.view.view_hash == self.batch.manifest['task']['public_task_view_hash'], 'EPR_context_owner')
        builder = build_context
        if self.batch.protocol is D19:
            from .d19_wire import context_for,policy_for
            builder = context_for(policy_for(self.phase,self.batch.run_id))
        authoritative, prefix, _ = builder(public_task=self.contract.public_task, agent=state.agent,
            runtime=state.runtime, tools=list(state.agent.tools.values()), checkpoint_id=self.batch.checkpoint.checkpoint_id,
            budget=state.budget.frame(planning=True, sync=False))
        self._require(authoritative == context, "planning_projection_not_bound_to_restore")
        self._epr_budget = state.budget
        schema = self.planner_type(self.root).bound_schema(authoritative)
        if self.batch.protocol is D19:
            from .d19_roster import contract
            self._require(self.batch.manifest["epr_request_contract"]==contract(self.root),"d19_request_contract")
            self._prefix_ledger = prefix
            tools = [state.agent.tools["final_answer"],CandidateTool(schema)]
        elif self.batch.protocol in (D17, D18):
            from .d17 import request_contract
            self._require(self.batch.manifest["epr_request_contract"] == request_contract(self.batch.protocol), "d17_request_contract")
            self._prefix_ledger = prefix
            tools = [state.agent.tools["final_answer"], CandidateTool(schema)]
        else:
            tools = [*state.agent.tools.values(), CandidateTool(schema)]
        self._expected_wire = typed_wire_tools(tools, self.contract)
        schema_hash = canonical_hash(schema)
        self._require(schema['properties']['checkpoint_id']['const'] == self.batch.checkpoint.checkpoint_id, 'dynamic_checkpoint_binding')
        self._dynamic_context = context
        p['context'], p['dynamic_schema'] = context.hashes, schema_hash
        write_json(self.batch.output/(self.phase+'_dynamic_schema.json' if self.batch.protocol is D19 else 'actual_dynamic_schema.json'), dict(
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
            self._require(self._agent is not None and self._agent.model is recorder, 'agent_not_bound')
            actual = [serialize_chat_message(m) for m in messages]
            current = self._agent.write_memory_to_messages()
            if epr_phase(self.batch.protocol,self.phase) and not self.wire_records:
                self._require(self._dynamic_context is not None, "dynamic_schema_not_registered")
                self._require(canonical_hash([serialize_chat_message(m) for m in current]) ==
                        self.batch.pair["source_prefix_hash"], "source_prefix_changed")
                context = self._dynamic_context
                if self.batch.protocol is D19:
                    from .d19_wire import prepared
                    context = prepared(context,self._prefix_ledger.policy)
                elif self.batch.protocol is D18:
                    from risk_agent_epr.integration.d18_planner import prepare_context
                    context = prepare_context(context)
                elif self.batch.protocol is D17:
                    from risk_agent_epr.integration.d16_planner import projected_context
                    context = projected_context(context)
                current = planning_messages(context, self.planner_type(self.root).prompt if self.batch.protocol is D19 else self.planner_type.prompt)
            elif epr_phase(self.batch.protocol,self.phase) and self.batch.protocol is D19:
                from .d19_wire import final_wire
                current = final_wire(self._dynamic_context,self._prefix_ledger,self._agent,
                                     recorder.live_runtime,self.wire_records[0])
            elif epr_phase(self.batch.protocol,self.phase) and self.batch.protocol in (D17, D18):
                from .d17 import execution_messages
                current = execution_messages(self._dynamic_context, self._prefix_ledger, self._agent,
                                             recorder.live_runtime, self.wire_records[0])
            self._require(actual == [serialize_chat_message(m) for m in current], 'request_not_live_agent_memory')
            wire = typed_wire_tools(kwargs.get('tools_to_call_from') or [], self.contract)
            self._require(wire == self._expected_wire, 'dynamic_or_base_schema_mismatch')
            if epr_phase(self.batch.protocol,self.phase):
                self._require(self._dynamic_context is not None and self.batch.active['dynamic_schema'] is not None,
                        'dynamic_schema_not_registered')
                self._require(self.batch.active['dynamic_schema'] == canonical_hash(self.planner_type(self.root).bound_schema(self._dynamic_context))
                    and self.batch.active['context'] == self._dynamic_context.hashes, 'dynamic_schema_hash_or_context_changed')
                index = len(self.wire_records)
                expected = 'epr_candidate_plan' if index == 0 else 'final_answer'
                self._require(index < 2 and kwargs.get('tool_choice') == {'type':'function','function':{'name':expected}}, 'EPR_request_role_or_count')
            if not c6_protocol(self.batch.protocol):
                return original(messages, *args, **kwargs)
            self._require(self._window_admission is None,'C6_nested_window_admission')
            try:
                if not self.batch.offline or remote_protocol(self.batch.protocol):
                    self.batch.renderer_seal.check()
                requested = wire_input(messages,kwargs.get('tools_to_call_from') or [],self.contract,
                    recorder.underlying,kwargs.get('tool_choice','required'))
                try:
                    admitted = self.batch.context_meter.inspect(requested)
                except ContextBlocked as exc:
                    self._record_window('window_blocked',exc.receipt)
                    raise
                self._window_admission = admitted
                self._record_window('window_admitted',admitted)
                return original(messages,*args,**kwargs)
            finally:
                self._window_admission = None
        recorder.generate = generate

    def _record_window(self,kind,receipt):
        try:
            self._window_recorder.append(kind,dict(phase=self.phase,request_index=len(self.wire_records)+1,
                current_context_identity_hash=canonical_hash(self.batch.current_context_identity),
                renderer_binding=self.batch.manifest['context_identity'],synthetic_fixture=self.batch.offline,
                **receipt))
        except BaseException:
            self.batch.abort()
            raise

    def _send(self, request, backend):
        self._require(self._recorder is not None and self._agent is not None, 'unbound_model_client')
        body = json.loads(request.content)
        self._require(body.get('tools') == self._expected_wire, 'actual_wire_schema_mismatch')
        if epr_phase(self.batch.protocol,self.phase) or c6_protocol(self.batch.protocol):
            allowed = {"model", "messages", "tools", "tool_choice", "max_tokens", "chat_template_kwargs",
                       "temperature", "seed", "stream"}
            if not epr_phase(self.batch.protocol,self.phase):
                allowed.add('stop')
                self._require(body.get('stop') == ['Observation:', 'Calling tools:'],'C6_ordinary_stop_sequences_changed')
            self._require(set(body) <= allowed,'unexpected_wire_fields')
            if epr_phase(self.batch.protocol,self.phase):
                self._require(render_hash(body) == self._epr_budget.wire_hash, 'unmetered_EPR_wire')
        if not c6_protocol(self.batch.protocol):
            return super()._send(request,backend)
        admission = self._window_admission
        # Consume once before delegating, including when the transport raises.
        self._window_admission = None
        try:
            self._require(admission is not None and render_hash(body) == admission['wire_hash'],
                    'C6_unmetered_or_changed_wire')
            if not self.batch.offline or remote_protocol(self.batch.protocol):
                self.batch.renderer_seal.check()
            response = super()._send(request,backend)
            self.wire_records[-1]['context_admission'] = admission
            self.wire_records[-1]['context_wire'] = {k:body[k] for k in
                ('model','messages','tools','tool_choice','max_tokens','chat_template_kwargs')}
            usage = self.wire_records[-1]['raw_response_snapshot'].get('usage',{})
            self._require(type(usage.get('prompt_tokens')) is int and
                usage['prompt_tokens'] == admission['prompt_tokens'],'C6_prompt_usage_disagrees_with_renderer')
            self._record_window('window_sent',admission)
            return response
        except BaseException as exc:
            self.batch.abort()
            failures = CandidateAuditFailure(exc)
            failures.attempt('persist:C6_window_failure',lambda:self._record_window('window_send_failed',
                dict(admission or {},reason=type(exc).__name__)))
            failures.raise_if_failed()
            raise

    def identity(self):
        return {**super().identity(), 'evidence_role': 'SYNTHETIC_AUTH_FIXTURE_NOT_LIVE_AUTHORIZATION'
            if self._is_mock else 'live_d10c_single_task_engineering',
            'remote_identity_status':'SYNTHETIC_V2_IDENTITY_FIXTURE' if self._is_mock else 'LOCAL_ACCOUNT_CHALLENGE_TIME_V2_VERIFIED',
            'independent_server_attestation':False, 'research_dataset_eligible':False}
