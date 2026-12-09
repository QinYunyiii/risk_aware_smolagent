"""Read public prefixes separately from retrospective outcomes and trace bodies."""
from __future__ import annotations

from dataclasses import dataclass, field
from collections import defaultdict
import json
from pathlib import Path
from typing import Any

from .evidence import EvidenceStore, MissingEvidence, digest, pair_outcome


@dataclass
class CheckpointRecord:
    checkpoint_id: str
    run_id: str
    source: dict
    case: dict
    branches: dict[str, dict]
    source_result_ref: str
    branch_result_refs: dict[str, str]
    capture: dict
    public_features: dict
    source_path: Path
    execution_commit: str | None = None

    def outcome(self, action: str) -> str:
        return pair_outcome(self.branches['CONTINUE'].get('y'), self.branches[action].get('y'))


@dataclass
class BranchTrace:
    action: str
    receipt: dict
    path: Path
    tools: list[dict]
    events: list[dict]
    requests: list[dict]
    provider: list[dict]
    tool_steps: list[int | None]
    refs: dict = field(default_factory=dict)
    wire: list[dict] = field(default_factory=list)

    @property
    def answer(self) -> Any:
        return next((e.get('output') for e in reversed(self.events) if e.get('type') == 'FinalAnswerStep'), None)


@dataclass
class CheckpointTrace:
    record: CheckpointRecord
    snapshot: Path
    prompt: str
    messages: list[dict]
    memory_steps: list[dict]
    observations: list[dict]
    source_tools: list[dict]
    source_provider: list[dict]
    branches: dict[str, BranchTrace]


def read_cohort(store: EvidenceStore) -> list[CheckpointRecord]:
    proposal = json.loads((store.root/'docs/phase2/audits/p2_d9_continuation_manifest_v2.json').read_text())
    manifest = json.loads((store.root/proposal['parent_manifest_path']).read_text())
    by_task = {c['task_id']: c for c in manifest['cases']}
    cohort = []
    for root in store.run_manifests:
        path = store.root/root['path']/'results.json'
        result = store.read(path)
        branches: dict[str, dict] = defaultdict(dict)
        refs: dict[str, dict] = defaultdict(dict)
        for index, row in enumerate(result['branches']):
            cp = row['checkpoint_id']
            if row['action'] in branches[cp]:
                raise ValueError('Duplicate branch in protected results')
            branches[cp][row['action']] = row
            refs[cp][row['action']] = store.reference(path, f'/branches/{index}',
                event_id=cp+':'+row['action']+':outcome', phase='LABEL_ONLY_POSTHOC')
        for index, source in enumerate(result['source_rows']):
            cp = source['checkpoint_id']
            if not cp:
                continue
            directory = Path(source['directory'])
            if not directory.is_absolute():
                directory = store.root/directory
            capture = store.read(directory/'capture.json')
            features = store.read(directory/'X_t.json')
            if features['future_data_used'] or features['hidden_fault_used']:
                raise ValueError('Unqualified public prefix features')
            cohort.append(CheckpointRecord(cp, result['run_id'], source, by_task[source['task_id']],
                branches[cp], store.reference(path, f'/source_rows/{index}', phase='SOURCE_RESULT'),
                refs[cp], capture, features['X_t'], directory,result['execution_commit']))
    if len({r.checkpoint_id for r in cohort}) != len(cohort):
        raise ValueError('Checkpoint repeated across Runs')
    return cohort


def error_signature(record: CheckpointRecord) -> tuple:
    return tuple(key for key in ('timeout_count', 'http503_count', 'invalid_argument_count',
        'visible_no_progress_count') if record.public_features.get(key, 0))


def match_rank(target: CheckpointRecord, control: CheckpointRecord) -> tuple:
    return (target.case['template_id'] != control.case['template_id'],
        target.case['domain'] != control.case['domain'],
        target.case['fault_type'] != control.case['fault_type'],
        target.capture['capture_step'] != control.capture['capture_step'],
        error_signature(target) != error_signature(control),
        abs(target.public_features['business_tool_attempts']-control.public_features['business_tool_attempts']),
        control.case['task_id'], control.checkpoint_id)


def select_controls(cohort: list[CheckpointRecord]) -> list[dict]:
    selections = []
    for target in sorted(cohort, key=lambda r: r.checkpoint_id):
        for action in ('REPLAN', 'RETRY'):
            if target.outcome(action) != 'HARM':
                continue
            for stratum in ('BOTH_SUCCESS', 'BOTH_FAILURE'):
                pool = sorted((r for r in cohort if r.outcome(action) == stratum), key=lambda r: match_rank(target, r))
                control = pool[0] if pool else None
                selections.append(dict(harm_checkpoint_id=target.checkpoint_id, action=action, stratum=stratum,
                    control_checkpoint_id=control.checkpoint_id if control else None,
                    control_task_id=control.case['task_id'] if control else None,
                    control_template_id=control.case['template_id'] if control else None,
                    match_rank=list(match_rank(target, control)) if control else None, candidate_count=len(pool),
                    same_template_control_available=any(r.case['template_id'] == target.case['template_id'] for r in pool)))
    return selections


def tool_steps(tools: list[dict], events: list[dict], *, retry_step: int | None = None) -> list[int | None]:
    available: dict[str, list[int]] = defaultdict(list)
    for event in events:
        for call in event.get('tool_calls') or []:
            available[digest([call['name'], call['arguments']])].append(event['step_number'])
    result = []
    for tool in tools:
        if tool.get('tool_invocation_origin') == 'controller_retry':
            result.append(retry_step)
        else:
            key = digest([tool['tool_name'], tool['tool_arguments']])
            result.append(available[key].pop(0) if available[key] else None)
    return result


def read_trace(store: EvidenceStore, record: CheckpointRecord) -> CheckpointTrace:
    path = record.source_path
    snapshot = path/'checkpoints'/record.checkpoint_id
    snapshot_manifest=store.read(snapshot/'manifest.json')
    snapshot_runtime=store.read(snapshot/'runtime/runtime_state.json')
    snapshot_agent=store.read(snapshot/'agent/agent_state.json')
    if (snapshot_manifest['hashes']!=record.capture['hashes']
            or snapshot_agent['agent_state_hash']!=record.capture['hashes']['agent_state_hash']):
        raise ValueError('Saved snapshot differs from capture receipt')
    prompt = store.read(snapshot/'agent/task_prompt.json')['task_prompt']
    messages = store.read(snapshot/'agent/next_model_input.json')
    memory = store.read(snapshot/'agent/memory_steps.json')
    observations = store.read(snapshot/'agent/tool_observations.json')
    source_tools = store.read(path/'tools.jsonl')
    source_provider = store.read(path/'provider_audit/provider_response_audit.jsonl')
    if len(source_tools) != record.capture['feature_cutoff_tool_attempts']:
        raise ValueError('Source log differs from checkpoint cutoff')
    branches = {}
    for action, receipt in record.branches.items():
        directory = Path(receipt['directory'])
        if not directory.is_absolute():
            directory = store.root/directory
        if receipt['six_hashes_match'] is not True or receipt['initial_hashes'] != record.capture['hashes']:
            raise ValueError('Restore six-hash contract mismatch')
        budget=receipt['initial_budget']
        if (any(budget[k]!=v for k,v in snapshot_runtime['budget'].items())
                or receipt['initial_model_calls']!=len(source_provider)
                or receipt['initial_tool_history_length']!=len(source_tools)):
            raise ValueError('Branch did not inherit the Source prefix budget/history')
        if not receipt['client_closed'] or not receipt['source_unchanged']:
            raise ValueError('Source or resource contract failed')
        if receipt['cost']['model_requests']:
            requests = store.read(directory/'model_requests.json')
            events = store.read(directory/'agent_events.json')
            provider = store.read(directory/'provider_audit/provider_response_audit.jsonl')
            if len(requests) != receipt['cost']['model_requests'] or len(provider) != len(requests):
                raise ValueError('Model/Provider cost count mismatch')
        else:
            requests, events, provider = [], [], []
        tools = store.read(directory/'tools.jsonl') if receipt['cost']['tool_calls'] else []
        if len(tools) != receipt['cost']['tool_calls']:
            raise ValueError('Tool count mismatch')
        branches[action] = BranchTrace(action, receipt, directory, tools, events, requests, provider,
            tool_steps(tools, events, retry_step=receipt['initial_step']+1))
        if requests:
            branches[action].wire=store.read(directory/'production_wire_audit.json')
            if len(branches[action].wire)!=len(requests):
                raise ValueError('Wire request count differs from saved model requests')
    if (len({b.receipt['workspace'] for b in branches.values()})!=len(branches)
            or len({str(b.receipt['sqlite_inode']) for b in branches.values()})!=len(branches)):
        raise ValueError('Saved branches share workspace or SQLite identity')
    return CheckpointTrace(record, snapshot, prompt, messages, memory, observations, source_tools, source_provider, branches)


def public_prefix_features(trace: CheckpointTrace) -> dict:
    """Accept no outcome, future event or fault metadata as feature sources."""
    prefix = trace.source_tools
    x = trace.record.public_features
    signatures = [digest([t['tool_name'], t['tool_arguments']]) for t in prefix]
    last = prefix[-1] if prefix else None
    public_errors = [o['error'].get('message', '') for o in trace.observations if o.get('error')]
    message = public_errors[-1] if public_errors else ''
    public_error = ('HTTP_503' if '503 Service Unavailable' in message else 'TIMEOUT' if 'Timeout:' in message
        else 'NO_PROGRESS' if 'No progress:' in message else 'INVALID_ARGUMENT' if 'Invalid argument:' in message
        else 'TOOL_ERROR' if message else None)
    # These counts are intentionally not inferred from final task correctness.
    return dict(checkpoint_step=trace.record.capture['capture_step'],
        business_tool_attempts=len(prefix),tool_repeat_rate=(len(signatures)-len(set(signatures)))/len(signatures) if signatures else 0,
        successful_observation_count=sum(t['error_type'] is None for t in prefix),
        last_tool=last['tool_name'] if last else None,last_public_error=public_error,
        last_result_status='ERROR' if last and last['error_type'] else 'TOOL_REPORTED_NOT_TRUTH_VERIFIED' if last else 'UNKNOWN',
        observation_chars=sum(len(o.get('observation') or '')+len((o.get('error') or {}).get('message', '')) for o in trace.observations),
        remaining_model_requests=x['requests_remaining'],remaining_joint_tokens=x['joint_tokens_remaining'],
        remaining_tool_attempts=x['tool_attempts_remaining'],remaining_agent_steps=10-trace.record.capture['capture_step'],
        public_goal_mentions_two_files=('data/a.csv' in trace.prompt and 'data/b.csv' in trace.prompt),
        public_goal_requires_count_and_units=('row count' in trace.prompt and 'units' in trace.prompt),
        plan_change_count=None,completed_subgoal_fraction=None,verified_evidence_count=None,
        unresolved_subgoal_count=None,argument_correction_count=None,
        unknown_reason='No logged explicit plans or independent public subgoal/truth validator; successful tool output is not truth certification')
