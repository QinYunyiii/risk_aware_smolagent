"""Offline aggregation. Source features, outcome labels and diagnostics stay separate."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import mean

from .evidence import EvidenceStore, MissingEvidence, digest, file_hash
from .inventory import branch_timeline, inventory
from .semantics import diagnose, role
from .traces import CheckpointTrace, read_cohort, read_trace, select_controls, public_prefix_features

BASE_COMMIT = 'c796e2982af7e3ca867d9a2b4ee4a1f68c34e684'
STATUSES = ('D10A_COMPLETE_MECHANISM_IDENTIFIED', 'D10A_COMPLETE_PARTIAL_EVIDENCE', 'D10A_BLOCKED_RAW_EVIDENCE_MISSING')
MANUAL_BAD_ID = 'cp_e706751a7a17eca867d9a2b4ee4a1f68c34e684'


def prefix_only(store, record):
    """Do not load any branch input/output for all-cohort pre-action features."""
    snapshot=record.source_path/'checkpoints'/record.checkpoint_id
    return CheckpointTrace(record,snapshot,store.read(snapshot/'agent/task_prompt.json')['task_prompt'],[],[],
        store.read(snapshot/'agent/tool_observations.json'),store.read(record.source_path/'tools.jsonl'),[],{})


def signal_summary(rows: list[dict]) -> dict:
    result={}
    definitions={
        'CONTINUE_RISK':('C_FAILURE','C_SUCCESS'),
        'REPLAN_HARM_GIVEN_C_SUCCESS':('HARM','BOTH_SUCCESS'),
        'RETRY_HARM_GIVEN_C_SUCCESS':('HARM','BOTH_SUCCESS'),
    }
    for target,(positive,negative) in definitions.items():
        groups={}
        for label in (positive,negative):
            selected=[r for r in rows if r['exploratory_targets'][target]==label]
            numeric={}
            for key in ('checkpoint_step','successful_observation_count','observation_chars','remaining_model_requests',
                        'remaining_joint_tokens','remaining_tool_attempts','remaining_agent_steps','tool_repeat_rate'):
                values=[r['X_t'][key] for r in selected if r['X_t'][key] is not None]
                numeric[key]=dict(n=len(values),minimum=min(values) if values else None,
                    maximum=max(values) if values else None,mean=mean(values) if values else None)
            groups[label]=dict(checkpoints=len(selected),template_clusters=len({r['template_id'] for r in selected}),
                domain_counts=dict(Counter(r['domain'] for r in selected)),
                public_error_counts=dict(Counter(str(r['X_t']['last_public_error']) for r in selected)),
                two_file_count_units_goals=sum(r['X_t']['public_goal_requires_count_and_units'] for r in selected),
                numeric=numeric)
        result[target]=dict(groups=groups,predictive_validation=False,threshold_tuning=False,
            definition='action harm compares HARM against BOTH_SUCCESS only within C-success common support' if 'HARM' in target else 'binary C only; Veto excluded',
            limitation='posthoc association; template/domain confounding, tiny positive strata, no holdout validation')
    return result


def build(root: Path, *, matching_plan: dict, locked_selection: list[dict] | None = None) -> dict:
    store=EvidenceStore(root)
    before=store.verify_all()
    cohort=read_cohort(store)
    by_id={r.checkpoint_id:r for r in cohort}
    controls=select_controls(cohort)
    if locked_selection is not None and controls!=locked_selection:
        raise ValueError('Control matching changed after inspecting private behavior')
    harms=[(r,a) for r in cohort for a in ('REPLAN','RETRY') if r.outcome(a)=='HARM']
    harm_cp={r.checkpoint_id for r,a in harms}
    selected=harm_cp|{c['control_checkpoint_id'] for c in controls if c['control_checkpoint_id']}
    traces={};missing={};ledgers={};timelines={};diagnostics={}
    for cp in sorted(selected):
        try:
            trace=read_trace(store,by_id[cp]);traces[cp]=trace
            ledgers[cp]=inventory(store,trace)
            timelines[cp]={a:branch_timeline(store,trace,b) for a,b in trace.branches.items()}
            diagnostics[cp]={a:diagnose(trace,b) for a,b in trace.branches.items()}
        except MissingEvidence as exc:
            missing[cp]=str(exc)
    cases=[]
    for record,action in harms:
        cp=record.checkpoint_id;baseline=record.branches['CONTINUE'];intervention=record.branches[action]
        diagnosis=diagnostics.get(cp,{}).get(action)
        refs=[record.source_result_ref,record.branch_result_refs['CONTINUE'],record.branch_result_refs[action]]
        if diagnosis:
            for branch_action in ('CONTINUE',action):
                usage=ledgers[cp]['action_usage'][branch_action]
                refs += [usage['baseline_next_input_ref'],usage['actual_first_input_ref']]
                refs += [e['source_ref'] for e in timelines[cp][branch_action]]
                refs += [e['response_ref'] for e in timelines[cp][branch_action] if e.get('response_ref')]
                refs += [e['wire_ref'] for e in timelines[cp][branch_action] if e.get('wire_ref')]
            refs += [e['source_ref'] for e in ledgers[cp]['public_evidence']]
        refs=list(dict.fromkeys(r for r in refs if r))
        usage=ledgers.get(cp,{}).get('action_usage',{}).get(action,{})
        native_prefix=usage.get('all_original_messages_preserved')
        superseded=usage.get('operationally_superseded_evidence',[])
        caveat=diagnostics.get(cp,{}).get('CONTINUE',{}).get('labelled_success_with_source_provenance_shortcut',False)
        original_plan=dict(explicit_verbal_plan='UNKNOWN_NO_LOGGED_FREE_TEXT_PLAN',
            checkpoint_observed_prefix=[t['tool_name'] for t in traces[cp].source_tools] if cp in traces else [],
            continue_observed_path=[t['tool_name'] for t in traces[cp].branches['CONTINUE'].tools] if cp in traces else [],
            intervention_observed_path=[t['tool_name'] for t in traces[cp].branches[action].tools] if cp in traces else [],
            removed_subgoals_status='Only observed constraint violations are known; unlogged intended plans remain UNKNOWN',
            changed_constraints=diagnosis['public_relation']['failures'] if diagnosis else [],
            duplicate_operations=diagnosis['duplicate_operations'] if diagnosis else None,
            effective_plan_is_an_observed_tool_path_not_a_verbal_plan=True)
        row=dict(checkpoint_id=cp,run_id=record.run_id,task_id=record.case['task_id'],
            source_execution_commit=record.execution_commit,
            template_id=record.case['template_id'],domain=record.case['domain'],action=action,
            baseline_outcome=baseline['y'],intervention_outcome=intervention['y'],
            recorded_intervention_status=intervention['status'],recorded_failure_category=intervention['failure_category'],
            harm_type=diagnosis['detail'] if diagnosis else 'UNKNOWN_RAW_EVIDENCE_MISSING',
            root_cause=diagnosis['primary'] if diagnosis else 'UNKNOWN',
            root_cause_confidence=diagnosis['confidence'] if diagnosis else 'UNKNOWN',
            root_cause_description=diagnosis['explanation'] if diagnosis else 'Raw evidence is missing; no mechanism inferred from aggregate outcomes.',
            secondary_mechanisms=diagnosis['secondary'] if diagnosis else [],
            secondary_findings=[dict(mechanism=m,confidence='MEDIUM' if m=='PLAN_DRIFT' else 'HIGH',
                scope='observed constraint/data-flow deviation; latent plan UNKNOWN' if m=='PLAN_DRIFT' else
                    'recorded execution property; not sufficient by itself to establish Harm causation',
                support_ref_ids=refs) for m in diagnosis['secondary']] if diagnosis else [],
            evidence_ids=[e['evidence_id'] for e in ledgers.get(cp,{}).get('public_evidence',[])],
            source_event_refs=[store.references[r] for r in refs],
            evidence_dropped=(not native_prefix) if native_prefix is not None else None,
            evidence_ignored=None,operational_filter_lineage_superseded=superseded,
            plan_drift=diagnosis['operational_goal_drift'] if diagnosis else None,
            plan_reset='UNKNOWN_NO_EXPLICIT_PLAN_RESET_WITNESS',
            tool_path_drift=diagnosis['tool_path_changed'] if diagnosis else None,
            argument_drift=diagnosis['argument_path_changed'] if diagnosis else None,
            token_delta=intervention['cost']['joint_tokens']-baseline['cost']['joint_tokens'],
            latency_delta=intervention['recovery_latency_seconds']-baseline['recovery_latency_seconds'],
            cost_delta={k:intervention['cost'][k]-baseline['cost'][k] for k in ('model_requests','joint_tokens','tool_calls','wall_seconds')},
            branch_order=record.case['branch_order'],hashes=record.capture['hashes'],
            input_contract=usage,plan_diff=original_plan,
            baseline_semantic_shortcut_caveat=caveat,
            uncertainty=[diagnosis['cognitive_cause'] if diagnosis else missing.get(cp,'UNKNOWN'),
                'Single outcome per action; no repeated stochastic counterfactuals or EPR trial',
                'Plan drift denotes a public constraint/data-flow deviation, not an observed internal plan change'],
            diagnostic=diagnosis)
        if action=='RETRY' and cp in traces:
            retry=intervention.get('retry') or {}
            controller=[(i,t) for i,t in enumerate(traces[cp].branches[action].tools) if t.get('tool_invocation_origin')=='controller_retry']
            source_last=traces[cp].source_tools[-1]
            row['retry_specific']=dict(original_public_error='HTTP_503' if by_id[cp].public_features['http503_count'] else
                'TIMEOUT' if by_id[cp].public_features['timeout_count'] else 'UNKNOWN',
                same_original_arguments=bool(controller) and controller[0][1]['tool_arguments']==source_last['tool_arguments'],
                original_arguments_hash=retry.get('original_arguments_hash'),retry_arguments_hash=retry.get('retry_arguments_hash'),
                source_call_matches_checkpoint=retry.get('source_call_id') in
                    {call for observation in traces[cp].observations for call in observation.get('call_ids',[])},
                source_call_id_hash=digest(retry.get('source_call_id')),new_attempt_id_hash=digest(retry.get('new_attempt_id')),
                distinct_attempt_identity=retry.get('new_attempt_id')!=retry.get('source_call_id') and bool(retry.get('new_attempt_id')),
                controller_attempts=retry.get('controller_attempts'),retry_tool_success=retry.get('failed') is False,
                agent_recovery_success=intervention['y']==1,final_task_success=intervention['y']==1,
                remaining_steps_before=retry.get('remaining_steps_before'),remaining_steps_after=retry.get('remaining_steps_after'),
                initial_step=intervention['initial_step'],final_step=intervention['final_step'],
                final_model_calls=intervention['final_model_calls'],final_tokens=intervention['final_budget']['tokens_used'],
                final_tool_calls=intervention['final_budget']['tool_calls_used'],
                step_cap=10,request_cap=10,joint_token_cap=50000,tool_cap=12,
                replay_or_nonidempotent_state_effect_supported=False,
                registered_public_context_and_budget_state_change=True,
                context_order_changed_observation={a:[role(t['tool_arguments'].get('path')) for t in traces[cp].branches[a].tools
                    if t['tool_name']=='read_csv'] for a in ('CONTINUE','RETRY')},
                context_order_causes_metric_error='UNKNOWN_SINGLE_ROLLOUT',
                correct_retry_does_not_establish_correct_subsequent_reasoning=True)
        cases.append(row)
    features=[]
    for record in cohort:
        try:
            prefix=prefix_only(store,record);x=public_prefix_features(prefix)
            ref=store.reference(record.source_path/'X_t.json',phase='AT_CHECKPOINT_NOT_LABEL')
            targets=dict(CONTINUE_RISK='C_FAILURE' if record.branches['CONTINUE'].get('y')==0 else
                'C_SUCCESS' if record.branches['CONTINUE'].get('y')==1 else 'EXCLUDED',
                REPLAN_HARM_GIVEN_C_SUCCESS=record.outcome('REPLAN') if record.outcome('REPLAN') in ('HARM','BOTH_SUCCESS') else 'EXCLUDED',
                RETRY_HARM_GIVEN_C_SUCCESS=record.outcome('RETRY') if record.outcome('RETRY') in ('HARM','BOTH_SUCCESS') else 'EXCLUDED')
            features.append(dict(checkpoint_id=record.checkpoint_id,template_id=record.case['template_id'],domain=record.case['domain'],
                X_t=x,source_ref=ref,exploratory_targets=targets,feature_cutoff='checkpoint prefix only',
                hidden_or_future_used=False,unavailable_fields_are_null=True))
        except MissingEvidence:
            continue
    comparisons=[]
    for selected_control in controls:
        cp=selected_control['control_checkpoint_id'];action=selected_control['action']
        comparisons.append(dict(selected_control,
            same_domain=by_id[cp].case['domain']==by_id[selected_control['harm_checkpoint_id']].case['domain'] if cp else None,
            checkpoint_diagnostics=diagnostics.get(cp,{}),
            baseline_and_action_outcomes={a:by_id[cp].branches[a]['y'] for a in ('CONTINUE',action)} if cp else {},
            raw_evidence_present=cp in traces,matching_is_retrospective_not_validation=True))
    gate=STATUSES[2] if harm_cp & missing.keys() else STATUSES[1]
    common=dict(schema_version=1,analysis='P2-D10-A',base_commit=BASE_COMMIT,status=gate,
        research_dataset_eligible=False,cohort_checkpoint_count=len(cohort),
        experiment_operations=dict(SSH=0,authenticated_GET=0,Qwen=0,Source=0,Checkpoint=0,Restore=0,RETRY=0,REPLAN=0,training=0),
        GitHub_fetch_and_push_are_separate_delivery_operations=True,raw_evidence_uploaded=False,
        analysis_source_hashes={p.relative_to(root).as_posix():file_hash(p) for p in sorted((root/'src/risk_agent_d10a').glob('*.py'))+
            [root/'scripts/analyze_p2_d10a_harm.py',root/'scripts/validate_p2_d10a_json.py',root/'schemas/p2_d10a_deliverables_v1.schema.json']})
    matrix=dict(common,document_type='harm_case_matrix',case_count=len(cases),unique_checkpoint_count=len(harm_cp),
        cases=cases,manual_id_correction=dict(provided=MANUAL_BAD_ID,
            corrected=next((r.checkpoint_id for r,a in harms if r.case['task_id']=='d9e_data_crossfile_unit_reconcile_005'),'UNKNOWN'),
            authority='native paired outcomes and raw branch receipts, not hand-typed plan'))
    preservation=dict(common,document_type='evidence_preservation',checkpoints=list(ledgers.values()),
        event_timelines=timelines,reference_catalog=store.references,missing_raw_evidence=missing,
        preaction_features=features,exploratory_signal_summaries=signal_summary(features),
        no_attention_measurement=True,no_global_retention_rate_used=True)
    control_doc=dict(common,document_type='control_comparison',matching_plan=matching_plan,
        selections=comparisons,selection_count=len(controls),
        unique_control_checkpoints=len({s['control_checkpoint_id'] for s in controls if s['control_checkpoint_id']}),
        selected_unique_checkpoints=sorted(selected),deduplication='Controls can be reused across targets; never counted as independent observations',
        same_template_nonharm_for_data_templates='NONE in the recorded two instances; no controls were invented',
        partial_domain_matching_disclosed=True)
    valid=[c for c in cases if c['diagnostic']]
    raw_plan_audit=Counter()
    for cp in harm_cp:
        if cp not in traces:continue
        for branch in traces[cp].branches.values():
            for response in branch.provider:
                raw=response.get('raw_response_snapshot')
                if isinstance(raw,str):
                    try:raw=json.loads(raw)
                    except ValueError:raw={}
                message=(raw.get('choices') or [{}])[0].get('message',{}) if isinstance(raw,dict) else {}
                raw_plan_audit['provider_records_inspected']+=1
                raw_plan_audit['nonempty_content']+=bool(message.get('content'))
                raw_plan_audit['nonempty_reasoning_content']+=bool(message.get('reasoning_content'))
    summary=dict(common,document_type='failure_mechanism_summary',case_count=len(cases),unique_checkpoint_count=len(harm_cp),
        action_counts=dict(Counter(c['action'] for c in cases)),
        REPLAN_template_counts=dict(Counter(c['template_id'] for c in cases if c['action']=='REPLAN')),
        primary_counts=dict(Counter(c['root_cause'] for c in cases)),
        secondary_counts=dict(Counter(m for c in cases for m in c['secondary_mechanisms'])),
        confidence_counts=dict(Counter(c['root_cause_confidence'] for c in cases)),
        observed_evidence_drop_cases=sum(c['evidence_dropped'] is True for c in cases),
        original_prefix_preserved_cases=sum(c['evidence_dropped'] is False for c in cases),
        harm_checkpoints_without_successful_tool_result=sum(not any(t['error_type'] is None for t in traces[cp].source_tools) for cp in harm_cp if cp in traces),
        no_explicit_verbal_plans=all(v['action_usage']['REPLAN']['no_explicit_verbal_plan'] for k,v in ledgers.items() if k in harm_cp),
        provider_raw_plan_field_audit=dict(raw_plan_audit),
        source_provenance_shortcuts=[dict(checkpoint_id=cp,action=a) for cp,ds in diagnostics.items() for a,diag in ds.items() if diag['labelled_success_with_source_provenance_shortcut']],
        causal_scope='Proximal recorded execution errors only; attention/latent plan reset/EPR effect remain UNKNOWN',
        integrity_before=before,integrity_after=store.verify_all(),references_count=len(store.references),
        paired_record_count_not_independent_sample_count=True,features_not_trained=True,
        recommendation='Offline constraint/provenance-aware EPR prototype and fixture ambiguity audit before any new live experiment')
    return dict(matrix=matrix,preservation=preservation,controls=control_doc,summary=summary,store=store,traces=traces)
