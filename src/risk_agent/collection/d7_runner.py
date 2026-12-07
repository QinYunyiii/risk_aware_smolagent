"""D7 single-task integration: reuse Source, snapshot and CONTINUE bodies unchanged."""
import json,types
from pathlib import Path
from risk_agent.agent import ModelRequestRejected
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.checkpoint import CheckpointManager
from risk_agent.collection.budget_boundary_audit import CheckpointableToolCallingAgent
from risk_agent.collection.continue_gate import READONLY_REFRESH_POLICY
from risk_agent.collection.formal_audit import FormalProviderAudit
from risk_agent.collection.formal_contract import RecordLog,write_once_json
from risk_agent.collection.exploratory_collection import ExploratoryCollector
from risk_agent.collection.exploratory_restore import ExpansionContinueRunner,bind_continue_context,probe_checkpoint,zero_send_model
from risk_agent.collection.saved_expansion_cases import load_saved_cases
from .d7_admission import D7Session,COHORT
from .d7_adapter import D7ProviderAdapter
from .final_answer_contract import ContractFinalAnswerTool,prompt_templates,AnswerStop,bind_answer_guard,typed_wire_tools
from .answer_contracts import validate_answer


def _scoped(fn,**changes):
    return types.FunctionType(fn.__code__,{**fn.__globals__,**changes},fn.__name__,fn.__defaults__,fn.__closure__)


class _NativeCandidateEvaluator:
    def __init__(self,delegate,stop):self.delegate,self.stop=delegate,stop
    def evaluate(self,**kwargs):
        if self.stop.final_seen and self.stop.candidate_present:
            # The actual native provider candidate; never a coerced SDK wrapper or a synthetic event.
            kwargs['candidate_result']=self.stop.candidate
        return self.delegate.evaluate(**kwargs)


class D7Collector(ExploratoryCollector):
    def __init__(self,*,batch,directory,fixture_provider=None,preflight=None):
        if type(batch) is not D7Session:raise ValueError('d7_parent_required')
        if batch.offline!=(fixture_provider is not None):raise ValueError('d7_fixture_live_mismatch')
        if not batch.offline and (preflight is not getattr(batch,'_preflight',None)):
            raise ValueError('d7_sealed_preflight_required')
        self.root,self.batch,self.run_id,self.settings=batch.root,batch,batch.run_id,batch.settings
        self.directory=directory.resolve();self.directory.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.cases=load_saved_cases(self.root);self.tasks={c.task.task_id:c.task for c in self.cases}
        self.clock=batch.clock;self.fixture_provider=fixture_provider;self.preflight=preflight
        self.experiment_id=COHORT;self.config={'protocol_id':COHORT,'cohort_id':COHORT}
        self.flags=dict(formal_experiment=False,research_dataset_eligible=False,execution_mode='model_backed_smoke',
            controller_type='qwen3_model',offline_fixture=batch.offline,
            evidence_role='offline_fixture_not_formal' if batch.offline else 'live_single_positive_gate')
        self.audit=FormalProviderAudit(self.directory/'audit',flags=self.flags,experiment_id=self.experiment_id,tasks=self.tasks)
        self.manager=CheckpointManager(self.directory/'source/checkpoints')
        self.records=RecordLog(self.directory/'checkpoint_records.jsonl',run_id=self.run_id,experiment_id=self.experiment_id)
        self.stops={'source':AnswerStop(),'reference_continue':AnswerStop()}
        self.phase_budget_failure=None
        self._last_state=None
        self.wire_contract_hashes=[]
        write_once_json(self.directory/'run_manifest.json',{'run_id':self.run_id,'cohort_id':COHORT,
            'answer_contract_hash':batch.contract.digest,'task_scope':[batch.bindings[0].case.task.task_id],
            'git_commit':batch.commit,'code_dependency_hash':canonical_hash(batch.dependencies),**self.flags})
        if batch.offline:
            from datetime import datetime,timedelta,timezone
            from risk_agent.intervention.live_preflight import ServerIdentityEvidence,configuration_identity,tls_metadata
            class FixtureIdentity:
                def verify(self,e):return e.proof==b'd7-offline-proof'
            def fake(binding,seconds):
                now=datetime.now(timezone.utc);tls,_=tls_metadata(self.settings)
                return {'evidence':ServerIdentityEvidence(configuration_identity(self.settings,binding.case.worker_id),
                    tls['ca_sha256'],'a'*64,'b'*64,'c'*64,8192,(now-timedelta(seconds=1)).isoformat(),
                    (now+timedelta(hours=1)).isoformat(),'offline_fixture',b'd7-offline-proof'),'verifier':FixtureIdentity()}
            self.preflight=fake

    def _agent(self,*,tools,**kwargs):
        if any(t.name=='final_answer' for t in tools):raise ValueError('unexpected_final_answer_tool')
        agent=CheckpointableToolCallingAgent(tools=[*tools,ContractFinalAnswerTool(self.batch.contract)],
            prompt_templates=prompt_templates(self.batch.contract),**kwargs)
        self.wire_contract_hashes.append(canonical_hash(typed_wire_tools(list(agent.tools.values()),self.batch.contract)))
        return agent

    def _phase_should_stop(self):
        if self.batch.active and self.batch.active.get('phase_budget_failure'):
            self.phase_budget_failure=self.batch.active['phase_budget_failure'];return True
        return False

    def _factory(self,state,phase):
        self._last_state=state
        def make_agent(**kwargs):
            agent=self._agent(**kwargs);model=kwargs['model']
            bind_answer_guard(agent,model,self.batch.contract,self.stops[phase],
                should_stop=self._phase_should_stop)
            process=agent.process_tool_calls
            def phase_guard(this,message,memory_step):
                count=sum(c.function.name!='final_answer' for c in message.tool_calls or [])
                budget=self.batch.active['budget'];runtime=model._runtime_state
                try:budget.source_tool_batch(count,runtime_before=runtime.budget.tool_calls_used)
                except Exception as exc:
                    self.batch.active['phase_budget_failure']=str(exc)
                    model.record_parsing_outcome(message,parsing_status='not_attempted',reason='source_phase_tool_reservation_denied')
                    raise ModelRequestRejected('source_phase_tool_budget') from exc
                try:yield from process(message,memory_step)
                finally:budget.settle_tools(runtime.budget.tool_calls_used)
            agent.process_tool_calls=types.MethodType(phase_guard,agent)
            return agent
        method=_scoped(ExploratoryCollector._factory,ExploratoryProviderAdapter=D7ProviderAdapter,
                       CheckpointableToolCallingAgent=make_agent)
        return method(self,state,phase)

    def _probe(self,**kwargs):
        create_zero=_scoped(zero_send_model,install_json_answer_schema=lambda model:model)
        probe=_scoped(probe_checkpoint,zero_send_model=create_zero,CheckpointableToolCallingAgent=self._agent)
        result=probe(**kwargs)
        # No send: compare the same SDK renderer that the adapter uses on send.
        result['answer_contract_hash']=self.batch.contract.digest
        result['wire_profile']='final-answer-typed-contract-v1'
        result['expected_wire_schema_hash']=self.wire_contract_hashes[-1]
        return result

    def _observe(self,state,event,agent,model,environment,runtime,tools,injector,phase):
        if phase!='source':return None  # This gate captures exactly one primary CP.
        method=_scoped(ExploratoryCollector._observe,probe_checkpoint=self._probe)
        return method(self,state,event,agent,model,environment,runtime,tools,injector,phase)

    def run_task(self,task_id):
        try:return super().run_task(task_id)
        finally:
            if self.batch.active:self.phase_budget_failure=self.batch.active.get('phase_budget_failure')
            elif self.batch.last_phase_budget_failure:self.phase_budget_failure=self.batch.last_phase_budget_failure

    def _continue(self,state):
        self.batch.enter_continue(state['binding'],state['session'],state['primary'].checkpoint_id)
        runner=ExpansionContinueRunner(settings=self.settings,tasks=list(self.tasks.values()),
            run_directory=self.directory/'continue',checkpoint_run=self.directory/'source',run_id=self.run_id,
            experiment_id=self.experiment_id,research_flags=self.flags,
            audit_valid=lambda:self._audit_complete(state['case'].task.task_id)['complete'],
            replay_policy=READONLY_REFRESH_POLICY,protocol_id=COHORT,
            agent_factory=self._factory(state,'reference_continue'),clock=self.clock,
            fault_injector_factory=lambda audit,path:self._injector(state['case'],'reference_continue'))
        def context(kwargs,tools):state['continue_context']=kwargs
        bind_continue_context(runner,self.root,self.cases,context)
        runner.outcome_evaluator=_NativeCandidateEvaluator(runner.outcome_evaluator,self.stops['reference_continue'])
        return runner.run_checkpoint(audit=state['primary'],worker=state['worker'],branch_attempt_index=1)

    def run_single(self):
        if self.flags.get('research_dataset_eligible') is not False:raise ValueError('d7_research_eligibility_must_remain_false')
        binding=self.batch.bindings[0];row=self.run_task(binding.case.task.task_id)
        if not self.batch.failed:self.batch.close()
        stop=self.stops['reference_continue'] if row.get('independent_continue_started') else self.stops['source']
        raw=None;verifier_passed=None;verifier_checks=None;schema=None
        component=row.get('component')
        raw=stop.candidate if stop.candidate_present else None
        schema=validate_answer(raw,self.batch.contract.schema)
        if component:
            branch=next((self.directory/'continue/branches'/component['checkpoint_id']).glob('*'))
            outcome=json.loads((branch/'outcome.json').read_text())
            verifier_passed=outcome['verifier_passed'];verifier_checks=outcome['verifier_checks']
        elif stop.candidate_present and self._last_state:
            v=ExpansionVerifier().verify(binding.case.task,self._last_state['source_environment'],raw)
            verifier_passed,verifier_checks=v.passed,dict(v.checks)
        passed=bool(component and component['complete_chain'] and row.get('source_unchanged')
            and row['resources_released'] and not self.batch.failed and schema and schema.valid
            and stop.final_seen and stop.candidate_present and not stop.rejected and verifier_passed and len(self.wire_contract_hashes)>=3 and len(set(self.wire_contract_hashes))==1)
        if stop.rejected:
            expected=self.batch.contract.schema['type'];actual={dict:'object',list:'array',str:'string',bool:'boolean',int:'integer',float:'number',type(None):'null'}.get(type(raw),'unsupported')
            reason='OUTPUT_SCHEMA_ERROR' if any(e['code']=='invalid_final_call_envelope' for e in stop.errors) else ('OUTPUT_TYPE_ERROR' if actual not in (expected if isinstance(expected,list) else [expected]) else 'OUTPUT_SCHEMA_ERROR')
        elif self.phase_budget_failure:reason=self.phase_budget_failure
        elif row['status']=='SAFETY_VETO':reason='SAFETY_VETO'
        elif row.get('batch_must_stop'):reason='INFRASTRUCTURE_CENSORING'
        elif not component:reason='NO_ELIGIBLE_CHECKPOINT'
        elif component.get('termination')=='budget_exhaustion':reason='MODEL_REQUEST_LIMIT_EXHAUSTION' if row['cost']['model_requests']==10 else 'BUDGET_EXHAUSTION'
        elif not schema.valid:reason='OUTPUT_SCHEMA_ERROR'
        elif not verifier_passed:reason='OUTPUT_VALUE_ERROR'
        else:reason=None
        result={'status':('OFFLINE_FIXTURE_POSITIVE' if self.batch.offline else 'VALID_REAL_POSITIVE') if passed else 'STAGE3_FAILED',
            'offline_fixture':self.batch.offline,'real_model_positive':passed and not self.batch.offline,
            'research_dataset_eligible':False,'task_id':binding.case.task.task_id,'worker_id':binding.case.worker_id,
            'primary_failure':reason,'answer_contract_hash':self.batch.contract.digest,'answer_type':type(raw).__name__,
            'schema_valid':schema.valid if schema else None,'answer_contract_valid':bool(schema and schema.valid and not stop.rejected),'verifier_passed':verifier_passed,'verifier_checks':verifier_checks,
            'final_answer_observed':stop.final_seen,'final_candidate_present':stop.candidate_present,
            'first_invalid_final_stopped':stop.rejected,'raw_answer_hash':canonical_hash(raw),
            'wire_contract_hashes':self.wire_contract_hashes,'source_restore_continue_wire_equal':len(self.wire_contract_hashes)>=3 and len(set(self.wire_contract_hashes))==1,
            'checkpoint_count':len(row['checkpoints']),'budget_reset':False,'cost':row.get('cost'),
            'component':component,'resources_released':row['resources_released'],'row':row}
        write_once_json(self.directory/'single_gate_result.json',result)
        return result
