"""Read-only raw evidence audit and deterministic, sanitized Pilot exports."""
from collections import Counter
import argparse
import hashlib
import json
from pathlib import Path
import random
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from risk_agent.agent.agent_state_adapter import canonical_hash
DEST='docs/phase2/audits/'


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):return json.loads(path.read_text())


def verify_run(base):
    inventory=read(base/'artifact_manifest.json')
    for name,item in inventory.items():
        path=(base/name).resolve()
        if (not path.is_relative_to(base.resolve()) or not path.is_file()
                or path.stat().st_size!=item['size_bytes'] or sha(path)!=item['sha256']):
            raise ValueError('D8_RAW_ARTIFACT_CHANGED:'+name)
    return inventory


def json_bytes(value):return (json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()


def cost_intervals(comparison):
    pairs=comparison['pairs'];costs={r['checkpoint_id']:r for r in comparison['costs']}
    strata={}
    for p in pairs:strata.setdefault(p['domain'],{}).setdefault(p['template_id'],[]).append(p['checkpoint_id'])
    keys=['delta_joint_tokens','delta_tool_calls','delta_recovery_latency']
    if not pairs:return {'status':'NO_PAIRS'}
    if any(len(clusters)<2 for clusters in strata.values()):
        return dict(status='UNKNOWN_NOT_ESTIMABLE_SINGLE_TEMPLATE_PER_STRATUM',
            means={k:sum(v[k] for v in costs.values())/len(costs) for k in keys},
            paired_deltas=list(costs.values()),confidence_intervals=None)
    rng=random.Random(20261208);samples={k:[] for k in keys}
    for _ in range(10000):
        selected=[]
        for clusters in strata.values():
            for name in rng.choices(list(clusters),k=len(clusters)):selected.extend(clusters[name])
        for key in keys:samples[key].append(sum(costs[cp][key] for cp in selected)/len(selected))
    return dict(status='DESCRIPTIVE_SMALL_CLUSTER_BOOTSTRAP',
        means={k:sum(v[k] for v in costs.values())/len(costs) for k in keys},
        confidence_intervals={k:[sorted(v)[249],sorted(v)[9749]] for k,v in samples.items()},
        paired_deltas=list(costs.values()),replicates=10000,seed=20261208)


def build(base):
    base=base.resolve();inventory=verify_run(base);raw=read(base/'pilot_results.json')
    frozen=read(ROOT/'docs/phase2/audits/p2_d8_pilot_manifest.json')
    definitions={c['task_id']:c for c in frozen['cases']}
    for name,digest in frozen['dependencies'].items():
        if sha(ROOT/name)!=digest:raise ValueError('D8_EXECUTED_DEPENDENCY_CHANGED:'+name)
    for task_id,definition in definitions.items():
        private=base/'collection/private_cases'/task_id
        if (canonical_hash(read(private/'task_spec_private.json'))!=definition['hashes']['task_spec_hash']
                or canonical_hash(read(private/'fault_private.json'))!=definition['hashes']['fault_config_hash']):
            raise ValueError('D8_PRIVATE_INSTANCE_CHANGED:'+task_id)
    rows=[];cp_rows=[];source_rows=[]
    for branch in raw['branches']:
        row={k:branch.get(k) for k in ['task_id','template_id','domain','checkpoint_id','action','status','y',
            'failure_category','cost','prompt_tokens','completion_tokens','recovery_latency_seconds',
            'six_hashes_match','initial_hashes','initial_budget','initial_model_calls','initial_step',
            'final_model_calls','final_step','actual_first_model_input_hash','expected_first_model_input_hash',
            'baseline_next_input_hash','intervention_prompt_hash','action_delta_hash',
            'first_input_contract_verified','client_closed','source_unchanged']}
        row['research_dataset_eligible']=False
        row['verifier_passed']=(branch.get('outcome') or {}).get('verifier_passed')
        row['verifier_checks']=(branch.get('outcome') or {}).get('verifier_checks')
        row['raw_result_ref']=str((Path(branch['directory'])/'result.json').relative_to(ROOT))
        if branch['status']=='BUDGET_EXHAUSTION':
            row['budget_exhaustion_kind']='MODEL_REQUEST_LIMIT_EXHAUSTION' if branch['final_model_calls']==10 else 'AGENT_STEP_LIMIT'
        else:row['budget_exhaustion_kind']=None
        row['failure_taxonomy']=('NOT_APPLICABLE' if branch['status']=='NOT_APPLICABLE' else
            row['budget_exhaustion_kind'] or (branch['failure_category'] if branch['failure_category'] in
            ('OUTPUT_TYPE_ERROR','OUTPUT_SCHEMA_ERROR','SAFETY_VETO','INFRASTRUCTURE_CENSORING') else
            'TASK_FAILURE' if branch.get('y')==0 else None))
        rows.append(row)
    for source in raw['source_rows']:
        definition=definitions[source['task_id']]
        root=Path(source['directory']).resolve();s=dict(source)
        s['template_id']=definition['template_id'];s['directory']=str(root.relative_to(ROOT))
        s['audit_only_assigned_fault']=definition['fault_type']
        # Preserve the original record and distinguish a final response at call3
        # from a genuine exhausted preterminal Source. No historical label edit.
        s['derived_source_status']=('CHECKPOINT_CAPTURED' if source['checkpoint_id'] else
            'SOURCE_TERMINAL_NO_CP' if 'source_terminal_verifier' in source else source['status'])
        source_rows.append(s)
        cp=dict(task_id=source['task_id'],template_id=definition['template_id'],domain=source['domain'],
            checkpoint_id=source['checkpoint_id'],source_status=s['derived_source_status'],
            original_source_reason=source.get('reason'),audit_only_assigned_fault=definition['fault_type'],
            audit_only_source_fault_triggered=source['fault_triggered'],research_dataset_eligible=False)
        if source['checkpoint_id']:
            capture=read(root/'capture.json');features=read(root/'X_t.json')
            path=root/'checkpoints'/source['checkpoint_id'];manifest=read(path/'manifest.json')
            cp.update(capture_step=capture['capture_step'],public_triggers=capture['public_triggers'],
                captured_at=manifest['identity']['created_at'],six_hashes=capture['hashes'],
                checkpoint_manifest_sha256=sha(path/'manifest.json'),X_t=features['X_t'],
                feature_provenance={k:v for k,v in features.items() if k!='X_t'},
                prefix_feature_artifact=str((root/'X_t.json').relative_to(ROOT)),
                task_fixture_hashes=definition['hashes'])
        else:cp.update(capture_step=None,X_t=None,actions='NOT_RUN_NO_CHECKPOINT')
        cp_rows.append(cp)
    wire=[r for p in base.glob('collection/source/*/wire.json') for r in read(p)]
    wire += [r for p in base.glob('collection/branches/*/production_wire_audit.json') for r in read(p)]
    actual={k:sum(t['cost'][k] for t in raw['budget_ledger']) for k in ['model_requests','joint_tokens','tool_calls','wall_seconds']}
    assert actual['model_requests']==len(wire)==140
    assert actual['joint_tokens']==sum(r['raw_response_snapshot']['usage']['total_tokens'] for r in wire)
    assert all(w['http_status']==200 and not w['transport_error_type'] for w in wire)
    source_cost={k:sum(s['cost'][k] for s in source_rows) for k in actual}
    for source in source_rows:
        assert all(source['cost'][k]<=limit for k,limit in [('model_requests',3),('joint_tokens',27648),('tool_calls',6),('wall_seconds',180)])
        branches=[r for r in raw['branches'] if r['task_id']==source['task_id']]
        if not source['checkpoint_id']:
            assert not branches;continue
        assert len(branches)==3 and len({r['workspace'] for r in branches})==3
        assert len({r['sqlite_inode'] for r in branches})==3
        assert len({json.dumps(r['initial_hashes'],sort_keys=True) for r in branches})==1
        assert len({json.dumps(r['initial_budget'],sort_keys=True) for r in branches})==1
        for branch in branches:
            b=branch['initial_budget']
            assert b['max_tokens']==50000 and b['max_tool_calls']==12 and b['max_latency_seconds']==900
            assert branch['initial_model_calls']==source['cost']['model_requests']
            assert b['tokens_used']==source['cost']['joint_tokens'] and b['tool_calls_used']==source['cost']['tool_calls']
            assert source['cost']['model_requests']+branch['cost']['model_requests']<=10
            assert source['cost']['joint_tokens']+branch['cost']['joint_tokens']<=50000
            assert source['cost']['tool_calls']+branch['cost']['tool_calls']<=12
    preflight={k:sum(c.get('actual',c['reserved'])[k] for c in raw['preflight_quota']['claims'].values())
        for k in raw['preflight_quota']['limits']}
    ssh=[read(p) for p in base.glob('preflight/**/ssh_audit.json')]
    gets=[read(p) for p in base.glob('preflight/get_*/b0.json')]
    soft=read(base/'software_metadata/audit.json')
    releases=[read(p) for p in base.glob('collection/source/*/resource_release.json')]
    integrity=dict(raw_manifest_members=len(inventory),raw_manifest_sha256=sha(base/'artifact_manifest.json'),
        raw_artifact_hashes_all_match=True,source_checkpoint_unchanged=all(r['source_unchanged'] for r in rows),
        six_hash_verified_restores=sum(r['six_hashes_match'] for r in rows),
        executed_branch_first_input_contracts_verified=sum(r['first_input_contract_verified'] for r in rows),
        branch_clients_closed=sum(r['client_closed'] for r in rows),
        source_clients_closed=len(releases)==12 and all(r['closed'] and not r['cleanup_errors'] for r in releases),
        SSH_attempts=len(ssh)+1,SSH_all_exit_zero=all(r['ssh_exit_code']==0 for r in ssh+[soft]),
        SSH_all_reaped=all(r['ssh_process_reaped'] for r in ssh),
        SSH_proxy_release_confirmed=all(r['release_confirmed'] for r in ssh) and soft['release']['released'],
        authenticated_GETs=len(gets),GET_TLS_and_release_verified=all(r['http_status']==200 and r['TLS_verified'] and r['client_closed'] for r in gets),
        real_model_requests=len(wire),all_model_HTTP200=True,provider_response_rows=140,parsing_rows=140)
    comparisons=[{**r,'cost_analysis':cost_intervals(r),'zero_discordance_interval_is_not_equivalence_proof':True}
        for r in raw['paired_comparisons']]
    result={k:raw[k] for k in ['schema_version','status','run_id','execution_commit','approval_reference',
        'research_dataset_eligible','offline_fixture','planned_source_attempts','source_attempts','effective_checkpoints',
        'domain_CP_counts','batch_closed','batch_failed','automatic_retries','worker_failover','worker_id',
        'model_id','vllm_version','scope','expansion48_started','risk_training_performed','limitations']}
    result.update(actual_executed_branches=sum(r['y'] is not None for r in rows),
        action_checks_including_NA=len(rows),RETRY_NA=sum(r['status']=='NOT_APPLICABLE' for r in rows),
        per_action=raw['per_action'],paired_comparisons=comparisons,actual_total_cost=actual,
        source_cost=source_cost,source_rows=source_rows,evidence_integrity=integrity,
        failure_counts=dict(Counter(r['failure_taxonomy'] for r in rows if r['failure_taxonomy'])),
        output_type_errors=0,output_schema_errors=0,infrastructure_censoring=0,safety_veto=0,
        actual_prompt_tokens=sum(r['raw_response_snapshot']['usage']['prompt_tokens'] for r in wire),
        actual_completion_tokens=sum(r['raw_response_snapshot']['usage']['completion_tokens'] for r in wire),
        frozen_manifest_sha256=sha(ROOT/'docs/phase2/audits/p2_d8_pilot_manifest.json'),
        raw_run_ref=str(base.relative_to(ROOT)),raw_results_sha256=sha(base/'pilot_results.json'),
        statistical_population='11 selected CPs from 12 exposed-template engineering tasks; not independent Test',
        derived_source_reason_disclosure='One call3 Source final result has raw reason SOURCE_MODEL_REQUEST_LIMIT_NO_CP; derived status is SOURCE_TERMINAL_NO_CP. No raw rewrite or Continue label.')
    budget=dict(run_id=raw['run_id'],execution_commit=raw['execution_commit'],actual=actual,
        hard_limits=raw['cohort_quota']['limits'],source=source_cost,per_action=raw['per_action'],
        tasks=raw['budget_ledger'],preflight=preflight,
        prompt_tokens=result['actual_prompt_tokens'],completion_tokens=result['actual_completion_tokens'],
        source_counted_once=True,runtime_reset=False,source_and_each_branch_original_limits_unchanged=True,
        filesystem_estimated_cohort_seconds=(base/'artifact_manifest.json').stat().st_mtime-(base/'authorization_record.json').stat().st_mtime,
        cohort_time_estimate_is_not_monotonic_receipt=True,cohort_wall_cap_seconds=64800,
        request_limit_utilization=actual['model_requests']/336,joint_token_utilization=actual['joint_tokens']/1800000,
        tool_limit_utilization=actual['tool_calls']/408,research_dataset_eligible=False)
    verify_run(base)
    return {DEST+'p2_d8_pilot_results.json':result,DEST+'p2_d8_checkpoint_ledger.json':dict(run_id=raw['run_id'],rows=cp_rows),
        DEST+'p2_d8_branch_results.json':dict(run_id=raw['run_id'],rows=rows,
            not_run_no_checkpoint=[r['task_id'] for r in cp_rows if r['checkpoint_id'] is None]),
        DEST+'p2_d8_budget_ledger.json':budget}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',type=Path,required=True);parser.add_argument('--check',action='store_true')
    args=parser.parse_args();base=args.run_dir.resolve()
    if not base.is_relative_to(ROOT/'runs'):parser.error('private run required')
    for name,value in build(base).items():
        path=ROOT/name;data=json_bytes(value)
        if args.check:
            if path.read_bytes()!=data:raise SystemExit('derived_artifact_drift:'+name)
        else:
            with path.open('xb') as f:f.write(data)
    print('D8_EXPORT_VERIFIED; raw run unchanged; no experiment executed')
