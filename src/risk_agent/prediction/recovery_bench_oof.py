"""Fixed four-model Train OOF comparison, with template-level isolation.

No threshold/parameter search, Validation/Test access, new features, resampled
fitting or promotion of exploratory data into the historical formal release.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import warnings

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.collection.formal_features import NAMES
from risk_agent.collection.saved_expansion_cases import load_saved_cases, checked
from .formal_logistic import FormalPreprocessor
from .formal_preparation import feature_projection
from .formal_metrics import calibration_bins, cluster_bootstrap, metric_set

FOLD_SOURCE = 'runs/phase2_p2_d4_day4/p2_d4_day4_20261128_1c53d8a7/fold_models.json'
FOLD_SOURCE_SHA = '50f77f15d6b5f924b1cec33a0e4655226dc4e2be7a8c9d6ab9055f2946a3d3b3'
MODELS = ('majority','logistic_regression','random_forest','gradient_boosting')
SEED = 20261128


def frozen_template_folds(root: Path) -> dict:
    """Read previous group memberships, never their coefficients or predictions."""
    source = json.loads(checked(root/FOLD_SOURCE,FOLD_SOURCE_SHA))
    old = {}
    for fold in source['folds']:
        for template in fold['heldout_templates']:
            if template in old: raise ValueError('Template assigned to multiple old folds')
            old[template] = fold['fold']
    ids = sorted(set(old.values()))
    if len(old) != 48 or len(ids) != 3: raise ValueError('Frozen historical fold map changed')
    new = {}
    for case in load_saved_cases(root):
        template = case.task.template_id
        if template in old: raise ValueError('Expansion template collides with old Train')
        new[template] = ids[int(hashlib.sha256(f'p2d6-oof-v1|{SEED}|{template}'.encode()).hexdigest(),16)%3]
    return {'schema_version':1,'group_unit':'template_id','old_fold_source_sha256':FOLD_SOURCE_SHA,
        'old_templates':old,'new_templates':new,
        'new_assignment':'SHA256(p2d6-oof-v1|20261128|template_id) mod 3; sorted old fold IDs',
        'frozen_before_new_labels':True,'validation_test_labels_used':False}


def validate_rows(rows: list[dict], *, exploratory: bool) -> list[dict]:
    prepared = []
    if len({r['checkpoint_id'] for r in rows}) != len(rows) or len({r['task_id'] for r in rows}) != len(rows):
        raise ValueError('Duplicate primary rows or branches treated as samples')
    for row in rows:
        if (row.get('split','train') != 'train' or type(row['y_failure']) is not int
                or row['y_failure'] not in (0,1) or set(row['features']) != set(NAMES)):
            raise ValueError('Train-only binary labels and exact 18-feature schema required')
        if row.get('new_exploratory',False) and not exploratory:
            raise ValueError('Exploratory observations cannot enter historical-only arm')
        # This flag permits fitting within this explicit Train analysis. It does
        # not alter research_dataset_eligible, source releases or any label.
        feature_projection({'feature_names':list(NAMES),'features':row['features'],
            'features_sha256':canonical_hash(row['features'])})
        prepared.append({**row,'split':'train','y_continue':1-row['y_failure'],
            'features_sha256':canonical_hash(row['features']),'allowed_for_weight_fitting':True,
            'fitting_scope':'exploratory_train' if exploratory else 'historical_train'})
    if not prepared: raise ValueError('Empty Train arm')
    return prepared


def classifier(name: str):
    if name == 'logistic_regression':
        return LogisticRegression(C=.1,l1_ratio=0.0,solver='lbfgs',max_iter=2000,
            class_weight=None,random_state=SEED)
    if name == 'random_forest':
        return RandomForestClassifier(n_estimators=300,max_depth=4,min_samples_leaf=5,
            class_weight='balanced',random_state=SEED,n_jobs=1)
    if name == 'gradient_boosting':
        return GradientBoostingClassifier(n_estimators=100,learning_rate=.05,max_depth=2,
            min_samples_leaf=5,random_state=SEED)
    raise ValueError('Unapproved model')


def evaluate(rows: list[dict], probabilities: list[float | None]) -> dict:
    keep = [i for i,p in enumerate(probabilities) if p is not None]
    if not keep: return {'status':'UNDEFINED_NO_ESTIMABLE_FOLDS','evaluated_rows':0,'excluded_rows':len(rows)}
    y = np.array([rows[i]['y_failure'] for i in keep]); p = np.array([probabilities[i] for i in keep])
    pred = p>=.5
    return {**metric_set(y,p),'evaluated_rows':len(keep),'excluded_rows':len(rows)-len(keep),
        'positive_label':'continue_failure','calibration':calibration_bins(y,p),
        'confusion':{'TN':int(((y==0)&~pred).sum()),'FP':int(((y==0)&pred).sum()),
            'FN':int(((y==1)&~pred).sum()),'TP':int(((y==1)&pred).sum())}}


def domain_of(row: dict) -> str:
    if row.get('domain'): return row['domain']
    for prefix,domain in [('p2_data_','data_analysis'),('p2_file_','file_retrieval'),
            ('p2_api_','api_workflow'),('p2_calc_','calculation_logic'),('p2_logic_','calculation_logic'),
            ('data_','data_analysis'),('file_','file_retrieval'),('api_','api_workflow'),('logic_','calculation_logic')]:
        if row['task_id'].startswith(prefix):return domain
    raise ValueError('Unknown historical task domain')


def run_oof(rows: list[dict], fold_manifest: dict, *, exploratory: bool = False,
            bootstrap_repetitions: int = 2000) -> tuple[dict, dict]:
    """A fixed OOF run; caller persists the manifest before invoking this."""
    rows = validate_rows(rows,exploratory=exploratory)
    mapping = {**fold_manifest['old_templates'],**fold_manifest['new_templates']}
    if any(r['template_id'] not in mapping for r in rows): raise ValueError('Unfrozen template')
    predictions = {name:[None]*len(rows) for name in MODELS}
    audits = []
    for fold in sorted(set(mapping.values())):
        held = [i for i,r in enumerate(rows) if mapping[r['template_id']]==fold]
        fit = [r for r in rows if mapping[r['template_id']]!=fold]
        test = [rows[i] for i in held]
        if not held: continue
        audit = {'fold':fold,'fit_task_ids':[r['task_id'] for r in fit],
            'heldout_task_ids':[r['task_id'] for r in test],
            'fit_templates':sorted({r['template_id'] for r in fit}),
            'heldout_templates':sorted({r['template_id'] for r in test}), 'models':{}}
        assert not set(audit['fit_templates']) & set(audit['heldout_templates'])
        if not fit:
            audit['status']='UNDEFINED_NO_TRAINING_ROWS';audits.append(audit);continue
        prior = sum(r['y_failure'] for r in fit)/len(fit)
        for i in held: predictions['majority'][i]=prior
        audit['models']['majority']={'training_failure_prior':prior,'majority_class':int(prior>=.5)}
        if len({r['y_failure'] for r in fit})<2:
            audit['status']='UNDEFINED_ONE_CLASS_TRAINING_FOLD';audits.append(audit);continue
        try:
            preprocessor = FormalPreprocessor().fit(fit)
        except ValueError as exc:
            if str(exc) != 'No estimable nonconstant features': raise
            audit['status']='UNDEFINED_NO_NONCONSTANT_TRAIN_FEATURES';audits.append(audit);continue
        X = preprocessor.transform(fit); xt = preprocessor.transform(test)
        audit['preprocessing']=preprocessor.audit()
        for name in MODELS[1:]:
            model = classifier(name)
            with warnings.catch_warnings():
                warnings.simplefilter('error',ConvergenceWarning)
                model.fit(X,np.array([r['y_failure'] for r in fit]))
            p = model.predict_proba(xt)[:,list(model.classes_).index(1)]
            for i,value in zip(held,p,strict=True): predictions[name][i]=float(value)
            audit['models'][name]={'class':type(model).__name__,'fit_template_count':len(audit['fit_templates']),
                'parameters':model.get_params()}
        audit['status']='COMPLETE';audits.append(audit)
    evaluation = {name:evaluate(rows,p) for name,p in predictions.items()}
    # Undefined folds are retained. Bootstrap uses each model's estimable OOF
    # rows; it never refits or draws replacements for undefined resamples.
    intervals={}
    for name,p in predictions.items():
        indices=[i for i,v in enumerate(p) if v is not None]
        if indices:
            sub=[rows[i] for i in indices]
            intervals[name]=cluster_bootstrap(sub,{name:np.array([p[i] for i in indices])},
                resamples=bootstrap_repetitions,seed=20261129)
    row_predictions=[{'task_id':r['task_id'],'checkpoint_id':r['checkpoint_id'],
        'template_id':r['template_id'],'domain':domain_of(r),'fold':mapping[r['template_id']],
        'y_failure':r['y_failure'],'p_failure':{m:predictions[m][i] for m in MODELS},
        'p_success':{m:(None if predictions[m][i] is None else 1-predictions[m][i]) for m in MODELS},
        'new_exploratory':r.get('new_exploratory',False)} for i,r in enumerate(rows)]
    stratified={}
    for domain in sorted({r['domain'] for r in row_predictions}):
        ix=[i for i,r in enumerate(row_predictions) if r['domain']==domain]
        stratified[domain]={m:evaluate([rows[i] for i in ix],[predictions[m][i] for i in ix]) for m in MODELS}
    summary={'status':'EXPLORATORY_TRAIN_OOF_ONLY','n':len(rows),'failures':sum(r['y_failure'] for r in rows),
        'templates':len({r['template_id'] for r in rows}),'model_metrics':evaluation,
        'domain_metrics':stratified,'bootstrap':intervals,'feature_names':list(NAMES),
        'threshold':.5,'bootstrap_repetitions':bootstrap_repetitions,'bootstrap_seed':20261129,
        'validation_test_used':False,'hyperparameter_or_threshold_search':False,
        'new_features':False,'formal_research_promotion':False,'exploratory_new_data_included':exploratory,
        'fold_manifest_sha256':canonical_hash(fold_manifest)}
    # Full-Train fit is an artifact, never the source of reported OOF performance.
    final = None
    if len({r['y_failure'] for r in rows})==2:
        pre = FormalPreprocessor().fit(rows); model=classifier('logistic_regression')
        model.fit(pre.transform(rows),np.array([r['y_failure'] for r in rows]))
        final={'preprocessor':pre,'classifier':model,'feature_names':NAMES,
            'positive_label':'continue_failure','evaluation_source':'separate OOF predictions only'}
    return {'summary':summary,'predictions':row_predictions,'folds':audits},final
