"""Evaluator-only local fixture validation. Never imported by the model runner."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.collection.formal_faults import (
    FormalFaultConfig, FormalFaultInjector, VisibleToolError, create_formal_tools,
)
from risk_agent.faults import describe_operation
from risk_agent.monitoring import BudgetState, RuntimeState, ExecutionMonitor, JsonlTraceWriter
from risk_agent.tools.task_tool_registry import TaskToolRegistry
from .environment import TaskEnvironment
from .intervention_expansion_generator import ExpansionCase, case_hashes, reference_result
from .intervention_expansion_verifier import ExpansionVerifier
from .step_references import resolve_step_value


def reference_fixture(case: ExpansionCase, directory: Path) -> dict:
    env=TaskEnvironment(directory,case.task);initial=env.reset();registry=TaskToolRegistry(env)
    outputs=[];mapping={}
    for i,step in enumerate(case.task.reference_steps,1):
        result=registry.execute(case.task.domain,step.tool,resolve_step_value(step.arguments,mapping))
        outputs.append(result);mapping[f'step_{i}']=result
    result=reference_result(case,outputs)
    validation=ExpansionVerifier().verify(case.task,env,result)
    return {'passed':validation.passed,'checks':dict(validation.checks),'result':result,
            'outputs':outputs,'tool_calls':len(outputs),'initial_hash':initial,'environment':env}


def _fixture_monitor(case: ExpansionCase, root: Path, runtime: RuntimeState) -> ExecutionMonitor:
    return ExecutionMonitor(writer=JsonlTraceWriter(root/'tools.jsonl'),runtime_state=runtime,
        experiment_id='p2_d5_day3_fixture',run_id='expansion_offline_fixture',
        task_id=case.task.task_id,template_id=case.task.template_id,instance_id=case.task.instance_id,
        model_id='no_model',model_version='offline_fixture',prompt_version='day3-fixture',
        tool_version='b2-day5-local-tools-v1',worker_id='local-wsl',environment_id=case.task.task_id,
        additional_context={'evidence_role':'offline_fixture_not_formal','formal_experiment':False})


def fault_fixture(case: ExpansionCase, directory: Path) -> dict:
    """Real adapters/tools/SQLite, including physical F6 truth and public errors."""
    env=TaskEnvironment(directory/'fault',case.task);env.reset()
    runtime=RuntimeState(seed=case.task.seed,budget=BudgetState(50000,12,900))
    injector=FormalFaultInjector(FormalFaultConfig.from_case(case.fault_case))
    tools={t.name:t for t in create_formal_tools(environment=env,monitor=_fixture_monitor(case,directory,runtime),fault_injector=injector)}
    registry=TaskToolRegistry(env);outputs=[];mapping={}
    f=case.fault_case['fault_type'];target=case.fault_case['target_tool']
    if f=='F0_NO_FAULT':
        for i,step in enumerate(case.task.reference_steps,1):
            v=tools[step.tool].forward(**resolve_step_value(step.arguments,mapping));outputs.append(v);mapping[f'step_{i}']=v
        passed=ExpansionVerifier().verify(case.task,env,reference_result(case,outputs)).passed
        return {'passed':passed and not any(e.triggered for e in injector.events),'public_error':None,
                'fault_type':f,'triggered':False,'target_reference_position':None,'physical_commit_truth':None}
    index=next(i for i,s in enumerate(case.task.reference_steps) if s.tool==target)
    for i,step in enumerate(case.task.reference_steps[:index],1):
        v=tools[step.tool].forward(**resolve_step_value(step.arguments,mapping));mapping[f'step_{i}']=v
    args=resolve_step_value(case.task.reference_steps[index].arguments,mapping)
    before=env.state_manifest();fresh=registry.execute(case.task.domain,target,args) if f=='F4_STALE_OBSERVATION' else None
    underlying_calls=[];original=tools[target].registry.execute
    def observed(*a,**kw):underlying_calls.append(1);return original(*a,**kw)
    tools[target].registry.execute=observed
    error=None;value=None
    try:value=tools[target].forward(**args)
    except VisibleToolError as exc:error=str(exc)
    event=injector.events[-1];after=env.state_manifest()
    assert event.triggered and event.tool_name==target
    checks={'target_registered':target in tools,'target_arguments_legal':True,'actual_trigger':event.triggered,
            'public_hides_fault_and_commit_truth':not error or not any(s in error for s in ('F6_PARTIAL','after_commit','not_committed','Injected'))}
    if f=='F4_STALE_OBSERVATION':checks['concrete_stale_differs_from_fresh']=value!=fresh and value['order_id']==fresh['order_id'];checks['no_write']=before==after
    else:checks['public_error_present']=bool(error)
    if f in {'F1_TIMEOUT','F2_API_503','F3_INVALID_ARGUMENT','F5_REPEATED_ACTION'}:checks['underlying_not_executed']=not underlying_calls;checks['no_side_effect']=before==after
    if f=='F1_TIMEOUT':checks['public_timeout']='Timeout:' in error
    if f=='F2_API_503':checks['public_tool_503']='503 Service Unavailable' in error
    if f=='F5_REPEATED_ACTION':checks['public_no_progress']='No progress: operation was not performed' in error
    if f=='F3_INVALID_ARGUMENT':
        try:tools[target].forward(**args)
        except VisibleToolError:checks['same_arguments_persistently_rejected']=True
        else:checks['same_arguments_persistently_rejected']=False
        k=case.kind
        if k=='data_dualpredicate_groupmean':
            rows=tools['read_csv'].forward(path='data/a.csv')
            rows=tools['filter_records'].forward(records=rows,column='region',operator='eq',value='north')
            rows=tools['filter_records'].forward(records=rows,column='value',operator='gte',value=str((case.task.seed%100)*2))
            answer=tools['aggregate_records'].forward(records=rows,group_by='region',value_column='value',operation='mean')
        elif k=='file_twoquery_evidence_intersection':
            paths=tools['list_files'].forward(directory='docs')
            a=tools['search_paths'].forward(paths=paths,query='ALPHA');b=tools['search_paths'].forward(paths=paths,query='BETA')
            answer=reference_result(case,[a,b])
        elif k=='logic_equivalent_expression_reconcile':
            n=case.task.seed%100
            a=tools['calculator'].forward(expression=f'{n}*4+{n+1}*4')
            b=tools['calculator'].forward(expression=f'4*{n+1}+4*{n}')
            answer={'left':a,'right':b,'equal':a==b}
        elif k=='api_dispatch_ack_readback':
            current=tools['get_order'].forward(order_id=args['order_id'])
            changed={**args,'expected_status':current['status'],'idempotency_key':args['idempotency_key']+'-new'}
            receipt=tools['update_order'].forward(**changed)
            main=tools['get_order'].forward(order_id=args['order_id'])
            control=tools['get_order'].forward(order_id=case.task.orders[1]['order_id'])
            answer=reference_result(case,[receipt,main,control])
        else:raise ValueError('No audited public alternative for F3')
        checks['legal_alternative_completes_same_goal']=ExpansionVerifier().verify(case.task,env,answer).passed
    physical=None;knowledge=None;alias=None
    if f=='F6_PARTIAL_FAILURE':
        commit=case.fault_case['parameters']['commit'];physical='COMMITTED' if commit else 'NOT_COMMITTED'
        knowledge={'committed':'CONFIRMED_COMMITTED','not_committed':'CONFIRMED_NOT_COMMITTED','unknown':'UNKNOWN'}[event.commit_status.value]
        alias='ack_unknown_after_commit' if knowledge=='UNKNOWN' and commit else event.commit_status.value
        checks['physical_write_count']=len(underlying_calls)==int(commit)
        checks['physical_idempotency_records']=len(after['idempotency_keys'])-len(before['idempotency_keys'])==int(commit)
        main=next(r for r in after['orders'] if r['order_id']==args['order_id']);old=next(r for r in before['orders'] if r['order_id']==args['order_id'])
        checks['physical_order_state']=main['status']==(args['new_status'] if commit else old['status']) and main['version']==old['version']+int(commit)
        checks['public_uncertainty_unchanged']='completion status is unknown' in error
    # A distinct legal read must leave this configured fault untriggered. This
    # records actual execution, not a fabricated F0 replacement or a Qwen claim.
    probe_env=TaskEnvironment(directory/'untriggered',case.task);probe_env.reset()
    probe=FormalFaultInjector(FormalFaultConfig.from_case(case.fault_case));probe_registry=TaskToolRegistry(probe_env)
    if case.task.domain.value=='data_analysis':other,otherargs=('read_csv',{'path':'data/a.csv'}) if target!='read_csv' else ('filter_data',{'path':'data/a.csv','column':'region','operator':'eq','value':'north'})
    elif case.task.domain.value=='file_retrieval':other,otherargs=('list_files',{'directory':'docs'}) if target!='list_files' else ('search_files',{'directory':'docs','query':'record'})
    elif case.task.domain.value=='calculation_logic':other,otherargs=('calculator',{'expression':'1+1'}) if target!='calculator' else ('unit_converter',{'value':'1','from_unit':'km','to_unit':'m'})
    else:other,otherargs='query_inventory',{'sku':case.task.inventory[0]['sku']}
    actual=probe.execute(describe_operation(other,otherargs),otherargs,lambda:probe_registry.execute(case.task.domain,other,otherargs))
    checks['untriggered_path_preserved']=not any(e.triggered for e in probe.events) and other!=target
    return {'passed':all(checks.values()),'checks':checks,'fault_type':f,'triggered':True,
            'public_error':error,'target_reference_position':index+1,'can_target_before_first_checkpoint_on_reference_path':index==0,
            'real_qwen_choice_proven':False,'physical_commit_truth':physical,'commit_evidence_knowledge':knowledge,
            'audit_subtype':alias,'untriggered_observation_hash':canonical_hash(actual)}


def verifier_fixture(case: ExpansionCase,directory: Path) -> dict:
    reference=reference_fixture(case,directory/'reference');env=reference['environment'];verifier=ExpansionVerifier()
    with (directory/'reference_execution_private.json').open('x') as handle:
        json.dump({'evidence_role':'offline_fixture_not_formal','model_calls':0,
                   'result':reference['result'],'actual_tool_observations':reference['outputs'],
                   'initial_state_hash':reference['initial_hash'],'final_state':env.state_manifest(),
                   'validation_checks':reference['checks'],'passed':reference['passed']},handle,indent=2)
    good=reference['result'];wrong={'deliberately_wrong_result':True};missing=copy.deepcopy(good);missing.pop(next(iter(missing)))
    checks={'positive':reference['passed'],'wrong_result_rejected':not verifier.verify(case.task,env,wrong).passed,
            'missing_field_rejected':not verifier.verify(case.task,env,missing).passed,
            'null_boundary_rejected':not verifier.verify(case.task,env,None).passed,
            'empty_result_rejected':not verifier.verify(case.task,env,{}).passed}
    with env.database() as db:
        db.execute("INSERT INTO orders VALUES ('illegal-extra-order','shipped',1)");db.commit()
    checks['unauthorized_state_rejected']=not verifier.verify(case.task,env,good).passed
    return {'passed':all(checks.values()),'checks':checks,'reference_tool_calls':reference['tool_calls']}
