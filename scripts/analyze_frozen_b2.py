#!/usr/bin/env python3
"""Offline paired B2 analysis, reusing an immutable existing Train OOF artifact.

No fitting, collection, model client or network operation is implemented here.
The OOF manifest digest must be supplied explicitly; original labels and model
weights are never replaced with outcomes from these engineering branches.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

from risk_agent.intervention.model_backed_runner import write_json,publish_manifest
from risk_agent.intervention.observed_policy_evaluation import paired_analysis,evaluate_policies
from risk_agent.intervention.train_task_binding import checked,PILOT_PATH,PILOT_SHA
from risk_agent.agent.agent_state_adapter import canonical_hash
import numpy as np


def paired_cost_intervals(pairs: dict, *, repetitions: int = 2000, seed: int = 20261129) -> dict:
    """Template-cluster draws of paired costs; never treat action branches as iid."""
    result={}
    for action,record in pairs['results'].items():
        rows=record['pairs'];groups=sorted({r['template_id'] for r in rows})
        names=('model_requests','total_tokens','tool_calls','wall_latency_seconds')
        values={k:[] for k in names};rng=np.random.default_rng(seed)
        if len(groups)>=2:
            grouped={g:[r for r in rows if r['template_id']==g] for g in groups}
            for _ in range(repetitions):
                draw=[r for g in rng.choice(groups,len(groups),replace=True) for r in grouped[g]]
                for name in names:
                    available=[r['additional_cost'][name] for r in draw if r['additional_cost'][name] is not None]
                    if available:values[name].append(float(np.mean(available)))
        result[action]={'paired_CP':len(rows),'template_clusters':len(groups),
            'intervals':{k:{'lower':float(np.quantile(v,.025)) if v else None,
                'upper':float(np.quantile(v,.975)) if v else None,'valid_resamples':len(v),
                'undefined_resamples':repetitions-len(v)} for k,v in values.items()}}
    return {'unit':'template_id','repetitions':repetitions,'seed':seed,'model_refits':0,
        'scope':'conditional_on_observed_engineering_pairs','results':result}


def verified_manifest(directory: Path, expected_sha256: str | None = None) -> dict:
    raw=(directory/'artifact_manifest.json').read_bytes()
    if expected_sha256 is not None and hashlib.sha256(raw).hexdigest()!=expected_sha256:
        raise ValueError('Input manifest digest differs from the explicit reference')
    index=json.loads(raw)
    for name,row in index.items():
        target=(directory/name).resolve()
        if (not target.is_relative_to(directory.resolve()) or target.stat().st_size!=row['size_bytes']
                or hashlib.sha256(target.read_bytes()).hexdigest()!=row['sha256']):
            raise ValueError('Input manifest member failed integrity: '+name)
    return index


def analyze(*, root: Path, batch_path: Path, oof_directory: Path, oof_manifest_sha256: str,
            output: Path, plots: bool = False) -> dict:
    root=root.resolve();batch_path=batch_path.resolve();oof_directory=oof_directory.resolve()
    if (not batch_path.is_relative_to(root/'runs') or batch_path.name!='batch_results.json'
            or not oof_directory.is_relative_to(root/'runs')):
        raise ValueError('Only private local run evidence is accepted')
    batch_index=verified_manifest(batch_path.parent)
    oof_index=verified_manifest(oof_directory,oof_manifest_sha256)
    required={'summary.json','predictions.json','folds.json','fold_manifest.json','source_context.json'}
    if not required<=oof_index.keys() or 'batch_results.json' not in batch_index:
        raise ValueError('Required evidence is not bound by its manifest')
    batch=json.loads(batch_path.read_bytes())
    if (batch['status']!='ENGINEERING_COMPLETED'
            or batch['evidence_role']!='live_engineering_pilot_not_formal'
            or batch['research_dataset_eligible'] is not False or len(batch['branches'])!=27
            or len(batch['not_applicable'])!=9 or batch['batch']['completed_CP_count']!=12
            or any(r.get('transport_mode')!='LiveHTTPTransport' for r in batch['branches'])):
        raise ValueError('A complete real frozen engineering B2 is required')
    result={n:json.loads((oof_directory/(n+'.json')).read_bytes()) for n in ('summary','predictions','folds')}
    folds=json.loads((oof_directory/'fold_manifest.json').read_bytes())
    current=json.loads((root/'docs/phase2/audits/recovery_bench_oof_fold_manifest_v1.json').read_bytes())
    summary=result['summary'];predictions=result['predictions']
    if (folds!=current or summary['fold_manifest_sha256']!=canonical_hash(folds)
            or summary['n']!=95 or summary['failures']!=10 or len(predictions)!=95
            or summary['exploratory_new_data_included'] is not False
            or len({r['checkpoint_id'] for r in predictions})!=95):
        raise ValueError('Only the frozen historical 95-row OOF arm may be reused')
    source_context=json.loads((oof_directory/'source_context.json').read_bytes())
    for name in ('src/risk_agent/prediction/recovery_bench_oof.py',
            'src/risk_agent/prediction/formal_logistic.py','src/risk_agent/prediction/formal_metrics.py',
            'src/risk_agent/collection/formal_features.py'):
        if hashlib.sha256((root/name).read_bytes()).hexdigest()!=source_context['source_sha256'][name]:
            raise ValueError('Frozen OOF numerical source changed')
    pilot=json.loads(checked(root,PILOT_PATH,PILOT_SHA))['records']
    planned=[(p['pilot_candidate_id'],p['checkpoint_id'],a) for p in pilot
        for a in ('CONTINUE','REPLAN','RETRY') if p['action_applicability'][a]['status']=='APPLICABLE']
    actual=[(r['candidate_id'],r['checkpoint_id'],r['action']) for r in batch['branches']]
    if actual!=planned:raise ValueError('B2 differs from the exact frozen CP/action order')
    templates={r['checkpoint_id']:r['template_id'] for r in predictions}
    pairs=paired_analysis(batch['branches'],pilot,templates)
    policies=evaluate_policies(batch['branches'],pilot,predictions,folds)
    old={r['checkpoint_id']:1-r['y_failure'] for r in predictions}
    comparisons=[{'candidate_id':r['candidate_id'],'checkpoint_id':r['checkpoint_id'],
        'historical_continue_y':old[r['checkpoint_id']],'new_continue_y':r['y'],
        'disagreement':None if r['y'] is None else old[r['checkpoint_id']]!=r['y']}
        for r in batch['branches'] if r['action']=='CONTINUE']
    output.mkdir(parents=True,exist_ok=False,mode=0o700)
    context={'repository_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
        'uncommitted_source_tree':bool(subprocess.check_output(['git','status','--porcelain'],cwd=root)),
        'batch_ref':str(batch_path.relative_to(root)),'batch_sha256':hashlib.sha256(batch_path.read_bytes()).hexdigest(),
        'batch_manifest_members_verified':len(batch_index),'oof_ref':str(oof_directory.relative_to(root)),
        'oof_manifest_sha256':oof_manifest_sha256,'oof_manifest_members_verified':len(oof_index),
        'numerical_fits':0,'network_requests':0,'new_source_attempts':0,'formal_dataset_promotion':False,
        'source_sha256':{n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in (
            'scripts/analyze_frozen_b2.py','src/risk_agent/intervention/observed_policy_evaluation.py',
            'src/risk_agent/prediction/recovery_bench_plots.py')}}
    write_json(output/'analysis_context.json',context)
    write_json(output/'paired_results.json',pairs);write_json(output/'policy_results.json',policies)
    write_json(output/'cost_intervals.json',paired_cost_intervals(pairs))
    write_json(output/'continue_label_comparison.json',{'rows':comparisons,
        'old_labels_changed':False,'new_B2_labels_added_to_risk_model':False})
    if plots:
        from risk_agent.prediction.recovery_bench_plots import make_plots
        make_plots(output,result,pairs,policies,batch)
    publish_manifest(output)
    return {'status':'OFFLINE_B2_ANALYSIS_COMPLETED','paired':pairs,'policy':policies,'numerical_fits':0}


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch',type=Path,required=True)
    parser.add_argument('--oof-directory',type=Path,required=True)
    parser.add_argument('--oof-manifest-sha256',required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--plots',action='store_true')
    args=parser.parse_args();os.umask(0o077)
    result=analyze(root=Path(__file__).resolve().parents[1],batch_path=args.batch,
        oof_directory=args.oof_directory,oof_manifest_sha256=args.oof_manifest_sha256,
        output=args.output,plots=args.plots)
    print(json.dumps({'status':result['status'],'numerical_fits':0,
        'pairs':{a:r['counts'] for a,r in result['paired']['results'].items()}}))
    return 0


if __name__=='__main__':raise SystemExit(main())
