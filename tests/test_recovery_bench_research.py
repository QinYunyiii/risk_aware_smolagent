"""Offline cohort reuse, fixed template OOF and observed-only policy evaluation."""
from copy import deepcopy
from pathlib import Path
import json

import pytest

from risk_agent.collection.formal_features import NAMES
from risk_agent.collection.saved_expansion_cases import load_saved_cases
from risk_agent.prediction.recovery_bench_oof import (frozen_template_folds,run_oof,validate_rows,
    classifier,MODELS,evaluate,domain_of)
from risk_agent.intervention.observed_policy_evaluation import paired_analysis,evaluate_policies
from live_gate_helpers import ROOT,no_live_network


def synthetic():
    rows=[]
    for template in range(6):
        for instance in range(2):
            f={name:0 for name in NAMES};f.update(latest_observed_error_type='none',
                step_index=instance+1,tool_call_count=instance+template,recent_model_latency=template+.1)
            rows.append(dict(task_id=f'p2_data_offline_{template}_{instance}',checkpoint_id=f'cp_{template}_{instance}',
                template_id=f'template_{template}',features=f,y_failure=instance,domain='data_analysis'))
    folds={'old_templates':{f'template_{i}':1+i%3 for i in range(6)},'new_templates':{}}
    return rows,folds


def test_saved_cases_reuse_all_original_task_fault_hashes():
    cases=load_saved_cases(ROOT)
    assert len(cases)==48 and len({c.task.template_id for c in cases})==24
    assert {c.worker_id for c in cases}=={'worker-0','worker-1'}
    assert all(c.task.split.value=='train' for c in cases)
    assert sorted(c.fault_case['parameters']['commit_status'] for c in cases
        if c.fault_case['fault_type']=='F6_PARTIAL_FAILURE')==['committed','not_committed','unknown']
    f4=[c for c in cases if c.fault_case['fault_type']=='F4_STALE_OBSERVATION']
    assert len(f4)==1 and f4[0].fault_case['parameters']['stale_result']['version']==0
    assert all(c.fault_case['call_indices']==[1] for c in cases if c.fault_case['fault_type']=='F5_REPEATED_ACTION')


def test_tampered_saved_TaskSpec_is_rejected_without_rendering(monkeypatch):
    original=Path.read_bytes
    def read(path):
        raw=original(path)
        return raw+b' ' if path.name=='task_spec_private.json' else raw
    monkeypatch.setattr(Path,'read_bytes',read)
    with pytest.raises(ValueError,match='evidence changed'):load_saved_cases(ROOT)


def test_template_fold_map_is_fixed_before_labels_and_keeps_old_membership():
    folds=frozen_template_folds(ROOT)
    assert len(folds['old_templates'])==48 and len(folds['new_templates'])==24
    assert not set(folds['old_templates']) & set(folds['new_templates'])
    assert folds['frozen_before_new_labels'] and folds['validation_test_labels_used'] is False
    assert frozen_template_folds(ROOT)==folds


@pytest.mark.parametrize('change',[{'split':'validation'},{'split':'test'},{'y_failure':None},
    {'y_failure':True},{'new_exploratory':True}])
def test_unqualified_rows_cannot_fit_historical_arm(change):
    rows,_=synthetic();rows[0].update(change)
    with pytest.raises(ValueError):validate_rows(rows,exploratory=False)


@pytest.mark.parametrize('name,value',[('hidden_fault','F6'),('future_verifier',1),('step_index',float('nan')),
    ('latest_observed_error_type','secret_commit_status')])
def test_unknown_hidden_future_or_invalid_feature_rejected(name,value):
    rows,_=synthetic();rows[0]['features'][name]=value
    with pytest.raises(ValueError):validate_rows(rows,exploratory=False)


def test_duplicate_checkpoint_not_independent_row():
    rows,_=synthetic();rows.append(rows[0])
    with pytest.raises(ValueError):validate_rows(rows,exploratory=False)


def test_exploratory_training_does_not_upgrade_research_eligibility():
    rows,_=synthetic();rows[0].update(new_exploratory=True,research_dataset_eligible=False)
    result=validate_rows(rows,exploratory=True)
    assert result[0]['research_dataset_eligible'] is False and result[0]['fitting_scope']=='exploratory_train'


def test_four_models_same_group_folds_preprocessing_only_train():
    rows,folds=synthetic();result,final=run_oof(rows,folds,bootstrap_repetitions=10)
    assert set(result['summary']['model_metrics'])==set(MODELS)
    for fold in result['folds']:
        assert not set(fold['fit_templates']) & set(fold['heldout_templates'])
        assert fold['preprocessing']['fit_task_ids']==fold['fit_task_ids']
    assert all(0<=v<=1 for r in result['predictions'] for v in r['p_failure'].values())
    assert all(r['p_success'][m]==1-r['p_failure'][m] for r in result['predictions'] for m in MODELS)
    assert final['evaluation_source']=='separate OOF predictions only'


def test_one_class_folds_stay_undefined_without_redraw_or_fallback():
    rows,folds=synthetic()
    for r in rows:r['y_failure']=0
    result,final=run_oof(rows,folds,bootstrap_repetitions=10)
    assert final is None
    assert all(r['p_failure']['logistic_regression'] is None for r in result['predictions'])
    assert result['summary']['model_metrics']['majority']['auroc'] is None
    assert all(f['status']=='UNDEFINED_ONE_CLASS_TRAINING_FOLD' for f in result['folds'])
    ci=result['summary']['bootstrap']['majority']['models']['majority']['auroc']
    assert ci['undefined_resamples']==10 and ci['valid_resamples']==0


def test_fixed_classifier_parameters():
    assert classifier('logistic_regression').C==.1
    rf=classifier('random_forest');assert (rf.n_estimators,rf.max_depth,rf.min_samples_leaf,rf.class_weight)==(300,4,5,'balanced')
    gb=classifier('gradient_boosting');assert (gb.n_estimators,gb.max_depth,gb.learning_rate)==(100,2,.05)
    with pytest.raises(ValueError):classifier('lightgbm')


@pytest.mark.parametrize('task,domain',[('data_filter_001','data_analysis'),('file_read_001','file_retrieval'),
    ('api_inventory_001','api_workflow'),('logic_calculate_001','calculation_logic'),
    ('p2_data_example_001','data_analysis'),('p2_file_example_001','file_retrieval'),
    ('p2_api_example_001','api_workflow'),('p2_logic_example_001','calculation_logic')])
def test_both_frozen_catalog_generations_have_domain_strata(task,domain):
    assert domain_of({'task_id':task})==domain


def pilot_rows():
    pilot=[];rows=[];oof=[]
    for i in range(3):
        pilot.append(dict(pilot_candidate_id=f'c{i}',checkpoint_id=f'cp{i}',public_error_kind='timeout',
            action_applicability={a:{'status':'APPLICABLE' if a!='RETRY' or i==0 else 'NOT_APPLICABLE'}
                for a in ('CONTINUE','REPLAN','RETRY')}))
        oof.append(dict(checkpoint_id=f'cp{i}',template_id=f't{i}',fold=i+1,
            p_failure={'logistic_regression':.8 if i==0 else .2}))
    for action,y in [('CONTINUE',0),('REPLAN',1),('RETRY',1)]:
        rows.append(dict(candidate_id='c0',checkpoint_id='cp0',action=action,status='VERIFIED',y=y,
            model_requests=2,total_tokens=100,tool_calls=1,wall_latency_seconds=3))
    return rows,pilot,oof,{'old_templates':{f't{i}':i+1 for i in range(3)}}


def test_partial_pairing_never_imputes_unexecuted_or_NA():
    rows,pilot,oof,folds=pilot_rows()
    pairs=paired_analysis(rows,pilot,{r['checkpoint_id']:r['template_id'] for r in oof})
    assert pairs['results']['REPLAN']['counts']['RESCUE']==1
    assert pairs['results']['REPLAN']['paired_checkpoints']==1
    assert pairs['results']['REPLAN']['rescue_rate_given_continue_failure']==1
    assert pairs['results']['REPLAN']['harm_rate_given_continue_success'] is None
    assert pairs['results']['REPLAN']['paired_95_percent_interval'] is None
    assert pairs['results']['RETRY']['excluded_statuses']['NOT_APPLICABLE']==2
    assert pairs['action_metrics']['RETRY']['applicability_rate']==pytest.approx(1/3)
    policies=evaluate_policies(rows,pilot,oof,folds)
    assert policies['common_observed_support']==['c0']
    assert policies['policy_summaries']['RISK_BASED']['observed_support']==1
    assert [r for r in policies['rows'] if r['candidate_id']=='c1' and r['policy']=='RISK_BASED'][0]['y'] is None


@pytest.mark.parametrize('status',['SAFETY_VETO','INFRASTRUCTURE_CENSORING','UNVERIFIABLE','NOT_APPLICABLE'])
def test_veto_censor_and_NA_stay_null_not_failure(status):
    rows,pilot,oof,folds=pilot_rows();rows[2].update(status=status,y=None)
    pairs=paired_analysis(rows,pilot,{r['checkpoint_id']:r['template_id'] for r in oof})
    assert pairs['results']['RETRY']['paired_checkpoints']==0
    policies=evaluate_policies(rows,pilot,oof,folds)
    assert all(r['y'] is None for r in policies['rows'] if r['chosen_action']=='RETRY')


def test_policy_rejects_nonheldout_risk_or_duplicate_outcome():
    rows,pilot,oof,folds=pilot_rows();oof[0]['fold']=2
    with pytest.raises(ValueError):evaluate_policies(rows,pilot,oof,folds)
    with pytest.raises(ValueError):paired_analysis(rows+[rows[0]],pilot,{'cp0':'t0'})


def test_standalone_plots_and_csv_from_observed_records(tmp_path):
    pytest.importorskip('matplotlib')
    from risk_agent.prediction.recovery_bench_plots import make_plots
    rows,folds=synthetic();result,_=run_oof(rows,folds,bootstrap_repetitions=2)
    branches,pilot,oof,policy_folds=pilot_rows()
    pairs=paired_analysis(branches,pilot,{r['checkpoint_id']:r['template_id'] for r in oof})
    policies=evaluate_policies(branches,pilot,oof,policy_folds)
    make_plots(tmp_path,result,pairs,policies,{'branches':branches})
    assert len(list((tmp_path/'figures').glob('*.svg')))==9
    assert len(list((tmp_path/'figures').glob('*.png')))==9
    assert len(list((tmp_path/'figures').glob('*.csv')))==2
    assert '12 observed Train CP' in (tmp_path/'figures/data_distribution.svg').read_text()
    import xml.etree.ElementTree as ET
    for path in (tmp_path/'figures').glob('*.svg'):
        ET.fromstring(path.read_text())
        assert all(line==line.rstrip() for line in path.read_text().splitlines())
    assert all(b'\r' not in p.read_bytes() for p in (tmp_path/'figures').glob('*.csv'))
