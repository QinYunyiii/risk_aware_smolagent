"""Train-only task-definition view for the bounded novelty review.

Read the actual public Source goals from hash-bound Train checkpoints rather than
loading the mixed v1/v2 YAML catalogs. No risk/outcome/release labels are opened.
The global registry is identity/split metadata only. Code-family comparisons are
documented review evidence, not an automatic proof of semantic novelty.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from risk_agent.agent.agent_state_adapter import canonical_hash

PROOF='runs/phase2_validation_stage_a/validation_stage_a_20261128_32d73e67/train_proof.json'
PROOF_SHA='04c30487e661cd378c3375efd995ae71a6f6a9dc14f287944b1097eb0a350472'


def train_goal_contracts(root: Path) -> tuple[dict,dict]:
    reads={}
    def read(path,want):
        if path.is_symlink() or '..' in path.parts:raise ValueError('Unsafe definition path')
        raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=want:raise ValueError('Train definition hash mismatch')
        reads[str(path.relative_to(root))]=want
        return json.loads(raw)
    proof=read(root/PROOF,PROOF_SHA);result={}
    for spec in proof['runs']:
        base=Path(spec['directory'])
        if not base.is_relative_to(root/'runs') or 'formal_train' not in base.name:raise ValueError('Not a Train source')
        m=read(base/spec['artifact_manifest'],spec['artifact_manifest_sha256']);index={r['path']:r for r in m['files']}
        identity=read(base/'run_manifest.json',index['run_manifest.json']['sha256'])
        if identity['authorized_split']!='train' or not identity['formal_experiment'] or identity['offline_fixture']:raise ValueError('Not real Train definitions')
        name='records/checkpoints.jsonl';raw=(base/name).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=index[name]['sha256']:raise ValueError('CP index hash mismatch')
        reads[str((base/name).relative_to(root))]=index[name]['sha256'];previous=None
        for line in raw.splitlines():
            cp=json.loads(line)
            if cp['split']!='train' or cp['previous_record_sha256']!=previous or canonical_hash({k:v for k,v in cp.items() if k!='record_sha256'})!=cp['record_sha256']:raise ValueError('CP chain mismatch')
            previous=cp['record_sha256'];ref=cp['checkpoint_ref']+'/agent/agent_state.json'
            snap=read(base/ref,index[ref]['sha256']);payload=snap['payload']
            if canonical_hash(payload)!=snap['agent_state_hash']:raise ValueError('Goal container integrity')
            goal=payload['agent']['task'];names={t['name'] for t in payload['tool_registry']}
            domain='data_analysis' if 'read_csv' in names else 'file_retrieval' if 'read_file' in names else 'api_workflow' if 'get_order' in names else 'calculation_logic'
            row=result.setdefault(cp['template_id'],{'domain':domain,'public_goals':[],'goal_hashes':[]})
            row['public_goals'].append(goal);row['goal_hashes'].append(canonical_hash(goal))
    registry=json.loads((root/'docs/phase2/task_split_manifest_v2_1.json').read_text())
    train={r['template_id'] for r in registry['tasks'] if r['split']=='train'}
    if set(result)!=train or len(result)!=48:raise ValueError('Incomplete old Train definition coverage')
    return result,{'source':'actual Train Source task-goal definitions plus unchanged generator families',
                   'old_template_count':48,'source_files_sha256':reads,
                   'registry_sha256':hashlib.sha256((root/'docs/phase2/task_split_manifest_v2_1.json').read_bytes()).hexdigest(),
                   'outcome_or_risk_label_files_opened':0,'validation_test_definitions_or_results_loaded_by_this_view':False}


NOVEL_REQUIREMENTS={
 'data_crossledger_balance':('cross_source_reconciliation','Two ledgers must be aligned by group before subtraction; old Train data goals operate on one CSV.'),
 'data_groupmean_count_gate':('cross_source_conditional_join','Counts from b gate means from a; a single-source filter/aggregate cannot satisfy the contract.'),
 'data_twostage_threshold_total':('conjunction_and_joint_statistics','Two nonredundant predicates and paired count/sum output, versus the old single-predicate/single-statistic result.'),
 'data_crossfile_unit_reconcile':('cross_source_equality_and_inequality','Equal unit totals and unequal counts across sources jointly determine inclusion, not an extra unary filter.'),
 'data_dualpredicate_groupmean':('two_nonredundant_predicates','Region equality and numeric threshold affect different fixture rows; both are necessary before the mean.'),
 'data_groupcount_mean_consistency':('cross_source_multi_metric_join','Count from one source and mean from another must be joined; changing a single aggregate operation is insufficient.'),
 'file_manifest_report_crosscheck':('cross_document_consistency','Index-to-report identity and approval must agree; matching a search line alone admits the decoy.'),
 'file_version_conflict_evidence':('conditional_version_selection','Highest version is not always eligible; approval and exact supporting lines jointly choose the version.'),
 'file_owner_scope_reconcile':('cross_record_corroboration','Owner and scope require two corroborating records, with an unrelated-owner decoy.'),
 'file_reference_chain_endpoints':('transitive_reference_with_origin','Reference traversal must retain the origin and obtain a terminal value; a single retrieved document is insufficient.'),
 'file_twoquery_evidence_intersection':('set_intersection_and_evidence','Two public queries must intersect by path, preserving both evidence lines, rather than returning one search hit.'),
 'file_casefold_reference_verify':('cross_reference_identity_validation','Casefold search discovers references, but each target identity/confirmation must independently match; not just more casefold hits.'),
 'logic_two_conversion_reconcile':('two_source_unit_fork_join','Independent unit conversions feed a sum and a joint typed output, beyond one conversion or a unary arithmetic chain.'),
 'logic_piecewise_unit_budget':('unit_aware_feasibility','Converted quantities determine a boolean feasibility decision and signed residual; both feasible and infeasible fixtures exist.'),
 'logic_scaled_piecewise_chain':('conditional_arithmetic_dependency','An intermediate value chooses different subsequent arithmetic branches across the two instances.'),
 'logic_dimensioned_total_chain':('unit_sum_and_difference_joint_contract','Two converted observations feed both a sum and difference; checking one terminal scalar does not suffice.'),
 'logic_equivalent_expression_reconcile':('independent_algebraic_consistency','Two different decompositions and a typed equality result are required, not a known expected value passed into validate_result.'),
 'logic_conservation_split_chain':('allocation_and_conservation','A floor allocation and complementary residual must recombine to the original total, not simply a longer multiplication chain.'),
 'api_inventory_order_route':('cross_entity_conditional_routing','Order eligibility can override the higher-stock SKU; two inventories and two order states are necessary.'),
 'api_order_dependency_readback':('multi_entity_prerequisite','Readiness is a conjunction of two statuses and stock, with separate evidence fields; no mutation or single-record lookup substitutes.'),
 'api_dispatch_ack_readback':('target_transition_and_noninterference','Both updated target and untouched control must be read back; verifier rejects changes to other orders/inventory.'),
 'api_cancel_conflict_readback':('fresh_state_conflict_and_control','A stale predecessor can conflict with the current legal cancellation transition, while the control record must remain unchanged.'),
 'api_unacknowledged_transition_audit':('uncertain_ack_and_multi_entity_audit','Unacknowledged write requires final target/control/stock evidence and exact noninterference; acknowledgment is not completion.'),
 'api_no_progress_state_compare':('state_relation_and_stock_condition','Two order states and independent stock evidence determine relational booleans; no-progress is not itself an outcome.'),
}


def review_novelty(cases,old_contracts: dict) -> dict:
    rows=[];seen=set()
    for case in cases:
        if case.kind in seen:continue
        seen.add(case.kind);nearest={k:v for k,v in old_contracts.items() if v['domain']==case.task.domain.value}
        requirement=NOVEL_REQUIREMENTS.get(case.kind)
        status='PASS' if requirement and len(nearest)==12 else 'REVIEW_REQUIRED'
        rows.append({'template_id':case.task.template_id,'domain':case.task.domain.value,'novelty_status':status,
            'not_only_id_or_number_replacement':bool(requirement),'new_goal_dependency_or_decision':requirement[0] if requirement else None,
            'bounded_review_rationale':requirement[1] if requirement else 'No defensible difference identified',
            'compared_old_train_template_ids':sorted(nearest),
            'old_goal_hashes':{k:v['goal_hashes'] for k,v in nearest.items()},
            'basis':'human-readable bounded contract/code review plus executed positive and counterexample fixtures; not a theorem about all semantic equivalences'})
    if len(rows)!=24:raise ValueError('Incomplete novelty review')
    return {'gate':'PASS' if all(r['novelty_status']=='PASS' for r in rows) else 'BLOCKED',
            'scope':'relative to the 48 old Train goal contracts and code families; does not claim mutual statistical independence of new templates',
            'templates':rows,'template_count':len(rows),'review_required':sum(r['novelty_status']=='REVIEW_REQUIRED' for r in rows),
            'formal_experiment':False,'evidence_role':'offline_fixture_not_formal'}
