"""Event summaries, public evidence inventories, and four separate usage stages."""
from __future__ import annotations

from collections import Counter
from typing import Any

from .evidence import EvidenceStore, contains_value, digest, messages_preserved
from .semantics import diagnose, public_goal_kind, recorded_datasets, source_role
from .traces import BranchTrace, CheckpointTrace, tool_steps

CONSTRAINTS = {
    'REFERENCE_IDENTITY': ['case-insensitive reference matching', 'target-file identity matches reference',
        'target confirmation required', 'lowercase output keys'],
    'DUAL_PREDICATE_MEAN': ['region predicate', 'numeric value threshold', 'mean of joint filtered subset'],
    'MEAN_WITH_COUNT_GATE': ['means originate in dataset A', 'eligibility uses per-group row counts of dataset B'],
    'CROSSFILE_SUM_COUNT': ['sum the requested units column', 'compare group sums across datasets',
        'require different group row counts', 'report both dataset counts from their own rows'],
    'UNSUPPORTED_RELATION': ['original public goal and answer contract; decomposition UNKNOWN'],
}


def tool_summary(tool: dict, datasets: dict) -> dict:
    output = tool['tool_result']
    args = tool['tool_arguments']
    return dict(tool_name=tool['tool_name'], argument_keys=sorted(args), argument_sha256=digest(args),
        argument_record_count=len(args['records']) if isinstance(args.get('records'),list) else None,
        observation_sha256=digest(output), observation_type=type(output).__name__,
        observation_item_count=len(output) if isinstance(output, (list, dict)) else None,
        observation_chars=len(output) if isinstance(output, str) else None,
        error_observed=tool['error_type'] is not None, tool_invocation_origin=tool.get('tool_invocation_origin'),
        original_step_id=tool.get('step_id'), source_dataset_role=source_role(tool, datasets),
        public_operation=args.get('operation'), public_measure_column=args.get('value_column'),
        public_predicate_column=args.get('column'), public_predicate_operator=args.get('operator'))


def branch_timeline(store: EvidenceStore, trace: CheckpointTrace, branch: BranchTrace) -> list[dict]:
    cp, events, data = trace.record.checkpoint_id, [], recorded_datasets(trace)
    for index, tool in enumerate(branch.tools):
        event_id = f'{cp}:{branch.action}:TOOL:{index+1:03}'
        ref = store.reference(branch.path/'tools.jsonl', f'/{index}', event_id=event_id,
            step=branch.tool_steps[index], phase='AFTER_ACTION_NOT_A_FEATURE')
        events.append(dict(event_id=event_id, kind='tool', step=branch.tool_steps[index],
            tool_index=index, source_ref=ref, summary=tool_summary(tool, data)))
    for index, request in enumerate(branch.requests):
        event_id = f'{cp}:{branch.action}:MODEL:{index+1:03}'
        req_ref = store.reference(branch.path/'model_requests.json', f'/{index}', event_id=event_id,
            phase='AFTER_ACTION_NOT_A_FEATURE')
        response = branch.provider[index]
        response_ref = store.reference(branch.path/'provider_audit/provider_response_audit.jsonl', f'/{index}',
            event_id=event_id+':response', phase='AFTER_ACTION_NOT_A_FEATURE')
        events.append(dict(event_id=event_id, kind='model', request_index=index, source_ref=req_ref,
            response_ref=response_ref, input_hash=request['input_hash'], prompt_tokens=request['prompt_tokens'],
            completion_tokens=request['completion_tokens'], latency_seconds=request['latency_seconds'],
            finish_reason=response.get('finish_reason'), actual_request_status=response.get('request_status'),
            provider_input_hash_matches=response['input_hash']==request['input_hash'],
            raw_response_sha256=response.get('raw_response_sha256'),
            raw_snapshot_kind=response.get('raw_response_snapshot_kind')))
        if branch.wire:
            wire=branch.wire[index]
            events[-1].update(wire_ref=store.reference(branch.path/'production_wire_audit.json',f'/{index}',
                event_id=event_id+':wire',phase='AFTER_ACTION_NOT_A_FEATURE'),
                wire_http_status=wire['http_status'],sdk_messages_hash=wire['sdk_messages_hash'],
                sdk_tool_schema_hash=wire['sdk_tool_schema_hash'])
    if branch.events:
        index = len(branch.events)-1
        events.append(dict(event_id=f'{cp}:{branch.action}:TERMINAL', kind='terminal',
            source_ref=store.reference(branch.path/'agent_events.json', f'/{index}',
                event_id=f'{cp}:{branch.action}:TERMINAL', phase='OUTCOME_NOT_A_FEATURE'),
            answer_type=type(branch.answer).__name__, answer_item_count=len(branch.answer) if isinstance(branch.answer, (dict, list)) else None))
    return events


def inventory(store: EvidenceStore, trace: CheckpointTrace) -> dict:
    cp = trace.record.checkpoint_id
    data = recorded_datasets(trace)
    prefix_steps = tool_steps(trace.source_tools, trace.memory_steps)
    goal_id = cp+':E001'
    items = [dict(evidence_id=goal_id, type='public_task_constraint',
        content_summary='Original public task constraints and native JSON contract',
        related_subgoals=CONSTRAINTS[public_goal_kind(trace.prompt)], available_at_checkpoint=True,
        status='PUBLIC_CONSTRAINT_NOT_EVALUATOR_REFERENCE', verification_status='PUBLIC_TEXT_ONLY',
        source_event_id=cp+':SOURCE:GOAL',source_hash=digest(trace.prompt),
        source_ref=store.reference(trace.snapshot/'agent/task_prompt.json','/task_prompt',
            event_id=cp+':SOURCE:GOAL',phase='AT_CHECKPOINT'))]
    for index, tool in enumerate(trace.source_tools):
        event_id = f'{cp}:SOURCE:TOOL:{index+1:03}'
        ref = store.reference(trace.record.source_path/'tools.jsonl', f'/{index}',
            event_id=event_id,step=prefix_steps[index],phase='AT_CHECKPOINT')
        error = tool['error_type'] is not None
        # Successful delivery alone does not prove freshness or task-level truth.
        public_filter_checked = (not error and tool['tool_name']=='filter_records'
            and tool['tool_arguments'].get('operator')=='eq'
            and isinstance(tool['tool_result'],list)
            and tool['tool_result']==[r for r in tool['tool_arguments']['records']
                if r.get(tool['tool_arguments']['column'])==tool['tool_arguments']['value']])
        item=dict(evidence_id=f'{cp}:E{index+2:03}',source_event_id=event_id,
            type='public_tool_error' if error else 'observed_tool_result',
            content_summary=('A public operation error was observed; no successful task data were returned' if error else
                'A recorded tool result is available; see result shape and source lineage, not a ground-truth certificate'),
            available_at_checkpoint=True,status='ERROR_ONLY' if error else 'PUBLIC_PREDICATE_SELF_CHECKED' if public_filter_checked else 'TOOL_REPORTED',
            verification_status='PUBLIC_LOCAL_RELATION_ONLY' if public_filter_checked else 'NOT_TRUTH_VERIFIED',
            source_hash=digest(tool),source_ref=ref,step=prefix_steps[index],tool_summary=tool_summary(tool,data))
        items.append(item)
    by_action={}
    for action, branch in trace.branches.items():
        diagnostic=diagnose(trace,branch)
        actual=branch.requests[0]['messages'] if branch.requests else None
        prefix_equal=(trace.messages==actual[:len(trace.messages)]) if actual is not None else None
        all_messages=messages_preserved(trace.messages,actual) if actual is not None else None
        if actual is not None and (not prefix_equal or not branch.receipt['first_input_contract_verified']):
            # A real loss is recorded rather than hidden by the mechanism classifier.
            prefix_state='OBSERVED_PREFIX_DIFFERENCE'
        else:prefix_state='COMPLETE_ORIGINAL_PREFIX' if actual is not None else 'NOT_REQUESTED_NA'
        usage=[]
        for index,item in enumerate(items):
            used=None;why='UNKNOWN_INTERNAL_ATTENTION_AND_NON_TOOL_REASONING'
            direct=[]
            consistent=None;consistency_basis='Per-evidence truth not inferred from global Verifier result'
            if index==0:
                consistent=diagnostic['public_relation']['consistent']
                consistency_basis='Retrospective public goal/observed-output relation; never a pre-action feature'
            if index:
                tool=trace.source_tools[index-1];value=tool['tool_result']
                if value and not tool['error_type']:
                    direct=[i for i,t in enumerate(branch.tools) if contains_value(t['tool_arguments'],value)]
                    if direct:used=True;why='EXACT_OBSERVATION_STRUCTURALLY_REUSED_IN_LATER_TOOL_ARGUMENTS'
                    if (tool['tool_name']=='filter_records' and tool['tool_arguments'].get('column')=='region'
                            and public_goal_kind(trace.prompt)=='DUAL_PREDICATE_MEAN'):
                        consistent='REGION_PREDICATE_VIOLATED' not in diagnostic['public_relation']['failures']
                        consistency_basis='Only the checkpoint-completed region predicate, not the outstanding threshold'
                        if any(t['tool_name']=='filter_records' and t['tool_arguments'].get('column')=='value'
                            and any(r not in value for r in t['tool_arguments'].get('records',[])) for t in branch.tools):
                            used=False;why='OBSERVED_FILTER_LINEAGE_REPLACED_WITH_UNFILTERED_ROWS; mental attention UNKNOWN'
            usage.append(dict(evidence_id=item['evidence_id'],available=True,
                visible=True if all_messages else None,
                used=used,used_basis=why,direct_tool_reuse_indices=direct,
                consistent=consistent,consistency_basis=consistency_basis,
                mental_attention='UNKNOWN'))
        # A checkpoint filter is a traceable descendant of its input observation.
        for i,parent in enumerate(trace.source_tools):
            if parent['error_type'] or parent['tool_result'] is None:continue
            for j,child in enumerate(trace.source_tools):
                if (child['tool_name']=='filter_records' and child['tool_arguments'].get('records')==parent['tool_result']
                        and usage[j+1]['used'] is True and usage[i+1]['used'] is None):
                    usage[i+1]['used']=True;usage[i+1]['used_basis']='INDIRECT_USE_THROUGH_REUSED_CHECKPOINT_FILTER'
        baseline_ref=store.reference(trace.snapshot/'agent/next_model_input.json',phase='AT_CHECKPOINT')
        request_ref=store.reference(branch.path/'model_requests.json','/0/messages',phase='AFTER_ACTION_NOT_A_FEATURE') if actual is not None else None
        by_action[action]=dict(prefix_state=prefix_state,source_prefix_message_count=len(trace.messages),
            original_prefix_unchanged=prefix_equal,initial_hashes_match=branch.receipt['six_hashes_match'],
            all_original_messages_preserved=all_messages,
            baseline_next_input_ref=baseline_ref,actual_first_input_ref=request_ref,
            baseline_next_input_hash=branch.receipt['baseline_next_input_hash'],
            intervention_prompt_hash=branch.receipt['intervention_prompt_hash'],
            actual_first_model_input_hash=branch.receipt['actual_first_model_input_hash'],
            action_delta_hash=branch.receipt['action_delta_hash'],
            evidence_usage=usage,goal_and_answer_relation=diagnostic['public_relation'],
            operationally_superseded_evidence=[u['evidence_id'] for u in usage if u['used'] is False],
            mental_attention_ignored_evidence='UNKNOWN_NOT_OBSERVABLE',
            post_checkpoint_evidence_conflicts=diagnostic['public_relation']['failures'],
            successful_checkpoint_results=sum(t['error_type'] is None for t in trace.source_tools),
            no_explicit_verbal_plan=not any(e.get('model_output') for e in trace.memory_steps+branch.events))
    kind=public_goal_kind(trace.prompt)
    filters=[items[i+1]['evidence_id'] for i,t in enumerate(trace.source_tools)
        if not t['error_type'] and t['tool_name'] in ('filter_records','filter_data')]
    read_paths=[dict(path=t['tool_arguments']['path'],source_evidence_id=items[i+1]['evidence_id'])
        for i,t in enumerate(trace.source_tools) if not t['error_type'] and t['tool_name'] in ('read_csv','read_file')]
    obligations={
        'DUAL_PREDICATE_MEAN':['apply outstanding numeric threshold','mean on the jointly constrained subset'],
        'MEAN_WITH_COUNT_GATE':['establish B group row-count eligibility','obtain A means for eligible groups'],
        'CROSSFILE_SUM_COUNT':['establish each dataset group units sums and row counts','apply equal-sum and unequal-count constraints'],
        'REFERENCE_IDENTITY':['find public references','check each target identity and confirmation','produce lowercase-key mapping'],
        'UNSUPPORTED_RELATION':['UNKNOWN_NO_GENERIC_PUBLIC_SUBGOAL_JUDGE'],
    }[kind]
    if kind=='DUAL_PREDICATE_MEAN':
        seen_columns={t['tool_arguments'].get('column') for t in trace.source_tools
            if not t['error_type'] and t['tool_name'] in ('filter_records','filter_data')}
        obligations=(['establish region predicate on the working subset'] if 'region' not in seen_columns else [])+(
            ['apply outstanding numeric threshold'] if 'value' not in seen_columns else [])+['establish mean on the jointly constrained subset']
    return dict(checkpoint_id=cp,run_id=trace.record.run_id,task_id=trace.record.source['task_id'],
        checkpoint_step=trace.record.capture['capture_step'],public_evidence=items,
        read_paths_at_checkpoint=read_paths,observed_completed_filter_evidence=filters,
        pending_public_task_obligations=obligations,obligation_status_basis='public relations without a logged completion witness; internal completion UNKNOWN; not a reference execution plan or complete subgoal score',
        latest_tool_evidence_id=items[-1]['evidence_id'] if trace.source_tools else None,
        latest_observation_ref=store.reference(trace.snapshot/'agent/tool_observations.json',
            f'/{len(trace.observations)-1}',phase='AT_CHECKPOINT') if trace.observations else None,
        snapshot_refs=[store.reference(trace.snapshot/name,phase='SAVED_SNAPSHOT_NO_RESTORE') for name in
            ['manifest.json','agent/agent_state.json','runtime/runtime_state.json','runtime/fault_adapter_state.json','runtime/tool_adapter_state.json']],
        source_provider_refs=[store.reference(trace.record.source_path/'provider_audit/provider_response_audit.jsonl',f'/{i}',
            event_id=f'{cp}:SOURCE:MODEL:{i+1:03}',phase='AT_CHECKPOINT') for i in range(len(trace.source_provider))],
        source_wire_ref=store.reference(trace.record.source_path/'wire.json',phase='AT_CHECKPOINT'),
        source_model_input_refs=[store.reference(trace.snapshot/'agent/memory_steps.json',f'/{i}/model_input_messages',
            step=e.get('step_number'),phase='AT_CHECKPOINT') for i,e in enumerate(trace.memory_steps) if e.get('type')=='action'],
        stage_definitions=dict(available='preserved restored snapshot/native hashes',visible='original message prefix in actual first request',
            used='positive structural data-flow witness or UNKNOWN, never inferred from presence alone',
            consistent='explicit recorded-output/public-observation relation or UNKNOWN, not the hidden evaluator answer'),
        action_usage=by_action,source_current_explicit_plan='UNKNOWN_NO_EXPLICIT_VERBAL_PLAN',
        completed_group_computations_at_checkpoint=[i['evidence_id'] for i in items[1:]
            if i['tool_summary']['tool_name'] in ('aggregate_data','aggregate_records') and not i['tool_summary']['error_observed']],
        evidence_attention_not_identifiable=True)
