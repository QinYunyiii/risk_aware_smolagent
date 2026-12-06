"""48 saved Source attempts with one independent CONTINUE and public late CPs."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import types
from typing import Any

from smolagents.agents import AgentToolExecutionError
from smolagents.memory import ActionStep, ToolCall
from risk_agent.agent import AgentStateAdapter
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.benchmark import TaskEnvironment
from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.benchmark.schema import validate_identifier
from risk_agent.checkpoint import CheckpointIdentityV2, CheckpointManager
from risk_agent.intervention.model_backed_runner import publish_manifest, budget_rejection
from risk_agent.intervention.model_backed_safety import ActionSafetyGuard
from risk_agent.intervention.model_backed_schema import SafetyVeto
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.monitoring import BudgetState, RuntimeState, ExecutionMonitor, JsonlTraceWriter, ProviderAuditContext
from risk_agent.monitoring.provider_response_audit import ProviderResponseAudit
from .continue_acceptance import AcceptanceRecordingModel, ContinueAcceptanceRunner, read_jsonl
from .continue_gate import CheckpointAuditRecord, READONLY_REFRESH_POLICY
from .day5_gate import Day5GateRunner, TOOL_VERSION, checkpoint_inventory
from .decision_checkpoint import DecisionCheckpointCapture, DecisionCheckpointRejected
from .formal_audit import FormalProviderAudit, ContextWriter
from .formal_contract import write_once_json as write_json, RecordLog
from .formal_faults import FormalFaultConfig, FormalFaultInjector, create_formal_tools
from .formal_features import extract_decision_features
from .budget_boundary_audit import CheckpointableToolCallingAgent
from .exploratory_admission import ExpansionBatchSession
from .exploratory_contract import catalog_identity, load_contract, sha, MANIFEST
from .exploratory_provider import ExploratoryProviderAdapter
from .exploratory_restore import (ExpansionContinueRunner, bind_continue_context, probe_checkpoint, VERIFIER_PATH)
from .exploratory_sampling import PublicBoundary, PublicDecisionSampler


class ExploratoryCollector:
    """No alternate model path: fixtures and live both pass the production adapter.

    A session is consumed before any Source send. Additional snapshots observe
    the very same reference CONTINUE; they never start another rollout.
    """
    def __init__(self, *, root: Path, directory: Path, run_id: str,
                 batch: ExpansionBatchSession, preflight: Any, fixture_provider=None,
                 clock=time.monotonic) -> None:
        validate_identifier(run_id,'run_id')
        if batch.run_id != run_id or (fixture_provider is not None) != batch.offline:
            raise ValueError('exploratory_batch_mode_or_run_mismatch')
        if not batch.offline:
            from .exploratory_preflight import ExpansionPreflight
            if type(preflight) is not ExpansionPreflight or preflight.batch is not batch:
                raise ValueError('live_collector_requires_sealed_expansion_preflight')
        self.root, self.directory, self.run_id = root.resolve(), directory.resolve(), run_id
        self.directory.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.batch, self.preflight, self.fixture_provider, self.clock = batch, preflight, fixture_provider, clock
        self.config, self.manifest, self.cases = load_contract(self.root)
        self.settings = batch.settings
        self.tasks = {c.task.task_id:c.task for c in self.cases}
        self.experiment_id = self.config['cohort_id']
        self.flags = dict(formal_experiment=False,research_dataset_eligible=False,
            execution_mode='model_backed_smoke',controller_type='qwen3_model',offline_fixture=batch.offline,
            evidence_role='offline_fixture_not_formal' if batch.offline else 'live_exploratory_collection')
        self.audit = FormalProviderAudit(self.directory/'audit',flags=self.flags,
            experiment_id=self.experiment_id,tasks=self.tasks)
        self.manager = CheckpointManager(self.directory/'source/checkpoints')
        self.records = RecordLog(self.directory/'checkpoint_records.jsonl',run_id=run_id,experiment_id=self.experiment_id)
        write_json(self.directory/'run_manifest.json',dict(run_id=run_id,cohort_id=self.experiment_id,
            git_commit=batch.commit,sampling_manifest_sha256=sha(self.root/MANIFEST),budget=self.manifest['budget'],
            batch_scope_sha256=batch.digest,**self.flags))

    def _injector(self, case: Any, phase: str) -> FormalFaultInjector:
        return FormalFaultInjector(FormalFaultConfig.from_case(case.fault_case),trace_writer=ContextWriter(
            JsonlTraceWriter(self.directory/'internal'/case.task.task_id/(phase+'.jsonl')),
            dict(task_id=case.task.task_id,phase=phase,not_model_input=True,**self.flags)))

    def _factory(self, state: dict[str, Any], phase: str) -> Any:
        task, worker = state['case'].task, state['worker']
        def create(settings, worker, tools, runtime, **kwargs):
            transport = self.fixture_provider.transport(task.prompt,worker.worker_id,task.task_id) if self.fixture_provider else None
            adapter = ExploratoryProviderAdapter(batch=self.batch,binding=state['binding'],session=state['session'],
                phase=phase,server_evidence=state['proof']['evidence'],server_verifier=state['proof']['verifier'],
                checkpoint_path=Path(state['primary'].checkpoint_path) if phase != 'source' else None,transport=transport)
            state['adapters'].append(adapter)
            lease = adapter.acquire()
            state['leases'].append(lease)
            context = ProviderAuditContext(run_id=self.run_id,task_id=task.task_id,attempt_index=1,
                worker_id=worker.worker_id,model_id=settings.model_id,model_version=settings.model_version,
                endpoint=worker.base_url,phase='source' if phase == 'source' else 'continue')
            model = AcceptanceRecordingModel(lease.model,runtime=runtime,started=state['started'],clock=self.clock,
                max_context=8192,max_model_calls=10,provider_audit=self.audit,provider_audit_context=context)
            agent = CheckpointableToolCallingAgent(tools=tools,model=model,max_steps=10,verbosity_level=0,
                name=kwargs['agent_name'],description='Versioned lossless local benchmark Agent')
            if phase == 'source':adapter.bind_source_agent(agent)
            adapter.bind_recorder(model)
            state['models'].append(model)
            if phase != 'source':
                restore_calls = model.restore_model_calls_used
                def restore_cumulative_calls(value):
                    # The old capture invariant compares cumulative used and
                    # attempted counts. A restored recorder normally starts its
                    # local attempt count at zero. Project the already observed
                    # Source attempts into this new trajectory recorder once;
                    # executed_calls, request lists and all budgets stay intact.
                    if state['models'][0].attempted_calls != value:
                        raise ValueError('source_attempt_counter_not_observed')
                    restore_calls(value)
                    model.attempted_calls = value
                    write_json(state['task_root']/'restored_counter_projection.json',
                        dict(prior_observed_attempts=value,prior_executed_calls=model.prior_model_calls,
                             additional_requests=0,budget_reset=False))
                model.restore_model_calls_used = restore_cumulative_calls
            if phase == 'source':
                environment, injector = state['source_environment'], state['source_injector']
            else:
                environment, injector = state['continue_context']['environment'], state['continue_context']['fault_injector']
                state['continue_runtime'] = runtime
            guard = ActionSafetyGuard(runtime,injector,environment,agent)
            process = agent.process_tool_calls
            def guarded(this,message,memory_step):
                try:guard.preflight_batch(message.tool_calls or [],this._protected_tool_call_ids or set())
                except SafetyVeto:
                    state['safety_veto'] = True
                    memory_step.tool_calls = [ToolCall(name=c.function.name,arguments=c.function.arguments,id=c.id)
                                              for c in message.tool_calls or []]
                    memory_step.error = AgentToolExecutionError('Action safety veto before execution',this.logger)
                    if ProviderResponseAudit.request_id_for_message(message) is not None:
                        model.record_parsing_outcome(message,parsing_status='success',reason='action_safety_veto_before_tool_execution')
                    raise
                yield from process(message,memory_step)
            agent.process_tool_calls = types.MethodType(guarded,agent)
            if phase != 'source':
                resume = agent.resume
                def observed_resume(*args,**kw):
                    state['continue_resumed'] = True
                    stream = resume(*args,**kw)
                    try:
                        for event in stream:
                            try:self._observe(state,event,agent,model,environment,runtime,tools,injector,phase)
                            except BaseException:
                                state['observer_failed'] = True
                                raise
                            yield event
                    finally:stream.close()
                agent.resume = observed_resume
            return agent,model,lease.model
        return create

    def _observe(self,state: dict[str, Any],event: Any,agent: Any,model: Any,
                 environment: TaskEnvironment,runtime: RuntimeState,tools: list,
                 injector: FormalFaultInjector,phase: str) -> CheckpointAuditRecord | None:
        if not isinstance(event,ActionStep):return None
        # Only actual completed tool-action batches contribute, including tool
        # errors. Parser-only errors have no corresponding runtime operation.
        calls = tuple((c.name,c.arguments) for c in event.tool_calls or [] if c.name != 'final_answer')
        history_delta = runtime.tool_history[state['history_count']:]
        state['history_count'] = len(runtime.tool_history)
        attempted = bool(calls and history_delta)
        public_error = bool(attempted and event.error is not None)
        boundary = PublicBoundary(event.step_number,calls if attempted else (),public_error,
            public_error and 'no progress:' in str(event.error).lower(),
            bool(event.is_final_answer or any(c.name == 'final_answer' for c in event.tool_calls or [])))
        reasons = state['sampler'].observe(boundary)
        if not reasons:return None
        model.sync_wall()
        if model.model_calls_used >= 10:
            state['decisions'].append(dict(step=event.step_number,reasons=reasons,accepted=False,reason='model_budget_terminal'))
            return None
        n = state['sampler'].captures
        cp_id = state['binding'].checkpoint_ids[n]
        metadata = Day5GateRunner._runtime_metadata(runtime=runtime,model=model,tools=tools,fault_injector=injector)
        # A restored recorder only sums its new requests; checkpoint metadata
        # must retain the cumulative Source + reference prefix, like its runtime.
        requests = [r for m in state['models'] for r in m.requests if r.prompt_tokens is not None]
        metadata = replace(metadata,prompt_tokens_used=sum(r.prompt_tokens for r in requests),
            completion_tokens_used=sum(r.completion_tokens for r in requests))
        identity = CheckpointIdentityV2(experiment_id=self.experiment_id,run_id=self.run_id,
            task_run_id=f'{self.run_id}_{state["case"].task.task_id}_source',model_version=self.settings.model_version,
            worker_id=state['worker'].worker_id,prompt_version=self.settings.prompt_version,tool_version=TOOL_VERSION,
            verifier_version=ExpansionVerifier.version,verifier_content_hash=sha(self.root/VERIFIER_PATH),
            **catalog_identity(self.cases),controller_type='qwen3_model',execution_mode='model_backed_smoke',
            created_at=datetime.now(timezone.utc).isoformat())
        try:
            snapshot = DecisionCheckpointCapture().capture(event=event,agent=agent,manager=self.manager,
                checkpoint_id=cp_id,environment=environment,runtime_state=runtime,identity=identity,
                runtime_metadata=metadata,environment_metadata=Day5GateRunner._environment_metadata(runtime=runtime,event=event)).snapshot
        except DecisionCheckpointRejected as exc:
            state['decisions'].append(dict(step=event.step_number,reasons=reasons,accepted=False,reason=str(exc)))
            return None
        state['sampler'].captured()
        path = snapshot.checkpoint_path
        inventory = checkpoint_inventory(path)
        record = CheckpointAuditRecord(checkpoint_id=cp_id,checkpoint_path=str(path),
            task_id=state['case'].task.task_id,task_run_id=identity.task_run_id,worker_id=state['worker'].worker_id,
            schema_version=snapshot.manifest.schema_version,manifest_sha256=sha(path/'manifest.json'),
            artifact_count=len(snapshot.manifest.artifacts),inventory_file_count=len(inventory),
            step_number=event.step_number,next_step_number=event.step_number+1,model_calls_used=model.model_calls_used,
            tool_calls_used=runtime.budget.tool_calls_used,hashes=snapshot.manifest.hashes,
            all_hashes_verified=True,checkpoint_inventory=inventory)
        cp_root = state['task_root']/'checkpoints'/cp_id
        payload = json.loads((path/'agent/agent_state.json').read_text())['payload']
        projections = [dict(input_hash=r.input_hash,status=r.status,prompt_tokens=r.prompt_tokens,
            completion_tokens=r.completion_tokens,latency_seconds=r.latency_seconds) for r in requests]
        packet = extract_decision_features(agent_payload=payload,budget=runtime.budget.to_dict(),
            source_model_records=projections,source_tool_records=[h.to_dict() for h in runtime.tool_history])
        write_json(cp_root/'features.json',packet)
        probe = probe_checkpoint(manager=self.manager,checkpoint_id=cp_id,task=state['case'].task,
            worker=state['worker'],settings=self.settings,directory=cp_root/'local_probe',
            fault_factory=lambda:self._injector(state['case'],'probe_'+str(n)))
        write_json(cp_root/'restore_probe.json',probe)
        public = dict(checkpoint_id=cp_id,task_id=record.task_id,template_id=state['case'].task.template_id,
            trajectory_id=state['trajectory_id'],source_attempt_id=identity.task_run_id,split='train',
            capture_phase=phase,agent_step=event.step_number,completed_tool_batches=state['sampler'].batches,
            trigger_reasons=reasons,captured_at=datetime.now(timezone.utc).isoformat(),
            hashes=record.hashes,manifest_sha256=record.manifest_sha256,features_sha256=packet['features_sha256'],
            task_elapsed_seconds=self.clock()-state['started'],model_requests_at_cutoff=model.model_calls_used,
            cumulative_model_prefix_sha256=canonical_hash(projections),public_error=public_error,
            label_basis='primary_independent_continue' if n == 0 else 'observed_reference_suffix',
            independent_rollout=(n == 0),future_data_excluded=True,**self.flags)
        write_json(cp_root/'capture.json',public)
        self.records.append(public)
        state['captures'].append(dict(record=record,public=public,inventory=inventory,probe=probe))
        state['decisions'].append(dict(step=event.step_number,reasons=reasons,accepted=True,checkpoint_id=cp_id))
        return record

    def _source(self,state: dict[str, Any]) -> CheckpointAuditRecord | None:
        case, worker = state['case'],state['worker']
        task = case.task
        environment = TaskEnvironment(self.directory/'source/environments'/task.task_id,task)
        environment.reset()
        runtime = RuntimeState(seed=task.seed,budget=BudgetState(50000,12,900),
            tool_state={'protocol_id':self.config['protocol_id']})
        injector = self._injector(case,'source')
        state.update(source_environment=environment,source_runtime=runtime,source_injector=injector)
        monitor = ExecutionMonitor(writer=JsonlTraceWriter(state['task_root']/'source_tools.jsonl'),
            runtime_state=runtime,experiment_id=self.experiment_id,run_id=self.run_id,task_id=task.task_id,
            template_id=task.template_id,instance_id=task.instance_id,worker_id=worker.worker_id,
            model_id=self.settings.model_id,model_version=self.settings.model_version,prompt_version=self.settings.prompt_version,
            tool_version=TOOL_VERSION,environment_id='source:'+task.task_id,additional_context=self.flags)
        tools = create_formal_tools(environment=environment,monitor=monitor,fault_injector=injector)
        agent,model,_ = self._factory(state,'source')(self.settings,worker,tools,runtime,
            max_steps=10,max_model_calls=10,agent_name='frozen_continue_source')
        state['source_started'] = True
        stream = agent.run(task.prompt,stream=True)
        try:
            for event in stream:
                primary = self._observe(state,event,agent,model,environment,runtime,tools,injector,'source')
                if primary:return primary
            return None
        finally:
            stream.close()
            write_json(state['task_root']/'source_agent_state.json',AgentStateAdapter.capture(agent).to_dict())
            write_json(self.directory/'internal'/task.task_id/'source_runtime.json',runtime.to_dict())
            # Each phase owns its pool; Source cannot send after it is closed.
            state['leases'][0].close()
            if state['leases'][0].receipt()['cleanup_errors']:
                raise ValueError('source_pool_release_failed')

    def _continue(self,state: dict[str, Any]) -> dict:
        self.batch.enter_continue(state['binding'],state['session'],state['primary'].checkpoint_id)
        runner = ExpansionContinueRunner(settings=self.settings,tasks=list(self.tasks.values()),
            run_directory=self.directory/'continue',checkpoint_run=self.directory/'source',run_id=self.run_id,
            experiment_id=self.experiment_id,research_flags=self.flags,
            audit_valid=lambda:self._audit_complete(state['case'].task.task_id)['complete'],
            replay_policy=READONLY_REFRESH_POLICY,protocol_id=self.config['protocol_id'],
            agent_factory=self._factory(state,'reference_continue'),clock=self.clock,
            fault_injector_factory=lambda audit,path:self._injector(state['case'],'reference_continue'))
        def context(kwargs,tools):state['continue_context'] = kwargs
        bind_continue_context(runner,self.root,self.cases,context)
        return runner.run_checkpoint(audit=state['primary'],worker=state['worker'],branch_attempt_index=1)

    _audit_complete = ContinueAcceptanceRunner._audit_complete

    def run_task(self, task_id: str) -> dict:
        # Preflight has its own finite envelope. It does not spend or restart the
        # original Source/CONTINUE 900-second task allowance.
        next_binding = self.batch.bindings[self.batch.index]
        if next_binding.case.task.task_id != task_id:
            self.batch.abort()
            raise LiveAdmissionDenied('expansion_task_out_of_order')
        try:proof = self.preflight(next_binding,900)
        except BaseException as exc:
            self.batch.abort()
            failed = dict(task_id=task_id,template_id=next_binding.case.task.template_id,
                domain=next_binding.case.task.domain.value,worker_id=next_binding.case.worker_id,
                planned_fault_type=next_binding.case.fault_case['fault_type'],checkpoints=[],y_continue=None,
                status='PREFLIGHT_CENSORING',batch_must_stop=True,error_type=type(exc).__name__,
                resources_released=None,source_attempted=False,**self.flags)
            write_json(self.directory/'tasks'/task_id/'task_result.json',failed)
            return failed
        binding, session = self.batch.open_task(task_id,prerequisites=proof)
        task_root = self.directory/'tasks'/task_id
        task_root.mkdir(parents=True,exist_ok=False)
        state = dict(binding=binding,session=session,case=binding.case,
            worker=next(w for w in self.settings.workers if w.worker_id == binding.case.worker_id),
            started=session.started,task_root=task_root,leases=[],adapters=[],models=[],captures=[],
            sampler=PublicDecisionSampler(),history_count=0,safety_veto=False,
            trajectory_id=self.run_id+':'+task_id,
            decisions=JsonlTraceWriter(task_root/'sampling_decisions.jsonl'))
        result = dict(task_id=task_id,template_id=binding.case.task.template_id,worker_id=binding.case.worker_id,
            domain=binding.case.task.domain.value,planned_fault_type=binding.case.fault_case['fault_type'],
            checkpoints=[],y_continue=None,status='NOT_APPLICABLE',batch_must_stop=False,**self.flags)
        try:
            # Proof is checked by the actual wire adapter, not a YAML assertion.
            state['proof'] = proof
            state['primary'] = self._source(state)
            if state['primary']:
                source_hash = state['source_environment'].state_hash()
                runtime_hash = canonical_hash(state['source_runtime'].to_dict())
                component = self._continue(state)
                if state.get('observer_failed'):
                    raise ValueError('capture_or_restore_observer_failed')
                result['component'] = component
                result['source_unchanged'] = (source_hash == state['source_environment'].state_hash()
                    and runtime_hash == canonical_hash(state['source_runtime'].to_dict()))
                if not result['source_unchanged']:raise ValueError('source_mutated_by_continue')
                empty_budget_suffix = (component['termination'] == 'budget_exhaustion'
                    and component['model_requests_added'] == 0 and all(component['restore_hashes'].values())
                    and component['checkpoint_immutable'] and not component['tool_replay_detected'])
                if empty_budget_suffix:
                    result.update(status='BUDGET_EXHAUSTION_UNLABELLED',y_continue=None)
                elif component['y_continue'] is None or not component['complete_chain']:
                    raise ValueError('continue_censored_or_integrity_incomplete')
                else:
                    result.update(y_continue=component['y_continue'],status='VERIFIED_SUCCESS' if component['y_continue'] else 'VERIFIED_TASK_FAILURE')
        except SafetyVeto:
            result.update(status='SAFETY_VETO',y_continue=None)
        except BaseException as exc:
            if budget_rejection(exc) and not session.failed:
                result.update(status='BUDGET_EXHAUSTION_UNLABELLED',y_continue=None)
            else:
                result.update(status='INFRASTRUCTURE_CENSORING',y_continue=None,batch_must_stop=True,
                    error_type=type(exc).__name__,error_reason=str(exc) if isinstance(exc,(ValueError,LiveAdmissionDenied)) else 'see private provider audit')
                self.batch.abort()
        finally:
            errors = []
            for lease in state['leases']:
                lease.close()
                errors.extend(lease.receipt()['cleanup_errors'])
            for adapter in state['adapters']:
                try:
                    write_json(task_root/('wire_'+adapter.phase+'.json'),adapter.wire_records)
                    write_json(task_root/('provider_identity_'+adapter.phase+'.json'),adapter.identity())
                except BaseException as exc:
                    errors.append(dict(resource='wire_audit_persistence',error_type=type(exc).__name__))
            result['resources_released'] = not errors
            write_json(task_root/'resource_release.json',dict(owned_clients=len(state['leases']),all_closed=not errors,errors=errors))
            if not errors:
                try:self.audit.release_aborted(task_id)
                except BaseException as exc:
                    result.update(batch_must_stop=True,audit_release_error_type=type(exc).__name__)
            else:result['batch_must_stop'] = True
        requests = [r for m in state['models'] for r in m.requests if r.prompt_tokens is not None]
        audit = self._audit_complete(task_id)
        result['provider_audit'] = audit
        if state['models'] and (not audit['complete'] or audit['provider_events'] != sum(m.executed_calls for m in state['models'])):
            result.update(batch_must_stop=True,status='INFRASTRUCTURE_CENSORING',y_continue=None)
        # Validate the whole task before publishing ANY derived label. A late
        # integrity, quota or cleanup error must not leave earlier binary labels.
        for item in state['captures']:
            r = item['record']
            following = [q for q in requests if q.model_calls_used_before == r.model_calls_used]
            if (checkpoint_inventory(Path(r.checkpoint_path)) != item['inventory']
                    or (following and following[0].input_hash != r.hashes['next_model_input_hash'])):
                result['batch_must_stop'] = True
        runtime = state.get('continue_runtime',state.get('source_runtime'))
        tools = runtime.budget.tool_calls_used if runtime else 0
        wall = self.clock()-state['started']
        result['cost'] = dict(model_requests=session.model_requests,prompt_tokens=session.prompt_tokens,
            completion_tokens=session.completion_tokens,joint_tokens=session.prompt_tokens+session.completion_tokens,
            tool_calls=tools,provider_wall_seconds=session.compute_seconds,task_wall_seconds=wall)
        if result['batch_must_stop']:self.batch.abort()
        else:
            try:self.batch.finish_task(session,tool_calls=tools,wall=wall)
            except BaseException as exc:
                result.update(batch_must_stop=True,error_type=type(exc).__name__)
        if result['batch_must_stop']:
            result.update(status='INFRASTRUCTURE_CENSORING',y_continue=None)
        result['session_receipt'] = session.receipt()
        result['source_attempted'] = state.get('source_started',False)
        result['independent_continue_started'] = state.get('continue_resumed',False)
        for item in state['captures']:
            record = item['record']
            following = [r for r in requests if r.model_calls_used_before == record.model_calls_used]
            actual = following[0].input_hash if following else None
            exact = actual == record.hashes['next_model_input_hash']
            label = dict(checkpoint_id=record.checkpoint_id,label_basis=item['public']['label_basis'],
                reference_suffix_y=result['y_continue'] if exact else None,
                actual_next_model_input_hash=actual,actual_next_input_exact=exact,
                missing_input_reason=None if following else 'no_following_provider_request',
                independently_resumed=item['public']['independent_rollout'] and state.get('continue_resumed',False),status=result['status'])
            write_json(task_root/'checkpoints'/record.checkpoint_id/'label_join.json',label)
            result['checkpoints'].append({**item['public'],**label})
        write_json(task_root/'task_result.json',result)
        return result

    def run(self) -> dict:
        rows = []
        for binding in self.batch.bindings:
            row = self.run_task(binding.case.task.task_id)
            rows.append(row)
            if row['batch_must_stop']:break
        if len(rows) == 48 and not self.batch.failed:self.batch.close()
        summary = dict(status='PASS' if self.batch.closed and not self.batch.failed else 'BLOCKED_OR_PARTIAL',
            tasks=rows,source_attempts=sum(r['source_attempted'] for r in rows),checkpoint_count=sum(len(r['checkpoints']) for r in rows),
            independent_task_count=len({r['task_id'] for r in rows}),
            template_clusters=len({r['template_id'] for r in rows}),
            independent_continue_rollouts=sum(r.get('independent_continue_started',False) for r in rows),
            maximum_independent_tasks=48,shared_suffix_labels_are_independent=False,**self.flags)
        write_json(self.directory/'results.json',summary)
        from .exploratory_quality import quality_report
        quality_report(self.directory,summary)
        publish_manifest(self.directory)
        return summary
