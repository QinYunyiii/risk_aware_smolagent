#!/usr/bin/env python3
"""Offline Train-only OOF models and observed-action analysis; no live client."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from importlib.metadata import version


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--batch',type=Path,help='Private production batch_results.json, optional')
    parser.add_argument('--plots',action='store_true')
    args=parser.parse_args()
    os.umask(0o077)
    root=Path(__file__).resolve().parents[1]
    output=args.output.resolve();output.mkdir(parents=True,exist_ok=False,mode=0o700)
    from risk_agent.intervention.model_backed_runner import write_json,publish_manifest
    from risk_agent.prediction.recovery_bench_oof import frozen_template_folds,run_oof
    from risk_agent.prediction.train_evidence import load_train
    from risk_agent.intervention.train_task_binding import PILOT_PATH,PILOT_SHA,checked
    from risk_agent.intervention.observed_policy_evaluation import paired_analysis,evaluate_policies
    sources=['scripts/analyze_recovery_bench.py',
        'src/risk_agent/prediction/recovery_bench_oof.py','src/risk_agent/prediction/formal_logistic.py',
        'src/risk_agent/prediction/formal_metrics.py','src/risk_agent/prediction/train_evidence.py',
        'src/risk_agent/collection/formal_features.py','src/risk_agent/collection/saved_expansion_cases.py',
        'src/risk_agent/intervention/observed_policy_evaluation.py',
        'src/risk_agent/prediction/recovery_bench_plots.py',
        'docs/phase2/audits/recovery_bench_oof_fold_manifest_v1.json']
    write_json(output/'source_context.json',{
        'repository_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
        'uncommitted_source_tree':bool(subprocess.check_output(['git','status','--porcelain'],cwd=root)),
        'source_sha256':{name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in sources},
        'packages':{name:version(name) for name in ['numpy','scikit-learn','joblib','openai','smolagents']},
        'numerical_threads':{name:os.environ.get(name) for name in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']},
        'real_network_requests':0,'dataset_scope':'historical95_train_only',
        'hyperparameter_or_threshold_search':False})
    # Freeze the mapping before accessing labels. No new Source labels exist yet.
    folds=frozen_template_folds(root)
    public_fold=json.loads((root/'docs/phase2/audits/recovery_bench_oof_fold_manifest_v1.json').read_bytes())
    if public_fold!=folds:raise ValueError('Published fold freeze differs from immutable sources')
    write_json(output/'fold_manifest.json',folds)
    profile=json.loads((root/'configs/p2_d4_day1_access_v1.json').read_bytes())
    rows,lineage=load_train(root,root/profile['train_proof'],profile['train_proof_sha256'])
    if (len(rows),sum(r['y_failure'] for r in rows),len({r['template_id'] for r in rows}))!=(95,10,48):
        raise ValueError('Historical arm changed')
    result,final=run_oof(rows,folds)
    for name,value in result.items():write_json(output/(name+'.json'),value)
    write_json(output/'train_lineage.json',lineage)
    if final is not None:
        import joblib
        joblib.dump(final,output/'fixed_logistic_final_train.joblib')
    # New-data arm is intentionally not a duplicate of A when collection is blocked.
    write_json(output/'track_b_state.json',{'status':'NOT_EXECUTED_NO_NEW_QUALIFIED_OBSERVATIONS',
        'new_source_attempts':0,'new_valid_checkpoints':0,'research_dataset_eligible':False,
        'reason':'48-task collection has not run; do not substitute planned counts or B2 branches'})
    pilot=json.loads(checked(root,PILOT_PATH,PILOT_SHA))['records']
    batch={'branches':[],'status':'NOT_EXECUTED'}
    if args.batch:
        path=args.batch.resolve()
        if not path.is_relative_to(root/'runs') or path.name!='batch_results.json':
            raise ValueError('Only a private production batch artifact is accepted')
        inventory=json.loads((path.parent/'artifact_manifest.json').read_bytes())
        for name,record in inventory.items():
            member=(path.parent/name).resolve()
            if (not member.is_relative_to(path.parent) or member.stat().st_size!=record['size_bytes']
                    or hashlib.sha256(member.read_bytes()).hexdigest()!=record['sha256']):
                raise ValueError('Batch artifact manifest failed')
        batch=json.loads(path.read_bytes())
        if (batch['evidence_role']!='live_engineering_pilot_not_formal'
                or batch['research_dataset_eligible'] is not False
                or any(r.get('transport_mode')!='LiveHTTPTransport' for r in batch['branches'])):
            raise ValueError('Mock or falsely promoted batch is not a real observation')
        write_json(output/'batch_lineage.json',{'path':str(path.relative_to(root)),
            'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'manifest_members_verified':len(inventory),
            'original_status':batch['status'],'batch_status_changed':False})
    templates={r['checkpoint_id']:r['template_id'] for r in rows}
    pairs=paired_analysis(batch['branches'],pilot,templates)
    policies=evaluate_policies(batch['branches'],pilot,result['predictions'],folds)
    write_json(output/'paired_results.json',pairs);write_json(output/'policy_results.json',policies)
    if args.plots:
        from risk_agent.prediction.recovery_bench_plots import make_plots
        make_plots(output,result,pairs,policies,batch)
    publish_manifest(output)
    print(json.dumps({'status':'OFFLINE_ANALYSIS_COMPLETED','rows':95,'failures':10,
        'new_rows':0,'batch_status':batch['status'],'output':str(output),
        'metrics':{m:{k:v.get(k) for k in ('auroc','auprc','brier_score','log_loss')}
            for m,v in result['summary']['model_metrics'].items()}}))
    return 0


if __name__=='__main__':raise SystemExit(main())
