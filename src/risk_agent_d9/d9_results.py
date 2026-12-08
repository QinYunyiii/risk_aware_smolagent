"""Descriptive paired Pilot analysis; no model fitting and no fabricated labels."""
from collections import Counter
import math
import random


def paired(rows,action):
    by={}
    for row in rows:by.setdefault(row['checkpoint_id'],{})[row['action']]=row
    counts=Counter();pairs=[];costs=[]
    for cp,actions in by.items():
        c,a=actions.get('CONTINUE'),actions.get(action)
        if not c or not a or c.get('y') is None or a.get('y') is None:
            counts['EXCLUDED_INCOMPLETE_PAIR']+=1;continue
        y,z=c['y'],a['y'];name=('BOTH_FAILURE','RESCUE','HARM','BOTH_SUCCESS')[y*2+z]
        counts[name]+=1
        pairs.append(dict(checkpoint_id=cp,delta=z-y,template_id=a['template_id'],domain=a['domain']))
        costs.append(dict(checkpoint_id=cp,delta_joint_tokens=a['cost']['joint_tokens']-c['cost']['joint_tokens'],
            delta_tool_calls=a['cost']['tool_calls']-c['cost']['tool_calls'],
            delta_recovery_latency=a['recovery_latency_seconds']-c['recovery_latency_seconds']))
    n=len(pairs);rescue=counts['RESCUE'];harm=counts['HARM'];d=rescue+harm
    p=min(1.,2*sum(math.comb(d,k) for k in range(min(rescue,harm)+1))/2**d) if d else (1. if n else None)
    rng=random.Random(20261208);strata={};samples=[]
    for row in pairs:strata.setdefault(row['domain'],{}).setdefault(row['template_id'],[]).append(row['delta'])
    if n:
        for _ in range(10000):
            values=[]
            for clusters in strata.values():
                names=list(clusters)
                for name in rng.choices(names,k=len(names)):values.extend(clusters[name])
            samples.append(sum(values)/len(values))
        samples.sort()
    c_fail=counts['BOTH_FAILURE']+rescue;c_success=counts['BOTH_SUCCESS']+harm
    estimable=bool(n) and all(len(clusters)>=2 for clusters in strata.values())
    return dict(action=action,paired_checkpoints=n,counts=dict(counts),rescue_count=rescue,harm_count=harm,
        success_rate_difference=(rescue-harm)/n if n else None,
        rescue_rate_given_C_failure=rescue/c_fail if c_fail else None,
        harm_rate_given_C_success=harm/c_success if c_success else None,
        C_failure_denominator=c_fail,C_success_denominator=c_success,
        nominal_McNemar_exact_p=p,cluster_bootstrap_95_percent=[samples[249],samples[9749]] if estimable else None,
        bootstrap_interval_status='DESCRIPTIVE_CLUSTERED' if estimable else 'UNKNOWN_INSUFFICIENT_TEMPLATE_CLUSTERS',
        template_clusters=len({r['template_id'] for r in pairs}),bootstrap_replicates=len(samples),
        costs=costs,pairs=pairs,inference='descriptive_engineering_pilot_not_power_or_generalization_proof')


def summarize(batch,runner,*,status,failure):
    actions={}
    for action in ('CONTINUE','RETRY','REPLAN'):
        rows=[r for r in runner.results if r['action']==action]
        labels=[r['y'] for r in rows if r.get('y') is not None]
        actions[action]=dict(executed_or_checked=len(rows),labelled=len(labels),success=sum(labels),
            failure=len(labels)-sum(labels),success_rate=sum(labels)/len(labels) if labels else None,
            statuses=dict(Counter(r['status'] for r in rows)),
            cost={k:sum(r['cost'][k] for r in rows) for k in ('model_requests','joint_tokens','tool_calls','wall_seconds')})
    comparisons=[paired(runner.results,a) for a in ('RETRY','REPLAN')]
    ordered=sorted((r for r in comparisons if r['nominal_McNemar_exact_p'] is not None),key=lambda r:r['nominal_McNemar_exact_p'])
    high=0.
    for i,row in enumerate(ordered):
        high=max(high,min(1.,(2-i)*row['nominal_McNemar_exact_p']));row['Holm_adjusted_p']=high
    return dict(schema_version=1,status=status,run_id=batch.run_id,execution_commit=batch.commit,
        approval_reference=batch.reference,research_dataset_eligible=False,
        offline_fixture=batch.offline,planned_source_attempts=48,source_attempts=sum(r.get('source_attempted',False) for r in runner.sources),
        effective_checkpoints=sum(bool(r['checkpoint_id']) for r in runner.sources),
        domain_CP_counts=dict(Counter(r['domain'] for r in runner.sources if r['checkpoint_id'])),
        source_rows=runner.sources,branches=runner.results,per_action=actions,paired_comparisons=comparisons,
        not_attempted_tasks=[b.case.task.task_id for b in batch.bindings if b.case.task.task_id not in {r['task_id'] for r in runner.sources if r.get('source_attempted')}],
        budget_ledger=batch.receipts,cohort_quota=batch.quota.receipt(),preflight_quota=batch.preflight_quota.receipt(),
        batch_closed=batch.closed,batch_failed=batch.failed,failure=failure,automatic_retries=0,
        worker_failover=False,worker_id='worker-0',model_id='Qwen/Qwen3-8B',
        vllm_version='UNKNOWN',scope='EXPLORATORY_EXPANSION48_NOT_FORMAL_TRAIN_OR_TEST',
        cohort_wall_seconds=batch.clock()-batch.started,stop_reason=batch.stop_reason,
        warnings_80_percent=list(batch.warnings),
        expansion48_started=True,risk_training_performed=False,
        limitations=['exploratory_sample','historically_exposed_templates','conditional_RETRY_population',
            'software_loaded_version_not_proven','cluster_bootstrap_approximate','zero_discordance_does_not_prove_equivalence'])
