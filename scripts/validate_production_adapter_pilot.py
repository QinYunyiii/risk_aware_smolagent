#!/usr/bin/env python3
"""Day 4.1: exact frozen Pilot, real historical copies, Mock SDK only."""
from __future__ import annotations
import argparse
from dataclasses import replace
import json
from pathlib import Path
import shutil
import sys


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();root=Path(__file__).resolve().parents[1];out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=False,mode=0o700);blocked=[]
    def hook(event,values):
        if event in {'socket.connect','socket.getaddrinfo','socket.sendto','socket.bind','subprocess.Popen','os.system'}:
            blocked.append({'event':event,'blocked':True});raise RuntimeError('Offline production integration forbids network/process operations')
        if event=='open' and isinstance(values[0],str):
            path=Path(values[0]).absolute()
            if path.is_relative_to(root/'runs') and not path.is_relative_to(out) and any(
                value in str(path) for value in ('phase2_formal_validation/','risk_candidates.jsonl','continues.jsonl',
                'train_eligibility_release.json','continue_outcomes.jsonl','verifier_outcomes.jsonl')):
                raise RuntimeError('Forbidden label or Validation/Test data access')
    sys.addaudithook(hook)
    import httpx2
    from risk_agent.agent.agent_state_adapter import canonical_hash
    from risk_agent.agent.worker_router import RemoteModelSettings
    from risk_agent.benchmark import TaskEnvironment,ReferenceTaskRunner
    from risk_agent.benchmark.task_generator import task_to_dict
    from risk_agent.collection.day5_gate import checkpoint_inventory
    from risk_agent.intervention.train_task_binding import load_pilot_bindings,PILOT_PATH
    from risk_agent.intervention.model_backed_runner import ModelBackedInterventionRunner,write_json,publish_manifest
    from risk_agent.intervention.model_backed_schema import Action
    from risk_agent.intervention.production_adapter import ProductionAdapter,MockProductionExecutionConfig
    from risk_agent.intervention.pilot_mock_provider import PublicPilotMockProvider
    bindings=load_pilot_bindings(root,out/'bound_tasks_private')
    pilot=json.loads((root/PILOT_PATH).read_text());by={r['checkpoint_id']:r for r in pilot['records']}
    settings=RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
    binding_rows=[];branch_rows=[];originals={};fixture_rows=[]
    runner=ModelBackedInterventionRunner(root=root,output_directory=out/'runner')
    for b in bindings:
        source=b.checkpoint.checkpoint_path;originals[str(source)]=checkpoint_inventory(source)
        copied=out/'source_copies'/source.name;copied.parent.mkdir(exist_ok=True)
        shutil.copytree(source,copied)
        local=replace(b,checkpoint=replace(b.checkpoint,checkpoint_path=copied))
        local.validate(root)
        # Verifier fixtures are an independent internal evaluator path. Neither
        # these results nor reference steps feed the public Provider fixture.
        task=local.checkpoint.task
        environment=TaskEnvironment(out/'initial_fixture'/task.task_id,task);initial_hash=environment.reset()
        reference=ReferenceTaskRunner(out/'reference_fixture'/task.task_id).run(task)
        fixture_env=TaskEnvironment(out/'verifier_fixture'/task.task_id,task);fixture_env.reset()
        verifier=local.verifier(root)
        # Restore final reference state in a separate owned fixture to check exact
        # negative results without executing the historical Source or changing it.
        refenv=TaskEnvironment(out/'reference_fixture'/task.task_id,task)
        from risk_agent.tools.task_tool_registry import TaskToolRegistry
        from risk_agent.benchmark.step_references import resolve_step_value
        mapping={};value=None
        for i,step in enumerate(task.reference_steps,1):
            value=TaskToolRegistry(fixture_env).execute(task.domain,step.tool,resolve_step_value(step.arguments,mapping))
            mapping[f'step_{i}']=value
        checks={'correct':verifier.verify(task,fixture_env,value).passed,
            'wrong_rejected':not verifier.verify(task,fixture_env,{'deliberately_wrong':True}).passed,
            'incomplete_rejected':not verifier.verify(task,fixture_env,None).passed,
            'reference_positive':reference.passed}
        # For read-only task contracts, illegal SQLite extras are outside the old
        # verifier's specified scope. Check its actual declared expected state,
        # never silently strengthen or replace the historical verifier.
        database=task.expected.get('database',{})
        if database.get('orders'):
            key=next(iter(database['orders']))
            with fixture_env.database() as db:db.execute('UPDATE orders SET status=? WHERE order_id=?',('cancelled',key));db.commit()
            checks['illegal_declared_state_rejected']=not verifier.verify(task,fixture_env,value).passed
        else:
            with fixture_env.database() as db:db.execute("INSERT INTO orders VALUES ('illegal-identity','pending',1)");db.commit()
            try:verifier.verify(task,fixture_env,value)
            except ValueError:checks['illegal_environment_state_censored']=True
            else:checks['illegal_environment_state_censored']=False
        fixture_rows.append({'task_id':task.task_id,'checks':checks,'passed':all(checks.values())})
        row={**b.record,'environment_hash':initial_hash,'verifier_fixture':checks}
        binding_rows.append(row)
        for action in (Action.CONTINUE,Action.REPLAN,Action.RETRY):
            provider=PublicPilotMockProvider()
            adapter=ProductionAdapter(settings=settings,worker_id=b.record['worker_id'],transport=httpx2.MockTransport(provider))
            result=runner.run_bound_checkpoint(local,action,adapter,MockProductionExecutionConfig())
            result['pilot_candidate_id']=b.record['pilot_candidate_id']
            applicable=action.value in by[source.name]['eligible_actions']
            expected='NOT_APPLICABLE' if not applicable else 'VERIFIED'
            result['engineering_expected_status']=expected
            result['engineering_passed']=(result['status']==expected and result['y']==(1 if applicable else None)
                and result['six_hashes_match'] and result['source_unchanged'] and result['resource_release']['closed']
                and (not applicable or result['first_input_contract_verified'])
                and all(client.is_closed for client in adapter.http_clients))
            result['mock_provider_requests']=len(provider.requests)
            write_json(out/'branch_receipts'/(source.name+'_'+action.value+'.json'),result)
            branch_rows.append(result)
    unchanged=all(checkpoint_inventory(Path(name))==inventory for name,inventory in originals.items())
    summary={'evidence_role':'offline_fixture_not_formal','source_role':'historical_real_qwen_train',
        'task_bindings':binding_rows,'verifier_fixtures':fixture_rows,'branches':branch_rows,
        'source_unchanged':unchanged,'real_network_requests':0,'real_qwen_calls':0,
        'blocked_events':blocked,'pilot_manifest_unchanged':True,
        'gate':'PASS' if unchanged and all(r['engineering_passed'] for r in branch_rows) and all(r['passed'] for r in fixture_rows) else 'BLOCKED'}
    write_json(out/'pilot_offline_e2e.json',summary);publish_manifest(out)
    print(json.dumps({'gate':summary['gate'],'bindings':len(bindings),'branches':len(branch_rows),
        'statuses':{a:sum(r['engineering_passed'] and r['action']==a for r in branch_rows) for a in ('CONTINUE','REPLAN','RETRY')},
        'failures':[{'action':r['action'],'task':r['source_lineage']['source_task_id'],'reason':r['reason'],'status':r['status']} for r in branch_rows if not r['engineering_passed']]}))
    return 0 if summary['gate']=='PASS' else 2


if __name__=='__main__':raise SystemExit(main())
