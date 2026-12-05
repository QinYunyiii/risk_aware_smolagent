"""Paired descriptive utility and fixed OOF policies, observed actions only."""
from __future__ import annotations

from collections import Counter
import numpy as np

EXCLUDED = {'NOT_APPLICABLE','SAFETY_VETO','INFRASTRUCTURE_CENSORING','UNVERIFIABLE','NOT_EXECUTED'}
COSTS = ('model_requests','total_tokens','tool_calls','wall_latency_seconds')


def observed(row: dict | None) -> bool:
    return bool(row and row.get('status') not in EXCLUDED and type(row.get('y')) is int and row['y'] in (0,1))


def paired_analysis(records: list[dict], pilot: list[dict], templates: dict[str,str],
                    *, repetitions: int = 2000, seed: int = 20261129) -> dict:
    index = {}
    for row in records:
        key = row['candidate_id'],row['action']
        if key in index: raise ValueError('Duplicate observed CP/action outcome')
        index[key] = row
    result = {}
    for action in ('REPLAN','RETRY'):
        pairs=[];statuses=Counter()
        for candidate in pilot:
            cid=candidate['pilot_candidate_id']
            if candidate['action_applicability'][action]['status'] != 'APPLICABLE':
                statuses['NOT_APPLICABLE']+=1;continue
            c=index.get((cid,'CONTINUE'));a=index.get((cid,action))
            if not observed(c) or not observed(a):
                for prefix,row in (('CONTINUE',c),(action,a)):
                    if not observed(row):statuses[prefix+':'+(row.get('status','UNVERIFIABLE') if row else 'NOT_EXECUTED')]+=1
                continue
            label={(0,1):'RESCUE',(1,0):'HARM',(1,1):'BOTH_SUCCESS',(0,0):'BOTH_FAILURE'}[c['y'],a['y']]
            pairs.append({'candidate_id':cid,'template_id':templates[candidate['checkpoint_id']],
                'continue_y':c['y'],'intervention_y':a['y'],'pair':label,'delta_y':a['y']-c['y'],
                'additional_cost':{name:(a[name]-c[name] if a.get(name) is not None and c.get(name) is not None else None)
                    for name in COSTS}})
        groups=sorted({p['template_id'] for p in pairs})
        interval=None;valid=0
        if len(groups)>=2:
            rng=np.random.default_rng(seed);draws=[]
            by={g:[p['delta_y'] for p in pairs if p['template_id']==g] for g in groups}
            for _ in range(repetitions):
                draw=[v for g in rng.choice(groups,len(groups),replace=True) for v in by[g]]
                draws.append(float(np.mean(draw)))
            interval=[float(np.quantile(draws,.025)),float(np.quantile(draws,.975))];valid=len(draws)
        counts=Counter(p['pair'] for p in pairs)
        continue_failures=sum(p['continue_y']==0 for p in pairs)
        continue_successes=sum(p['continue_y']==1 for p in pairs)
        result[action]={'paired_checkpoints':len(pairs),'template_clusters':len(groups),
            'counts':{name:counts[name] for name in ('RESCUE','HARM','BOTH_SUCCESS','BOTH_FAILURE')},
            'rescue_rate_given_continue_failure':counts['RESCUE']/continue_failures if continue_failures else None,
            'harm_rate_given_continue_success':counts['HARM']/continue_successes if continue_successes else None,
            'rescue_joint_rate':counts['RESCUE']/len(pairs) if pairs else None,
            'harm_joint_rate':counts['HARM']/len(pairs) if pairs else None,
            'continue_failure_denominator':continue_failures,'continue_success_denominator':continue_successes,
            'success_rate_difference':float(np.mean([p['delta_y'] for p in pairs])) if pairs else None,
            'paired_95_percent_interval':interval,'bootstrap_requested':repetitions,'bootstrap_valid':valid,
            'bootstrap_seed':seed,'interval_limitation':'insufficient_template_clusters' if len(groups)<2 else 'conditional_exploratory_train',
            'excluded_statuses':dict(statuses),'pairs':pairs,
            'paired_cost_observed_counts':{k:sum(p['additional_cost'][k] is not None for p in pairs) for k in COSTS},
            'mean_additional_cost':{k:float(np.mean([p['additional_cost'][k] for p in pairs if p['additional_cost'][k] is not None]))
                if any(p['additional_cost'][k] is not None for p in pairs) else None for k in COSTS}}
    action_metrics={}
    for action in ('CONTINUE','REPLAN','RETRY'):
        applicable=[p for p in pilot if p['action_applicability'][action]['status']=='APPLICABLE']
        started=[index[p['pilot_candidate_id'],action] for p in applicable if (p['pilot_candidate_id'],action) in index]
        valid=[r for r in started if observed(r)]
        public_error_ids={p['pilot_candidate_id'] for p in applicable if p['public_error_kind'] not in ('none','',None)}
        errors=[r for r in valid if r['candidate_id'] in public_error_ids]
        vetoes=sum(r['status']=='SAFETY_VETO' for r in started)
        action_metrics[action]={'applicable':len(applicable),'scheduled':len(pilot),
            'applicability_rate':len(applicable)/len(pilot) if pilot else None,
            'started':len(started),'observed':len(valid),'not_executed':len(applicable)-len(started),
            'completion_rate':sum(r['y'] for r in valid)/len(valid) if valid else None,
            'public_error_recovery_success_rate':sum(r['y'] for r in errors)/len(errors) if errors else None,
            'public_error_recovery_denominator':len(errors),'safety_veto_count':vetoes,
            'safety_veto_rate':vetoes/len(applicable) if applicable else None,
            'infrastructure_censoring':sum(r['status']=='INFRASTRUCTURE_CENSORING' for r in started),
            'unverifiable':sum(r['status']=='UNVERIFIABLE' for r in started)}
    return {'scope':'observed_historical_train_exploratory_pairs_only','results':result,'action_metrics':action_metrics,
        'independent_unit':'checkpoint; bootstrap clustered by template','branches_are_not_independent_samples':True}


def evaluate_policies(records: list[dict], pilot: list[dict], oof: list[dict], fold_manifest: dict) -> dict:
    index={}
    for row in records:
        key=row['candidate_id'],row['action']
        if key in index:raise ValueError('Duplicate CP/action')
        index[key]=row
    predictions={r['checkpoint_id']:r for r in oof}
    rows=[]
    for candidate in pilot:
        cid=candidate['pilot_candidate_id'];cp=candidate['checkpoint_id'];prediction=predictions[cp]
        template=prediction['template_id']
        if prediction['fold']!=fold_manifest['old_templates'][template]:
            raise ValueError('Policy risk prediction not from frozen held-out template fold')
        risk=prediction['p_failure']['logistic_regression']
        retry_applicable=candidate['action_applicability']['RETRY']['status']=='APPLICABLE'
        retry_veto=index.get((cid,'RETRY'),{}).get('status')=='SAFETY_VETO'
        retry_ok=retry_applicable and not retry_veto
        replan_ok=candidate['action_applicability']['REPLAN']['status']=='APPLICABLE'
        replan_veto=index.get((cid,'REPLAN'),{}).get('status')=='SAFETY_VETO'
        replan_ok=replan_ok and not replan_veto
        intervention='RETRY' if retry_ok else ('REPLAN' if replan_ok else 'CONTINUE')
        static=intervention if candidate['public_error_kind'] not in ('none','',None) else 'CONTINUE'
        choices={'ALWAYS_CONTINUE':'CONTINUE','ALWAYS_REPLAN':'REPLAN' if replan_ok else None,
            'STATIC_RULE':static,'RISK_BASED':None if risk is None else (intervention if risk>=.5 else 'CONTINUE')}
        available=[index[cid,a] for a in ('CONTINUE','REPLAN','RETRY') if (cid,a) in index and observed(index[cid,a])
            and (a!='RETRY' or retry_ok) and (a!='REPLAN' or replan_ok)]
        choices['OBSERVED_ORACLE']=max(available,key=lambda r:r['y'])['action'] if available else None
        for name,action in choices.items():
            value=index.get((cid,action)) if action else None
            rows.append({'candidate_id':cid,'checkpoint_id':cp,'template_id':template,'policy':name,
                'oof_p_failure':risk,'oof_fold':prediction['fold'],'chosen_action':action,
                'status':value['status'] if value else ('NOT_EXECUTED' if action else 'POLICY_UNDEFINED_OR_NOT_APPLICABLE'),
                'y':value['y'] if observed(value) else None,
                'cost':{k:value.get(k) if observed(value) else None for k in COSTS},
                'action_requires_live_safety_check':not observed(value),
                'oracle_is_upper_bound_only':name=='OBSERVED_ORACLE'})
    summaries={}
    for name in ('ALWAYS_CONTINUE','ALWAYS_REPLAN','STATIC_RULE','RISK_BASED','OBSERVED_ORACLE'):
        chosen=[r for r in rows if r['policy']==name];valid=[r for r in chosen if r['y'] is not None]
        summaries[name]={'observed_support':len(valid),'scheduled':len(chosen),
            'observed_success_rate':sum(r['y'] for r in valid)/len(valid) if valid else None,
            'missing_or_veto_or_undefined':dict(Counter(r['status'] for r in chosen if r['y'] is None)),
            'mean_cost':{k:float(np.mean([r['cost'][k] for r in valid if r['cost'][k] is not None]))
                if any(r['cost'][k] is not None for r in valid) else None for k in COSTS}}
    common=[c['pilot_candidate_id'] for c in pilot if all(
        any(r['candidate_id']==c['pilot_candidate_id'] and r['policy']==name and r['y'] is not None for r in rows)
        for name in summaries)]
    for name,summary in summaries.items():
        values=[r['y'] for r in rows if r['policy']==name and r['candidate_id'] in common]
        summary['common_support_success_rate']=sum(values)/len(values) if values else None
    return {'scope':'offline_observed_action_replay_not_deployed_policy','fixed_risk_model':'logistic_regression',
        'threshold':.5,'OOF_template_excluded':True,'oracle_only_upper_bound':True,'missing_actions_imputed':False,
        'common_observed_support':common,'policy_summaries':summaries,'rows':rows,
        'generalization_or_causal_claim':False,'utility_cost_weights_tuned':False}
