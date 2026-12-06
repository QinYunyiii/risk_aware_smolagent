"""Post-collection descriptive counts and outcome-blind intervention proposals."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path

from .formal_contract import write_once_json as write_json


def quality_report(directory: Path, result: dict) -> dict:
    rows = result['tasks']
    cps = [c for r in rows for c in r['checkpoints']]
    candidates = []
    by_template = Counter()
    # Selection reads only capture metadata and local pre-execution safety proof,
    # never y/Verifier or hypothetical rescue. At most one CP per task, two/template.
    for row in rows:
        ordered = sorted(row['checkpoints'],key=lambda c:(not c['public_error'],
            'first_repeat_or_no_progress' not in c['trigger_reasons'],-c['agent_step'],c['checkpoint_id']))
        for cp in ordered:
            if by_template[row['template_id']] >= 2:break
            root = directory/'tasks'/row['task_id']/'checkpoints'/cp['checkpoint_id']
            probe = json.loads((root/'restore_probe.json').read_text())
            if not (probe['next_input_exact'] and all(probe['restore_hashes'].values())):continue
            path = directory/'source/checkpoints'/cp['checkpoint_id']
            manifest = json.loads((path/'manifest.json').read_text())
            b = manifest['runtime_state']['budget_state']
            tokens_used = b['prompt_tokens_used'] + b['completion_tokens_used']
            actions = ['CONTINUE','REPLAN']
            if probe.get('retry_public_applicable') and probe.get('retry_safety_allowed'):actions.append('RETRY')
            n = len(actions)
            candidates.append(dict(task_id=row['task_id'],template_id=row['template_id'],
                worker_id=row['worker_id'],checkpoint_id=cp['checkpoint_id'],actions=actions,
                selection_basis='public_error_then_repetition_then_latest_step',
                reference_suffix_label_used_for_selection=False,
                research_dataset_eligible=False,execution_status='PROPOSED_NOT_APPROVED_NOT_EXECUTABLE',
                per_action_remaining_budget=dict(model_requests=b['max_model_calls']-b['model_calls_used'],
                    joint_tokens=b['max_tokens']-tokens_used,tool_calls=b['max_tool_calls']-b['tool_calls_used'],
                    wall_seconds=b['max_latency_seconds']-b['latency_seconds_used']),
                paired_total_budget=dict(model_requests=n*(b['max_model_calls']-b['model_calls_used']),
                    joint_tokens=n*(b['max_tokens']-tokens_used),
                    tool_calls=n*(b['max_tool_calls']-b['tool_calls_used']),
                    wall_seconds=n*(b['max_latency_seconds']-b['latency_seconds_used'])),
                retry_public_applicable=probe.get('retry_public_applicable',False),
                retry_safety_allowed=probe.get('retry_safety_allowed',False),
                replan_public_context_available=True,replan_rescue_not_observed=True))
            by_template[row['template_id']] += 1
            break
    activated = Counter()
    commit_modes = Counter()
    natural_errors = Counter()
    actual_fault_tasks = set()
    for path in (directory/'internal').glob('*/*.jsonl'):
        if path.name not in ('source.jsonl','reference_continue.jsonl'):continue
        # Actual fault events are internal quality data, never sampling inputs.
        for line in path.read_text().splitlines():
            event = json.loads(line)
            if event.get('triggered'):
                activated[event.get('fault_type','UNKNOWN')] += 1
                actual_fault_tasks.add(event.get('task_id'))
            if event.get('commit_status'):commit_modes[event['commit_status']] += 1
    for path in (directory/'tasks').glob('*/source_tools.jsonl'):
        for line in path.read_text().splitlines():
            event=json.loads(line)
            if event.get('error_type'):natural_errors[event['error_type']] += 1
    continuation = directory/'continue/tool_events.jsonl'
    if continuation.exists():
        for line in continuation.read_text().splitlines():
            event=json.loads(line)
            if event.get('error_type'):natural_errors[event['error_type']] += 1
    probes = [json.loads(p.read_text()) for p in (directory/'tasks').glob('*/checkpoints/*/restore_probe.json')]
    report = dict(status=result['status'],offline_fixture=result['offline_fixture'],
        evidence_role=result['evidence_role'],research_dataset_eligible=False,
        actual_source_attempts=result['source_attempts'],valid_independent_continue_tasks=sum(r['y_continue'] is not None for r in rows),
        independently_restored_continue_failures=sum(r['y_continue'] == 0 for r in rows),
        unique_tasks=len({r['task_id'] for r in rows}),unique_templates=len({r['template_id'] for r in rows}),
        checkpoints=len(cps),shared_suffix_labels=sum(not c['independent_rollout'] for c in cps),
        step_distribution=dict(Counter(str(c['agent_step']) for c in cps)),
        public_error_cp_count=sum(c['public_error'] for c in cps),
        status_counts=dict(Counter(r['status'] for r in rows)),
        domain_counts=dict(Counter(r['domain'] for r in rows)),
        planned_fault_counts=dict(Counter(r['planned_fault_type'] for r in rows)),
        actual_injected_event_counts=dict(activated),internal_commit_evidence_counts=dict(commit_modes),
        tasks_with_activated_fault=len(actual_fault_tasks),observed_tool_error_types=dict(natural_errors),
        retry_public_applicable=sum(p.get('retry_public_applicable',False) for p in probes),
        retry_safe=sum(p.get('retry_safety_allowed',False) for p in probes),
        independent_sample_unit='task, clustered by template; CPs and suffix labels are correlated',
        train95_merged=False,test_used=False,training_started=False,
        future_split='group by template and task; all CP/action branches stay together',
        paired_candidates=candidates,
        resume_conclusion=('Offline saved-case Source/Restore/CONTINUE collection implemented; '
            'no additional real recovery-rate improvement established.' if result['offline_fixture'] else
            f"Collected {len(rows)} exploratory Source attempts and {len(cps)} states; "
            'shared suffix labels do not establish intervention benefit.'))
    write_json(directory/'quality_report.json',report)
    return report
