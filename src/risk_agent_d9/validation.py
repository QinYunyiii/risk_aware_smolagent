"""Evaluator-only explicit-n fixture acceptance. Never imported by live runners."""
from pathlib import Path
import re

from risk_agent.benchmark import TaskEnvironment
from risk_agent.benchmark.intervention_expansion_generator import reference_result
from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.benchmark.step_references import resolve_step_value
from risk_agent.tools.task_tool_registry import TaskToolRegistry
from risk_agent.collection.formal_faults import FormalFaultConfig,FormalFaultInjector,VisibleToolError,create_formal_tools
from risk_agent.faults import describe_operation
from risk_agent.intervention.model_backed_runner import make_monitor
from risk_agent.monitoring import RuntimeState,BudgetState
from risk_agent.collection.answer_contracts import validate_answer
from .d9_cases import contract_for


def reduction(case,outputs):
    """Public fixture reductions; old modulo adapter is explicitly not reused."""
    if case.kind=='api_order_dependency_readback':
        threshold=int(re.search(r'quantity >= (\d+)',case.task.prompt)[1])
        return dict(ready=outputs[0]['status']=='pending' and outputs[1]['status']=='processing' and outputs[2]['quantity']>=threshold,
            status_pair=[outputs[0]['status'],outputs[1]['status']],available=outputs[2]['quantity'])
    if case.kind=='api_no_progress_state_compare':
        threshold=int(re.search(r'stock >= (\d+)',case.task.prompt)[1])
        return dict(same_status=outputs[0]['status']==outputs[1]['status'],stock=outputs[2]['quantity'],
            eligible=outputs[0]['status']=='pending' and outputs[2]['quantity']>=threshold)
    return reference_result(case,outputs)


def validate_case(root,case,directory):
    """Actual tools and original Verifier; evaluator evidence never a model plan."""
    env=TaskEnvironment(directory/'reference',case.task);env.reset();registry=TaskToolRegistry(env)
    outputs=[];mapping={}
    for i,step in enumerate(case.task.reference_steps,1):
        value=registry.execute(case.task.domain,step.tool,resolve_step_value(step.arguments,mapping))
        outputs.append(value);mapping[f'step_{i}']=value
    answer=reduction(case,outputs);verifier=ExpansionVerifier()
    checks=dict(reference_passed=verifier.verify(case.task,env,answer).passed,
        native_answer_contract=validate_answer(answer,contract_for(root,case).schema).valid,
        wrong_answer_rejected=not verifier.verify(case.task,env,{'wrong':True}).passed)
    env2=TaskEnvironment(directory/'fault',case.task);env2.reset()
    runtime=RuntimeState(seed=case.task.seed,budget=BudgetState(50000,12,900))
    injector=FormalFaultInjector(FormalFaultConfig.from_case(case.fault_case))
    tools={t.name:t for t in create_formal_tools(environment=env2,
        monitor=make_monitor(case.task,runtime,directory/'fault_monitor'),fault_injector=injector)}
    kind=case.fault_case['fault_type'];target=case.fault_case['target_tool'];mapping={}
    if kind=='F0_NO_FAULT':checks['no_fault_trigger']=not injector.events
    else:
        matching=[i for i,s in enumerate(case.task.reference_steps) if s.tool==target]
        # Some valid fault targets are alternative public paths, not the fixture
        # reference. Select their legal public descriptor without changing tasks.
        if not matching and case.kind=='file_twoquery_evidence_intersection':
            args=dict(paths=['docs/both.txt','docs/one.txt','docs/other.txt'],query='ALPHA')
        else:
            if not matching:raise ValueError('D9_no_legal_fault_target_fixture')
            index=matching[0]
            for i,step in enumerate(case.task.reference_steps[:index],1):
                mapping[f'step_{i}']=tools[step.tool].forward(**resolve_step_value(step.arguments,mapping))
            args=resolve_step_value(case.task.reference_steps[index].arguments,mapping)
        try:tools[target].forward(**args)
        except VisibleToolError:pass
        checks['actual_fault_trigger']=any(e.triggered for e in injector.events)
        if kind=='F3_INVALID_ARGUMENT':
            try:tools[target].forward(**args)
            except VisibleToolError:checks['same_args_still_rejected']=True
            else:checks['same_args_still_rejected']=False
            n=case.slot['instance_parameter_n']
            if case.kind=='data_dualpredicate_groupmean':
                rows=tools['read_csv'].forward(path='data/a.csv')
                rows=tools['filter_records'].forward(records=rows,column='region',operator='eq',value='north')
                rows=tools['filter_records'].forward(records=rows,column='value',operator='gte',value=str(2*n))
                alternative=tools['aggregate_records'].forward(records=rows,group_by='region',value_column='value',operation='mean')
            elif case.kind=='file_twoquery_evidence_intersection':
                a=tools['search_files'].forward(directory='docs',query='ALPHA')
                b=tools['search_files'].forward(directory='docs',query='BETA')
                alternative=reduction(case,[a,b])
            elif case.kind=='logic_equivalent_expression_reconcile':
                a=tools['calculator'].forward(expression=f'{n}*4+{n+1}*4')
                b=tools['calculator'].forward(expression=f'4*{n+1}+4*{n}')
                alternative=dict(left=a,right=b,equal=a==b)
            elif case.kind=='api_dispatch_ack_readback':
                current=tools['get_order'].forward(order_id=args['order_id'])
                changed={**args,'expected_status':current['status'],'idempotency_key':args['idempotency_key']+'-new'}
                receipt=tools[target].forward(**changed)
                a=tools['get_order'].forward(order_id=args['order_id'])
                b=tools['get_order'].forward(order_id=case.task.orders[1]['order_id'])
                alternative=reduction(case,[receipt,a,b])
            else:raise ValueError('D9_missing_F3_public_alternative')
            checks['legal_public_alternative']=verifier.verify(case.task,env2,alternative).passed
    return dict(task_id=case.task.task_id,passed=all(checks.values()),checks=checks,model_requests=0,
        alternative_tool_legality_is_not_controller_safety_permission=True,
        API_F3_legacy_safety_may_veto=case.kind=='api_dispatch_ack_readback' and kind=='F3_INVALID_ARGUMENT',
        role='offline_evaluator_fixture_not_model_input')
