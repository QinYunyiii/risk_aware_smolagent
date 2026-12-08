"""Read-only parent audit, exact residual cohort and non-increasing budgets."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
from pathlib import Path

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.collection.day5_gate import checkpoint_inventory
from risk_agent.collection.separated_identity_remote import WEIGHT_BYTES
from risk_agent_d9.d9_cases import render_pilot, case_record
from .time_evidence import require

PARENT_RUN = 'p2_d9_expansion48_20261208_001'
PARENT_MANIFEST = 'docs/phase2/audits/p2_d9_task_manifest.json'
PARENT_MANIFEST_SHA = '881abd1484277fa6c1c6493afd8f32382ab3130120cd69dfdbca47faf98ebce1'
PARENT_RAW_MANIFEST_SHA = 'd1eb378926ed7719afff098fc3f3277d2ddc91ad7de0b13453a98987b3f5bc48'
NEXT_RUN = 'p2_d9_continuation28_20261208_001'
NEXT_APPROVAL = 'P2_D9_CONTINUATION28_V1_PENDING_USER_APPROVAL'
PROTOCOL = 'docs/phase2/p2_d9_continuation_time_protocol_v2.md'
AXES = ('model_requests', 'joint_tokens', 'tool_calls', 'wall_seconds')


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path: Path) -> dict:
    return json.loads(path.read_text())


def protected_parent(root: Path) -> tuple[dict, dict, dict]:
    base = root/'runs/phase2_p2_d9_expansion'/PARENT_RUN
    require(sha(root/PARENT_MANIFEST) == PARENT_MANIFEST_SHA, 'PARENT_TASK_MANIFEST_CHANGED')
    require(sha(base/'artifact_manifest.json') == PARENT_RAW_MANIFEST_SHA, 'PARENT_RAW_MANIFEST_CHANGED')
    inventory = read(base/'artifact_manifest.json')
    actual = checkpoint_inventory(base); actual.pop('artifact_manifest.json')
    require(inventory == actual, 'PARENT_ARTIFACT_HASH_OR_MEMBERSHIP_CHANGED')
    raw = read(base/'results.json'); manifest = read(root/PARENT_MANIFEST)
    require(raw['run_id'] == PARENT_RUN and raw['status'] == 'BLOCKED', 'PARENT_STATUS_CHANGED')
    require(len(raw['source_rows']) == 20 and len(raw['branches']) == 60
            and sum(b.get('y') is not None for b in raw['branches']) == 42
            and sum(b['status'] == 'NOT_APPLICABLE' for b in raw['branches']) == 16
            and sum(b['status'] == 'SAFETY_VETO' for b in raw['branches']) == 2, 'PARENT_OBSERVATIONS_CHANGED')
    require([case_record(root, c) for c in render_pilot(root)] == manifest['cases'], 'PARENT_INSTANCE_RECONSTRUCTION_CHANGED')
    for c in manifest['cases']:
        p = base/'collection/private_cases'/c['task_id']
        require(canonical_hash(read(p/'task_spec_private.json')) == c['hashes']['task_spec_hash']
                and canonical_hash(read(p/'fault_private.json')) == c['hashes']['fault_config_hash'],
                'PARENT_TASKSPEC_OR_FAULT_CHANGED')
    return raw, manifest, dict(status='PASS', raw_manifest_sha256=PARENT_RAW_MANIFEST_SHA,
        raw_members=len(inventory), source_rows_sha256=canonical_hash(raw['source_rows']),
        branch_rows_sha256=canonical_hash(raw['branches']), binary_labels_sha256=canonical_hash([
            dict(task=b['task_id'], cp=b['checkpoint_id'], action=b['action'], status=b['status'], y=b.get('y'))
            for b in raw['branches']]), source_artifacts_sha256=canonical_hash({k:v for k,v in inventory.items()
                if k.startswith('collection/source/')}), Source=20, CP=20, restored_action_checks=60,
        binary_labels=42, RETRY_NA=16, Safety_Veto=2, historical_Nonce_store_opened=False,
        authorization_and_nonce_reused=False, original_Run_rewritten=False)


def remaining_cases(manifest: dict, raw: dict) -> list[dict]:
    done = [s['task_id'] for s in raw['source_rows'] if s['source_attempted']]
    require(len(done) == len(set(done)) == 20, 'PARENT_SOURCE_DUPLICATE')
    all_ids = [c['task_id'] for c in manifest['cases']]
    require(len(all_ids) == len(set(all_ids)) == 48 and set(done) <= set(all_ids), 'PARENT_TASK_SET_INVALID')
    rows = [c for c in manifest['cases'] if c['task_id'] not in set(done)]
    require(len(rows) == 28 and set(done).isdisjoint(c['task_id'] for c in rows)
            and set(done) | {c['task_id'] for c in rows} == set(all_ids), 'CONTINUATION_TASK_SET_INVALID')
    require([c['source_order'] for c in rows] == sorted(c['source_order'] for c in rows)
            and all(c['worker_id'] == 'worker-0' for c in rows), 'ORIGINAL_ORDER_OR_WORKER_CHANGED')
    return rows


def budget_from_parent(raw: dict) -> dict:
    quota = raw['cohort_quota']; limits = quota['limits']
    actual = {k: sum(t['cost'][k] for t in raw['budget_ledger']) for k in AXES}
    source = {k: sum(s['cost'][k] for s in raw['source_rows']) for k in AXES}
    branch = {k: actual[k]-source[k] for k in AXES}
    charged = {k: sum(c.get('actual', c['reserved'])[k] for c in quota['claims'].values()) for k in AXES}
    reserved = {k: charged[k]-actual[k] for k in AXES}
    gross = {k: limits[k]-actual[k] for k in AXES}
    available = {k: limits[k]-charged[k] for k in AXES}
    require(all(v >= 0 for d in (reserved,gross,available) for v in d.values()), 'PARENT_BUDGET_INVALID')
    # Do not mutate/release a failed parent's claim. The unused claim remains
    # parked as safety margin; it is never called actual Provider consumption.
    new = {k: math.floor(available[k]) for k in AXES}
    group = dict(model_requests=28, joint_tokens=150000, tool_calls=34, wall_seconds=2700)
    guaranteed = min(new[k]//group[k] for k in AXES)
    pre = raw['preflight_quota']
    pre_used = {k: sum(c.get('actual', c['reserved'])[k] for c in pre['claims'].values()) for k in pre['limits']}
    pre_available = {k: pre['limits'][k]-pre_used[k] for k in pre['limits']}
    max_tasks = max(n for n in range(29) if n+math.ceil(n/6) <= pre_available['ssh']
                    and n <= pre_available['get'] and math.ceil(n/6)*WEIGHT_BYTES <= pre_available['weight_bytes'])
    needed = dict(ssh=28+math.ceil(28/6), get=28, weight_bytes=math.ceil(28/6)*WEIGHT_BYTES)
    return dict(schema_version=1, status='BLOCKED_FULL28_PREFLIGHT_BUDGET',
        original_total=limits, actual_consumed=actual, actual_source=source, actual_branches=branch,
        reserved_in_failed_parent=reserved, available_after_actual=gross, available_unreserved=available,
        new_continuation_limit=new, parent_reservation_policy='RETAINED_NOT_RECLAIMED_NOT_ACTUAL_USAGE',
        safety_margin=reserved, all28_worst_case={k:28*v for k,v in group.items()}, complete_pair_reservation=group,
        guaranteed_complete_task_groups=min(28,guaranteed,max_tasks),
        capacity_is_budget_only_not_execution_guarantee=True,
        guaranteed_groups_by_axis={k:new[k]//group[k] for k in group},
        adaptive_target_tasks=28, all28_pair_completion_guaranteed=False,
        full_pair_reservation_before_any_Source=True, ordinary_failures_do_not_add_attempts=True,
        original_preflight_total=pre['limits'], preflight_actual_consumed=pre_used,
        preflight_available=pre_available, all28_preflight_required=needed,
        preflight_deficit={k:max(0,needed[k]-pre_available[k]) for k in needed},
        preflight_maximum_startable_prefix=max_tasks, original_tasks_per_identity_epoch=6,
        original_maximum_preparations=8, parent_preparations=pre_used['weight_bytes']//WEIGHT_BYTES,
        all28_requires_new_preparations=math.ceil(28/6),
        extra_probe_allowance=0, full_scans_executed_now=0,
        original_whole_wall_seconds=259200, parent_cohort_wall_seconds=raw['cohort_wall_seconds'],
        new_cohort_wall_seconds=math.floor(259200-raw['cohort_wall_seconds']),
        pending_authorization_not_executable=True, reset_any_global_budget=False,
        local_task_limits=dict(model_requests=10,joint_tokens=50000,tool_calls=12,agent_steps=10,wall_seconds=900),
        source_subcap=dict(model_requests=3,joint_tokens=27648,tool_calls=6,agent_steps=3,wall_seconds=180))


def dependency_hashes(root: Path) -> dict[str,str]:
    paths = [*sorted((root/'src/risk_agent_d91').glob('*.py')),
             root/'scripts/prepare_p2_d9_continuation.py', root/PROTOCOL,
             root/'schemas/separated_identity_time_evidence_v2.schema.json']
    return {p.relative_to(root).as_posix():sha(p) for p in paths}


def proposal(root: Path, *, code_commit: str, nonce: str) -> tuple[dict,dict,dict]:
    raw, parent, history = protected_parent(root)
    rows = remaining_cases(parent,raw); budget = budget_from_parent(raw)
    require(not (root/'runs/phase2_p2_d9_continuation'/NEXT_RUN).exists(), 'CONTINUATION_RUN_ALREADY_EXISTS')
    require(len(nonce)==64 and all(c in '0123456789abcdef' for c in nonce), 'NEW_NONCE_REQUIRED')
    scope = dict(schema_version=1, status='PROPOSED_NOT_APPROVED_NOT_EXECUTABLE',
        gate='D9_CLOCK_EVIDENCE_BLOCKED', blocking_reason='FULL28_EXCEEDS_UNCHANGED_PREFLIGHT_BUDGET',
        parent_run_id=PARENT_RUN, parent_manifest_path=PARENT_MANIFEST,
        parent_manifest_sha256=PARENT_MANIFEST_SHA, parent_raw_manifest_sha256=PARENT_RAW_MANIFEST_SHA,
        parent_result_commit='9fe9e8618b194cb70a7b8d4e770691165ff67167',
        parent_execution_commit=raw['execution_commit'], original_protocol_sha256=parent['protocol_sha256'],
        continuation_protocol_path=PROTOCOL, new_protocol_sha256=sha(root/PROTOCOL),
        original_completed_tasks=[s['task_id'] for s in raw['source_rows']],
        remaining_tasks=rows, count=28, original_source_order_preserved=True,
        new_run_id=NEXT_RUN, proposed_authorization_reference=NEXT_APPROVAL,
        proposed_authorization_nonce=nonce, nonce_claimed=False, old_authorization_reusable=False,
        code_freeze_commit=code_commit, execution_HEAD_must_be_explicitly_approved=True,
        dependencies=dependency_hashes(root), parent_dependencies=parent['dependencies'],
        task_union_equals_original_48=True, overlap_with_completed=[], worker_id='worker-0',
        research_dataset_eligible=False, runtime_version='UNKNOWN', actual_network_calls=0,
        executable=False, live_entry_enabled=False, requested_scope=28,
        max_startable_without_preflight_budget_change=budget['preflight_maximum_startable_prefix'],
        guaranteed_worst_case_complete_pairs=budget['guaranteed_complete_task_groups'],
        budget_sha256=canonical_hash(budget), actions='ORIGINAL_CONTINUE_REPLAN_APPLICABLE_SAFE_RETRY',
        forbidden=['rerun_completed20','worker_failover','extra_tasks','budget_increase','reuse_old_nonce',
                   'service_or_GPU_changes','change_original_Verifier_or_TaskSpec','risk_training'])
    return scope,budget,history
