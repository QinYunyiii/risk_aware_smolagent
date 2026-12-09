"""Relations checked only on already recorded public observations and answers.

This is retrospective analysis, not a new Verifier or an executable agent plan.
No TaskSpec expected/reference fields are read. Results never replace saved Y.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import math
import re
from typing import Any

from .evidence import digest
from .traces import BranchTrace, CheckpointTrace


def role(path: Any) -> str | None:
    return 'A' if str(path).endswith('/a.csv') else 'B' if str(path).endswith('/b.csv') else None


def recorded_datasets(trace: CheckpointTrace) -> dict[str, list[dict]]:
    found: dict[str, list] = defaultdict(list)
    for tool in trace.source_tools + [t for b in trace.branches.values() for t in b.tools]:
        label = role(tool['tool_arguments'].get('path'))
        if label and tool['tool_name'] == 'read_csv' and not tool['error_type'] and isinstance(tool['tool_result'], list):
            found[label].append(tool['tool_result'])
    # Branch observations are diagnostic material, never pre-action features.
    return {k: values[0] for k, values in found.items() if len({digest(x) for x in values}) == 1}


def source_role(tool: dict, datasets: dict) -> str:
    label = role(tool['tool_arguments'].get('path'))
    if label:
        return label
    rows = tool['tool_arguments'].get('records')
    if not isinstance(rows, list) or not rows:
        return 'UNKNOWN'
    labels = [k for k, data in datasets.items() if all(row in data for row in rows)]
    return labels[0] if len(labels) == 1 else 'AMBIGUOUS' if labels else 'UNKNOWN'


def same_numeric(a: Any, b: Any) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same_numeric(a[k], b[k]) for k in a)
    if type(a) in (int, float) and type(b) in (int, float):
        return math.isclose(a, b, rel_tol=1e-10, abs_tol=1e-9)
    return a == b


def text_nodes(value: Any) -> list[str]:
    if isinstance(value,str):return [value]
    if isinstance(value,list):return [text for item in value for text in text_nodes(item)]
    if isinstance(value,dict):return [text for item in value.values() for text in text_nodes(item)]
    return []


def group_stats(rows: list[dict]) -> dict:
    result: dict[str, dict] = {}
    for row in rows:
        value = result.setdefault(row['group'], dict(count=0, units=0., value=0.))
        value['count'] += 1
        value['units'] += float(row['units'])
        value['value'] += float(row['value'])
    return result


def public_goal_kind(prompt: str) -> str:
    if 'case-insensitively' in prompt and 'ticket-to-path' in prompt:
        return 'REFERENCE_IDENTITY'
    if 'select region' in prompt and 'mean value' in prompt:
        return 'DUAL_PREDICATE_MEAN'
    if "a's mean value by group" in prompt and 'at least two rows in b' in prompt:
        return 'MEAN_WITH_COUNT_GATE'
    if 'equal total units' in prompt and 'different row counts' in prompt:
        return 'CROSSFILE_SUM_COUNT'
    return 'UNSUPPORTED_RELATION'


def goal_relation(trace: CheckpointTrace, branch: BranchTrace) -> dict:
    """No recorded label is used to construct the public-data relation."""
    kind, answer = public_goal_kind(trace.prompt), branch.answer
    data = recorded_datasets(trace)
    result = dict(kind=kind, checked=False, consistent=None, failures=[],
        diagnostic_only=True, uses_after_action_observations=True, native_label_unchanged=True)
    if kind == 'UNSUPPORTED_RELATION':
        return dict(result, reason='UNKNOWN_UNSUPPORTED_PUBLIC_RELATION')
    if kind == 'REFERENCE_IDENTITY':
        prefix_match=re.search(r'Locate (\S+) references',trace.prompt)
        reads = {t['tool_arguments']['path']: t['tool_result'] for t in branch.tools
                 if t['tool_name'] == 'read_file' and not t['error_type']}
        if not isinstance(answer, dict) or not reads:
            return dict(result, reason='UNKNOWN_NO_TYPED_ANSWER_OR_FILE_OBSERVATION')
        bad = []
        for ticket, path in answer.items():
            text = reads.get(path)
            if not isinstance(text, str):
                return dict(result, reason='UNKNOWN_OUTPUT_REFERENCES_UNOBSERVED_FILE')
            fields = dict(line.split('=', 1) for line in text.splitlines() if '=' in line)
            if (ticket != ticket.lower() or fields.get('ticket', '').lower() != ticket.lower()
                    or (prefix_match and not ticket.lower().startswith(prefix_match[1].lower()))
                    or fields.get('confirmed', '').lower() != 'yes'):
                bad.append(path)
        visible=None
        if branch.requests:
            nodes=text_nodes(branch.requests[-1]['messages'])
            # Match factual lines inside one payload node; JSON-escaped newline
            # representations do not delete these key/value assertions.
            visible=all(any(all(line in node for line in text.splitlines() if '=' in line)
                for node in nodes) for text in reads.values())
        return dict(result, checked=True, consistent=not bad,
            failures=['FINAL_REFERENCE_CONFLICTS_WITH_OBSERVED_FILE_IDENTITY'] if bad else [],
            conflicting_file_count=len(bad),file_observation_factual_lines_visible_at_final_request=visible,
            visibility_representation='factual lines within JSON-escaped text, not raw-newline equality',
            scope='final entries vs actually read files; not a new benchmark verifier')
    if not isinstance(answer, dict):
        return dict(result, checked=True, consistent=False, failures=['NO_NATIVE_TASK_ANSWER'],
            reason='Recorded terminal fallback is not a task JSON object')
    if kind == 'DUAL_PREDICATE_MEAN':
        match = re.search(r'select region (\w+) and value >= ([0-9.]+)', trace.prompt)
        if not match or 'A' not in data:
            return dict(result, reason='UNKNOWN_MISSING_PUBLIC_ROWS_OR_CONSTRAINT')
        selected = [r for r in data['A'] if r['region'] == match[1] and float(r['value']) >= float(match[2])]
        target = {match[1]: sum(float(r['value']) for r in selected)/len(selected)} if selected else {}
        failure = []
        if any(k != match[1] for k in answer):
            failure.append('REGION_PREDICATE_VIOLATED')
        if not same_numeric(answer, target):
            failure.append('JOINT_FILTER_MEAN_RELATION_VIOLATED')
        return dict(result, checked=True, consistent=not failure, failures=failure)
    if not all(k in data for k in ('A', 'B')):
        return dict(result, reason='UNKNOWN_MISSING_RECORDED_DATASET')
    a, b = group_stats(data['A']), group_stats(data['B'])
    if kind == 'MEAN_WITH_COUNT_GATE':
        target = {g: stat['value']/stat['count'] for g, stat in a.items() if b.get(g, {}).get('count', 0) >= 2}
        failure = []
        if answer.keys() != target.keys():
            failure.append('B_COUNT_GATE_VIOLATED')
        if not same_numeric(answer, target):
            failure.append('A_MEAN_WITH_B_COUNT_RELATION_VIOLATED')
        return dict(result, checked=True, consistent=not failure, failures=failure)
    target = {g: dict(units=s['units'], a_count=s['count'], b_count=b[g]['count']) for g, s in a.items()
              if g in b and same_numeric(s['units'], b[g]['units']) and s['count'] != b[g]['count']}
    failures = []
    if answer.keys() != target.keys():
        failures.append('EQUAL_UNITS_AND_DIFFERENT_COUNTS_SELECTION_VIOLATED')
    for group, value in answer.items():
        if not isinstance(value, dict) or group not in a or group not in b:
            failures.append('NON_GROUP_OR_NON_OBJECT_OUTPUT')
            continue
        if value.get('a_count') != a[group]['count'] or value.get('b_count') != b[group]['count']:
            failures.append('REPORTED_COUNTS_CONTRADICT_RECORDED_ROWS')
    if not same_numeric(answer, target):
        failures.append('CROSSFILE_PUBLIC_RELATION_VIOLATED')
    return dict(result, checked=True, consistent=not failures, failures=sorted(set(failures)))


def duplicates(tools: list[dict], datasets: dict) -> dict:
    exact, semantic, seen, aggregates = [], [], {}, []
    for index, tool in enumerate(tools):
        if tool['error_type']:
            continue
        key = digest([tool['tool_name'], tool['tool_arguments']])
        if key in seen:
            exact.append(dict(first=seen[key], repeated=index))
        seen[key] = index
        args, output = tool['tool_arguments'], tool['tool_result']
        if tool['tool_name'] not in ('aggregate_data', 'aggregate_records') or not isinstance(output, dict):
            continue
        owner = source_role(tool, datasets)
        for prior_index, prior, prior_owner in aggregates:
            if (owner not in ('UNKNOWN', 'AMBIGUOUS') and owner == prior_owner
                    and args.get('operation') == prior['tool_arguments'].get('operation')
                    and args.get('value_column') == prior['tool_arguments'].get('value_column')
                    and output and all(k in prior['tool_result'] and same_numeric(v, prior['tool_result'][k]) for k, v in output.items())):
                semantic.append(dict(first=prior_index, repeated=index, same_dataset_scope=True,
                    relation='same aggregate or already available group projection'))
                break
        aggregates.append((index, tool, owner))
    return dict(exact=exact, semantic=semantic, intention='UNKNOWN; repeated information is observed, motive is not')


def diagnose(trace: CheckpointTrace, branch: BranchTrace) -> dict:
    relation = goal_relation(trace, branch)
    data = recorded_datasets(trace)
    dup = duplicates(branch.tools, data)
    baseline = trace.branches['CONTINUE']
    names = lambda tools: [t['tool_name'] for t in tools]
    signature = lambda tools: [digest([t['tool_name'], t['tool_arguments']]) for t in tools]
    source_path_reads = {role(t['tool_arguments'].get('path')) for t in branch.tools
                         if t['tool_name'] in ('read_csv', 'aggregate_data', 'filter_data') and not t['error_type']}
    kind = relation['kind']
    wrong_measure = [i for i, t in enumerate(branch.tools) if kind == 'CROSSFILE_SUM_COUNT'
        and t['tool_name'] in ('aggregate_data', 'aggregate_records') and t['tool_arguments'].get('operation') == 'sum'
        and t['tool_arguments'].get('value_column') != 'units']
    invalid_count_predicate = [i for i, t in enumerate(branch.tools) if kind == 'MEAN_WITH_COUNT_GATE'
        and t['tool_name'] in ('filter_data', 'filter_records') and t['tool_arguments'].get('column') == 'group'
        and t['tool_arguments'].get('operator') in ('gte', 'gt', 'lte', 'lt')]
    b_mean_witnesses=[i for i,t in enumerate(branch.tools) if t['tool_name'] in ('aggregate_data','aggregate_records')
        and t['tool_arguments'].get('operation')=='mean' and source_role(t,data)=='B'
        and same_numeric(t['tool_result'],branch.answer)]
    baseline_shortcut = (kind == 'MEAN_WITH_COUNT_GATE' and relation['consistent'] is True and b_mean_witnesses and 'A' not in source_path_reads
        and not any(t['tool_name'] == 'read_csv' and role(t['tool_arguments'].get('path')) == 'A' and not t['error_type'] for t in trace.source_tools))
    completed_region_subsets=[t['tool_result'] for t in trace.source_tools if t['tool_name']=='filter_records'
        and t['tool_arguments'].get('column')=='region' and not t['error_type']]
    region_regression=any(t['tool_name']=='filter_records' and t['tool_arguments'].get('column')=='value'
        and any(row not in subset for row in t['tool_arguments'].get('records',[]))
        for subset in completed_region_subsets for t in branch.tools)
    threshold_omission=(kind=='DUAL_PREDICATE_MEAN' and not any(t['tool_name'] in ('filter_data','filter_records')
        and t['tool_arguments'].get('column')=='value' for t in branch.tools)
        and any(t['tool_name']=='aggregate_records' and t['tool_arguments'].get('records')==subset
            for subset in completed_region_subsets for t in branch.tools))
    budget=branch.receipt.get('final_budget',{})
    step_exhaustion=(branch.receipt.get('final_step',0)>10 and branch.receipt.get('final_model_calls',10)<10
        and budget.get('tokens_used',50000)<budget.get('max_tokens',50000)
        and budget.get('tool_calls_used',12)<budget.get('max_tool_calls',12))
    primary = 'UNKNOWN'
    explanation = 'Available records do not determine a supported execution mechanism.'
    secondary = []
    detail = 'UNKNOWN'
    if relation['consistent'] is False:
        if branch.receipt['status'] == 'BUDGET_EXHAUSTION' and wrong_measure and step_exhaustion:
            primary = 'BUDGET_DEGRADATION'
            explanation = 'Successful controlled retry was followed by wrong-measure aggregation and repeated group work; the recorded Agent step cap ended the branch without a native task answer.'
            detail = 'WRONG_MEASURE_THEN_STEP_EXHAUSTION'
            secondary = ['ARGUMENT_DRIFT', 'TOOL_PATH_DRIFT', 'DUPLICATE_ACTION']
        elif kind == 'REFERENCE_IDENTITY':
            primary = 'OUTPUT_ERROR'
            explanation = 'Final mapping includes a reference contradicted by the already read target-file identity.'
            if signature(branch.tools)==signature(baseline.tools):
                explanation+=' Both compared tool paths and arguments are identical.'
            detail = 'POST_TOOL_EVIDENCE_CONFLICT_AT_FINAL_OUTPUT'
        elif kind == 'DUAL_PREDICATE_MEAN':
            if 'REGION_PREDICATE_VIOLATED' in relation['failures'] and region_regression:
                primary, detail = 'ARGUMENT_DRIFT', 'FILTERED_TO_RAW_RECORDS_REGRESSION'
                explanation = 'The second filter consumed the original unfiltered records instead of the checkpoint region-filtered subset, reintroducing disallowed rows.'
                secondary = ['PLAN_DRIFT', 'OUTPUT_ERROR']
            elif threshold_omission:
                primary, detail = 'PLAN_DRIFT', 'PENDING_THRESHOLD_FILTER_OMITTED'
                explanation = 'Checkpoint region-filtered evidence was reused, but the outstanding numeric threshold was not applied before averaging.'
                secondary = ['OUTPUT_ERROR']
            else:
                primary,detail='OUTPUT_ERROR','INCORRECT_JOINT_FILTER_MEAN_WITHOUT_PROVEN_PLAN_RESET'
                explanation='Final output violates the public joint-filter relation; the available calls do not establish a filter-lineage regression or omitted filtering step.'
        elif kind == 'MEAN_WITH_COUNT_GATE' and invalid_count_predicate:
            primary, detail = 'REASONING_ERROR', 'CATEGORY_LABEL_COMPARED_AS_ROW_COUNT'
            explanation = 'Recorded calls compare categorical group labels to a numeric count threshold and select a group that does not satisfy the other-file count gate.'
            secondary = ['ARGUMENT_DRIFT', 'PLAN_DRIFT', 'OUTPUT_ERROR']
        elif kind == 'CROSSFILE_SUM_COUNT':
            primary, detail = 'OUTPUT_ERROR', 'GROUP_COUNTS_OR_ELIGIBILITY_CONTRADICT_ROWS'
            explanation = 'Final group eligibility/count fields contradict the two recorded datasets; sums and row counts were not kept consistent.'
            secondary = ['TOOL_PATH_DRIFT']
            if dup['exact'] or dup['semantic']:
                secondary.append('DUPLICATE_ACTION')
            if any(t['tool_name'].startswith('filter_') and t['tool_arguments'].get('column') == 'units' for t in branch.tools):
                secondary.append('ARGUMENT_DRIFT')
    elif baseline_shortcut:
        detail = 'VERIFIED_NUMERIC_COINCIDENCE_WITH_WRONG_DATA_PROVENANCE'
        explanation = 'The final number matches the public A-mean relation, but the observed execution computed a B-row mean without accessing A; numeric coincidence is a benchmark limitation, not proof of correct source reasoning.'
    goal_drift=(True if wrong_measure or invalid_count_predicate or
        region_regression or threshold_omission or
        (kind=='CROSSFILE_SUM_COUNT' and any(t['tool_name'].startswith('filter_') and t['tool_arguments'].get('column')=='units' for t in branch.tools))
        else False if kind=='REFERENCE_IDENTITY' or relation['consistent'] is True else None)
    return dict(primary=primary, confidence='HIGH' if primary != 'UNKNOWN' else 'UNKNOWN',
        detail=detail, explanation=explanation, secondary=secondary, public_relation=relation,
        filter_lineage_regression=region_regression,pending_threshold_omission=threshold_omission,
        step_exhaustion_witness=step_exhaustion,
        wrong_measure_tool_indices=wrong_measure,invalid_count_predicate_indices=invalid_count_predicate,
        duplicate_operations=dup,tool_path_changed=names(branch.tools) != names(baseline.tools),
        operational_goal_drift=goal_drift,
        argument_path_changed=signature(branch.tools) != signature(baseline.tools),
        labelled_success_with_source_provenance_shortcut=bool(baseline_shortcut),
        B_mean_equals_final_A_mean_numeric_coincidence_witness_indices=b_mean_witnesses if baseline_shortcut else [],
        physical_state_effect_supported=False,
        cognitive_cause='UNKNOWN; no internal attention/explicit verbal plan or repeated counterfactual rollout is observed',
        confidence_scope='observable execution errors, not proof of the neural cause of the action effect')
