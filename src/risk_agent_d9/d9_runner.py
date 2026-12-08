"""One production entry for D9 Source and independently restored paired actions."""
from dataclasses import replace
from datetime import datetime, timezone
import copy
import hashlib
import json
from pathlib import Path
import time
import types

from smolagents.memory import ActionStep
from risk_agent.agent import AgentStateAdapter, ModelRequestRejected
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark import TaskEnvironment
from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.checkpoint import CheckpointIdentityV2, CheckpointManager
from risk_agent.monitoring import BudgetState, RuntimeState
from risk_agent.intervention import model_backed_runner as engine
from risk_agent.intervention.model_backed_actions import public_retry_target
from risk_agent.intervention.model_backed_schema import Action, CheckpointInput, SafetyVeto
from risk_agent.intervention.model_backed_safety import ActionSafetyGuard
from risk_agent.collection.budget_boundary_audit import CheckpointableToolCallingAgent
from risk_agent.collection.continue_acceptance import AcceptanceRecordingModel
from risk_agent.collection.day5_gate import Day5GateRunner, TOOL_VERSION, checkpoint_inventory
from risk_agent.collection.decision_checkpoint import DecisionCheckpointCapture
from risk_agent.collection.formal_faults import FormalFaultConfig, FormalFaultInjector, create_formal_tools
from risk_agent.collection.formal_features import extract_decision_features
from risk_agent.collection.final_answer_contract import (ContractFinalAnswerTool, AnswerStop, bind_answer_guard,
    prompt_templates, typed_wire_tools)
from .d9_admission import D9Batch,TransientServiceFailure
from .d9_provider import D9Provider,is_transient_failure
from risk_agent.monitoring import JsonlTraceWriter


def scoped(fn,**changes):
    result=types.FunctionType(fn.__code__,{**fn.__globals__,**changes},fn.__name__,fn.__defaults__,fn.__closure__)
    result.__kwdefaults__=fn.__kwdefaults__
    return result


class PublicSampler:
    """One outcome-blind CP at a fully settled public business-tool boundary."""
    def __init__(self):
        self.last_step=0;self.attempts=0;self.seen=set();self.seen_args=set();self.selected=False

    def observe(self,event,history):
        if not isinstance(event,ActionStep):return []
        if event.step_number<=self.last_step:raise ValueError('D9_boundary_replay')
        self.last_step=event.step_number
        if event.is_final_answer or any(c.name=='final_answer' for c in event.tool_calls or []):return []
        if not event.tool_calls or not history or self.selected:return []
        self.attempts+=len(history)
        signatures=[canonical_hash(dict(name=h.tool_name,args=h.tool_arguments,result=h.tool_result)) for h in history]
        repeated=any(s in self.seen for s in signatures) or len(set(signatures))<len(signatures)
        self.seen.update(signatures)
        args=[canonical_hash(dict(name=h.tool_name,args=h.tool_arguments)) for h in history]
        repeated_args=any(s in self.seen_args for s in args) or len(set(args))<len(args)
        self.seen_args.update(args)
        reasons=[]
        if event.error is not None:reasons.append('first_public_tool_error')
        if repeated_args:reasons.append('repeated_public_tool_arguments')
        if repeated:reasons.append('repeated_public_observation')
        if event.error and 'No progress:' in str(event.error):reasons.append('visible_no_progress')
        if self.attempts>=2:reasons.append('fixed_2_business_tool_attempts')
        if reasons:self.selected=True
        return reasons


def guarded_tools(agent,model,runtime,batch,source):
    """Reserve whole business batches before dispatch; keep original SafetyGuard."""
    process=agent.process_tool_calls
    def execute(this,message,memory_step):
        batch.check()
        count=sum(c.function.name!='final_answer' for c in message.tool_calls or [])
        local_cap=6 if source else 12
        if runtime.budget.tool_calls_used+count>local_cap:
            raise ModelRequestRejected('source_tool_limit' if source else 'tool_call_budget')
        if source and agent.step_number>3:raise ModelRequestRejected('source_agent_step_limit')
        yield from process(message,memory_step)
    agent.process_tool_calls=types.MethodType(execute,agent)


class D9Runner:
    def __init__(self,*,batch,directory,fixture_provider=None):
        if type(batch) is not D9Batch or batch.offline!=(fixture_provider is not None):
            raise PermissionError('D9_production_parent_required')
        self.batch,self.root,self.directory=batch,batch.root,directory
        directory.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.provider=fixture_provider;self.results=[];self.sources=[];self.retained=[]
        for case in batch.cases:
            case_dir=directory/'private_cases'/case.task.task_id
            engine.write_json(case_dir/'task_spec_private.json',task_to_dict(case.task))
            engine.write_json(case_dir/'fault_private.json',case.fault_case)
        # The existing engine retains all Restore, Safety, Replay and Verifier logic.
        self.branch_engine=engine.ModelBackedInterventionRunner(root=self.root,output_directory=directory/'branches')

    def adapter(self,binding,phase):
        transport=self.provider.transport(binding.case.task.prompt,'worker-0',binding.case.task.task_id) if self.provider else None
        return D9Provider(batch=self.batch,binding=binding,phase=phase,transport=transport)

    def build(self,*,client,runtime,tools,directory,task,max_steps,max_model_calls,
              agent_class=CheckpointableToolCallingAgent,model_class=AcceptanceRecordingModel,
              production_identity=None):
        contract=self.batch.active['contract']
        def typed_agent(**kwargs):
            kwargs['tools']=[*kwargs['tools'],ContractFinalAnswerTool(contract)]
            kwargs['prompt_templates']=prompt_templates(contract)
            return agent_class(**kwargs)
        method=scoped(engine.build_agent)
        # Feed the actual original Agent class through a local constructor so its
        # persisted FQN is unchanged, and original restore dispatch still works.
        agent,model=method(client=client,runtime=runtime,tools=tools,directory=directory,task=task,
            max_steps=max_steps,max_model_calls=max_model_calls,agent_class=typed_agent,
            model_class=model_class,production_identity=production_identity)
        stop=AnswerStop();self.current_stop=stop
        bind_answer_guard(agent,model,contract,stop)
        guarded_tools(agent,model,runtime,self.batch,self.batch.active['phase']['name']=='source')
        self.retained.extend((agent,model,runtime,runtime.budget))
        return agent,model

    def source(self,binding):
        task=binding.case.task;root=self.directory/'source'/task.task_id;root.mkdir(parents=True,exist_ok=False)
        session=self.batch.phase('source');adapter=self.adapter(binding,'source')
        lease=None;stream=None;agent=model=None;capture=None
        started=time.monotonic();reason=None
        env=TaskEnvironment(root/'workspace',task);env.reset()
        runtime=RuntimeState(seed=task.seed,budget=BudgetState(50000,12,900),tool_state={'protocol_id':'p2-d9-public-primary-cp-v1'})
        injector=FormalFaultInjector(FormalFaultConfig.from_case(binding.case.fault_case),trace_writer=JsonlTraceWriter(root/'internal/fault_trace.jsonl'))
        manager=CheckpointManager(root/'checkpoints')
        monitor=engine.make_monitor(task,runtime,root,adapter.identity())
        tools=create_formal_tools(environment=env,monitor=monitor,fault_injector=injector)
        try:
            lease=adapter.acquire()
            agent,model=self.build(client=lease.model,runtime=runtime,tools=tools,directory=root,task=task,
                max_steps=10,max_model_calls=10,production_identity=adapter.identity())
            adapter.bind_source_agent(agent);adapter.bind_recorder(model)
            safety=ActionSafetyGuard(runtime,injector,env,agent)
            original=agent.process_tool_calls
            def safe(this,message,memory_step):
                safety.preflight_batch(message.tool_calls or [],this._protected_tool_call_ids or set())
                yield from original(message,memory_step)
            agent.process_tool_calls=types.MethodType(safe,agent)
            sampler=PublicSampler();history_count=0
            stream=agent.run(task.prompt,stream=True)
            for event in stream:
                if not isinstance(event,ActionStep):continue
                if event.is_final_answer or any(c.name=='final_answer' for c in event.tool_calls or []):
                    reason='SOURCE_TERMINAL_NO_CP';break
                delta=runtime.tool_history[history_count:];history_count=len(runtime.tool_history)
                reasons=sampler.observe(event,delta)
                if reasons:
                    model.sync_wall()
                    metadata=Day5GateRunner._runtime_metadata(runtime=runtime,model=model,tools=tools,fault_injector=injector)
                    identity=CheckpointIdentityV2(experiment_id='p2_d9_expansion48',run_id=self.batch.run_id,
                        task_run_id=self.batch.run_id+'_'+task.task_id,model_version=self.batch.settings.model_version,
                        worker_id='worker-0',prompt_version=self.batch.settings.prompt_version,tool_version=TOOL_VERSION,
                        verifier_version=ExpansionVerifier.version,
                        verifier_content_hash=hashlib.sha256((self.root/'src/risk_agent/benchmark/intervention_expansion_verifier.py').read_bytes()).hexdigest(),
                        catalog_hash=canonical_hash([c.hashes['task_spec_hash'] for c in self.batch.cases]),
                        split_manifest_hash=canonical_hash({'split':'train','tasks':[c.task.task_id for c in self.batch.cases]}),
                        controller_type='qwen3_model',execution_mode='model_backed_smoke',created_at=datetime.now(timezone.utc).isoformat())
                    capture=DecisionCheckpointCapture().capture(event=event,agent=agent,manager=manager,
                        checkpoint_id=binding.checkpoint_ids[0],environment=env,runtime_state=runtime,identity=identity,
                        runtime_metadata=metadata,environment_metadata=Day5GateRunner._environment_metadata(runtime=runtime,event=event))
                    payload=AgentStateAdapter.capture(agent).payload
                    features=extract_decision_features(agent_payload=payload,budget=runtime.budget.to_dict(),
                        source_model_records=[dict(input_hash=r.input_hash,status=r.status,prompt_tokens=r.prompt_tokens,
                            completion_tokens=r.completion_tokens,latency_seconds=r.latency_seconds) for r in model.requests],
                        source_tool_records=[h.to_dict() for h in runtime.tool_history])
                    engine.write_json(root/'features.json',features)
                    self.write_features(root,agent,model,runtime,reasons,task)
                    engine.write_json(root/'capture.json',dict(task_id=task.task_id,template_id=task.template_id,
                        checkpoint_id=binding.checkpoint_ids[0],capture_step=event.step_number,
                        public_triggers=reasons,feature_cutoff_tool_attempts=len(runtime.tool_history),
                        hashes=capture.snapshot.manifest.hashes,
                        public_retry_applicable=public_retry_target(agent,runtime) is not None,
                        research_dataset_eligible=False))
                    break
                if isinstance(event,ActionStep):
                    if model.model_calls_used>=3:reason='SOURCE_MODEL_REQUEST_LIMIT_NO_CP';break
                    if runtime.budget.tool_calls_used>=6:reason='SOURCE_TOOL_LIMIT_NO_CP';break
        except ModelRequestRejected as exc:
            reason=str(exc)
        except SafetyVeto:
            reason='SAFETY_VETO'
        except BaseException as exc:
            engine.write_json(root/'exception.json',engine.exception_chain(exc))
            self.sources.append(dict(task_id=task.task_id,domain=task.domain.value,
                source_attempted=model is not None and model.attempted_calls>0,checkpoint_id=None,
                status='INFRASTRUCTURE_CENSORING',reason=type(exc).__name__,directory=str(root),
                cost_may_include_conservative_reservation=True,
                cost=dict(model_requests=session.model_requests,joint_tokens=session.prompt_tokens+session.completion_tokens,
                    tool_calls=runtime.budget.tool_calls_used,wall_seconds=time.monotonic()-started),
                research_dataset_eligible=False))
            self.batch.active['observed_tool_delta']=runtime.budget.tool_calls_used
            if is_transient_failure(adapter):raise TransientServiceFailure('Source service failure; no resend') from exc
            self.batch.abort();raise
        finally:
            try:
                if stream is not None:stream.close()
            finally:
                if lease is not None:lease.close()
            if agent is not None:
                engine.write_json(root/'agent_state.json',AgentStateAdapter.capture(agent).to_dict())
                engine.write_json(root/'runtime.json',runtime.to_dict())
                engine.write_json(root/'fault_events.json',[e.to_dict() for e in injector.events])
            engine.write_json(root/'wire.json',adapter.wire_records)
            if lease is not None:
                engine.write_json(root/'resource_release.json',lease.receipt())
                if lease.errors:self.batch.abort();raise RuntimeError('D9_source_release_failed')
        receipt=self.batch.finish_phase(tool_delta=runtime.budget.tool_calls_used,wall=time.monotonic()-started)
        row=dict(task_id=task.task_id,domain=task.domain.value,source_attempted=True,
            checkpoint_id=binding.checkpoint_ids[0] if capture else None,reason=reason if not capture else None,
            status='CHECKPOINT_CAPTURED' if capture else 'NO_CP',cost=receipt['cost'],directory=str(root),
            fault_triggered=any(e.triggered for e in injector.events),research_dataset_eligible=False)
        if capture is None and self.current_stop.final_seen:
            validation=ExpansionVerifier().verify(task,env,self.current_stop.candidate)
            row['source_terminal_verifier']=dict(passed=validation.passed,checks=dict(validation.checks),
                not_a_continue_label=True)
        self.sources.append(row);engine.write_json(root/'source_result.json',row);engine.publish_manifest(root)
        if capture:
            self.batch.bind_checkpoint(capture.snapshot.checkpoint_path)
            return CheckpointInput(binding.checkpoint_ids[0],capture.snapshot.checkpoint_path,task)
        return None

    def branch(self,binding,checkpoint,action):
        self.batch.phase(action,checkpoint.checkpoint_path)
        adapter=self.adapter(binding,action);lease=adapter.acquire()
        source_budget=self.batch.active['source_runtime_budget'];started=time.monotonic()
        original_evaluator=engine.ContinueOutcomeEvaluator
        runner=self
        class NativeEvaluator:
            def __init__(self,verifier):self.delegate=original_evaluator(verifier)
            def evaluate(self,**kwargs):
                if runner.current_stop.final_seen and runner.current_stop.candidate_present:
                    kwargs['candidate_result']=runner.current_stop.candidate
                return self.delegate.evaluate(**kwargs)
        injectors=[]
        def audited_tools(**kwargs):
            injector=kwargs.get('fault_injector')
            if injector is not None:
                injector.trace_writer=JsonlTraceWriter(kwargs['environment'].workspace.parent/'internal/fault_trace.jsonl')
                injectors.append(injector)
            return create_formal_tools(**kwargs)
        method=scoped(self.branch_engine._run_checkpoint_engine.__func__,build_agent=self.build,
            ContinueOutcomeEvaluator=NativeEvaluator,create_formal_tools=audited_tools)
        try:
            result=method(self.branch_engine,checkpoint,Action(action),lease.model,resources=lease,adapter=adapter)
        finally:lease.close()
        if injectors:
            engine.write_json(Path(result['directory'])/'internal/final_fault_adapter_state.json',injectors[0].checkpoint_state())
        if result['status']=='INFRASTRUCTURE_CENSORING' or not result['source_unchanged'] or lease.errors:
            result.update(task_id=binding.case.task.task_id,template_id=binding.case.task.template_id,
                domain=binding.case.task.domain.value,recovery_latency_seconds=time.monotonic()-started,
                cost=dict(model_requests=adapter.session.model_requests,
                    joint_tokens=adapter.session.prompt_tokens+adapter.session.completion_tokens,
                    tool_calls=result.get('final_budget',{}).get('tool_calls_used',source_budget['tool_calls_used'])-source_budget['tool_calls_used'],
                    wall_seconds=time.monotonic()-started),cost_may_include_conservative_reservation=True)
            self.results.append(result)
            self.batch.active['observed_tool_delta']=result['cost']['tool_calls']
            if result['source_unchanged'] and not lease.errors and is_transient_failure(adapter):
                raise TransientServiceFailure('Branch service failure; no resend')
            self.batch.abort();raise RuntimeError('D9_branch_infrastructure_or_integrity_stop')
        if result.get('initial_budget'):
            b=result['initial_budget']
            if (b['tokens_used']!=source_budget['prompt_tokens_used']+source_budget['completion_tokens_used']
                    or b['tool_calls_used']!=source_budget['tool_calls_used']
                    or result['initial_model_calls']!=source_budget['model_calls_used']):
                self.batch.abort();raise RuntimeError('D9_restore_budget_reset')
        tools=result.get('final_budget',{}).get('tool_calls_used',source_budget['tool_calls_used'])-source_budget['tool_calls_used']
        receipt=self.batch.finish_phase(tool_delta=tools,wall=time.monotonic()-started)
        stop=self.current_stop
        result['cost']=receipt['cost'];result['prompt_tokens']=receipt['prompt_tokens'];result['completion_tokens']=receipt['completion_tokens']
        result['task_id']=binding.case.task.task_id;result['domain']=binding.case.task.domain.value
        result['template_id']=binding.case.task.template_id
        result['recovery_latency_seconds']=time.monotonic()-started
        if stop.rejected:
            result['failure_category']='OUTPUT_TYPE_ERROR' if type(stop.candidate) is not dict else 'OUTPUT_SCHEMA_ERROR'
            result['status']='VERIFICATION_FAILURE'
        elif result['status']=='BUDGET_EXHAUSTION':
            result['failure_category']='MODEL_REQUEST_LIMIT_EXHAUSTION' if result.get('final_model_calls')==10 else (
                'JOINT_TOKEN_LIMIT' if 'token' in str(result.get('budget_exhaustion_reason')) else
                'TOOL_ATTEMPT_LIMIT' if 'tool_call' in str(result.get('budget_exhaustion_reason')) else
                'TASK_WALL_LIMIT' if any(x in str(result.get('budget_exhaustion_reason')) for x in ('wall','latency')) else 'AGENT_STEP_LIMIT')
        else:result['failure_category']=result['status'] if result.get('y')!=1 else None
        self.results.append(result)
        engine.write_json(Path(result['directory'])/'d9_result.json',result)
        engine.write_json(Path(result['directory'])/'d9_artifact_manifest.json',
            checkpoint_inventory(Path(result['directory'])))
        return result

    def write_features(self,root,agent,model,runtime,reasons,task):
        """Only the immutable public prefix and its already-consumed budget."""
        from risk_agent.faults import describe_operation
        steps=[s for s in agent.memory.steps if isinstance(s,ActionStep)]
        errors=[str(s.error) for s in steps if s.error]
        history=runtime.tool_history;last=history[-1]
        args=[canonical_hash(dict(tool=h.tool_name,args=h.tool_arguments)) for h in history]
        obs=[canonical_hash(dict(tool=h.tool_name,args=h.tool_arguments,result=h.tool_result)) for h in history]
        latest_error=next((i for i,s in reversed(list(enumerate(steps))) if s.error),None)
        x=dict(completed_agent_steps=len(steps),business_tool_attempts=len(history),
            distinct_tools=len({h.tool_name for h in history}),public_error_count=len(errors),
            timeout_count=sum('Timeout: tool request timed out' in e for e in errors),
            http503_count=sum('503 Service Unavailable' in e for e in errors),
            invalid_argument_count=sum('Invalid argument:' in e for e in errors),
            visible_no_progress_count=sum('No progress:' in e for e in errors),
            same_argument_repeats=len(args)-len(set(args)),same_observation_repeats=len(obs)-len(set(obs)),
            steps_since_public_error=None if latest_error is None else len(steps)-1-latest_error,
            last_tool=last.tool_name,last_tool_readonly=describe_operation(last.tool_name,last.tool_arguments).read_only,
            last_batch_call_count=len(steps[-1].tool_calls or []),
            unique_failed_call=bool(steps[-1].error and len(steps[-1].tool_calls or [])==1),
            public_retry_applicable=public_retry_target(agent,runtime) is not None,
            requests_used=model.model_calls_used,joint_tokens_used=runtime.budget.tokens_used,
            requests_remaining=10-model.model_calls_used,joint_tokens_remaining=50000-runtime.budget.tokens_used,
            tool_attempts_remaining=12-len(history),baseline_input_tokens=None,
            public_history_chars=len(json.dumps([m.to_dict() if hasattr(m,'to_dict') else str(m) for m in agent.write_memory_to_messages()])),
            capture_reason=reasons[0],domain=task.domain.value)
        engine.write_json(root/'X_t.json',dict(X_t=x,cutoff_tool_history_length=len(history),
            cutoff_agent_step=agent.step_number,source_prefix_hash=AgentStateAdapter.capture(agent).agent_state_hash,
            feature_extractor_commit=self.batch.commit,feature_extractor_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            feature_extracted_at=datetime.now(timezone.utc).isoformat(),
            unavailable_fields={'baseline_input_tokens':'UNKNOWN_NO_PINNED_TOKENIZER_LOCAL_COUNT'},
            future_data_used=False,hidden_fault_used=False))

    def run_task(self,binding,proof):
        if self.batch.prepared is None:self.batch.prepare_task(binding)
        self.batch.open_task(binding,proof)
        checkpoint=self.source(binding)
        if checkpoint:
            for action in binding.case.slot['branch_order']:self.branch(binding,checkpoint,action)
        self.batch.finish_task()
        return checkpoint
