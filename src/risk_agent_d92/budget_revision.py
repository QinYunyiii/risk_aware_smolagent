"""Minimal proposed preflight increment; no grant or experiment execution."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.collection.separated_identity_remote import WEIGHT_BYTES
from risk_agent_d91.continuation import (PARENT_RUN, PARENT_MANIFEST, PARENT_MANIFEST_SHA,
    PARENT_RAW_MANIFEST_SHA, budget_from_parent, remaining_cases)
from risk_agent_d91.time_evidence import require, SCHEMA

BASE_COMMIT = '747af8bde4e16dc18b4269cc8668f1e298a72c25'
CLOCK_COMMIT = 'c46cf64e37af5e4eb913fb1614f6bafa3337d217'
STATE = 'D9_CONTINUATION_BUDGET_REVISION_READY_FOR_APPROVAL'
BUDGET_PATH = 'configs/p2_d9_continuation_budget_revision_v2.yaml'
MANIFEST_PATH = 'docs/phase2/audits/p2_d9_continuation_manifest_v2.json'
NEW_RUN = 'p2_d9_continuation28_v2_20261208_001'
NEW_APPROVAL = 'P2_D9_CONTINUATION28_V2_PENDING_USER_APPROVAL'
TIME_PROTOCOL = 'docs/phase2/p2_d9_continuation_time_protocol_v2.md'
TIME_SCHEMA = 'schemas/separated_identity_time_evidence_v2.schema.json'
IDENTITY_CHECKS = ['Boot ID','Worker PID','Process Start Time and Ticks','Remote Monotonic',
    'Local Monotonic','UTC Offset Interval','Uncertainty','Challenge Nonce','TLS identity','model weight Hash']


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path: Path) -> dict:
    return json.loads(path.read_text())


def parent_documents(root: Path) -> tuple[dict, dict]:
    """Hash-pinned read-only history. Never opens the operator nonce database."""
    from scripts.export_p2_d9_results import verify_run
    base = root/'runs/phase2_p2_d9_expansion'/PARENT_RUN
    require(sha(root/PARENT_MANIFEST) == PARENT_MANIFEST_SHA, 'PARENT_MANIFEST_CHANGED')
    require(sha(base/'artifact_manifest.json') == PARENT_RAW_MANIFEST_SHA, 'PARENT_RUN_CHANGED')
    verify_run(base)
    raw, parent = read(base/'results.json'), read(root/PARENT_MANIFEST)
    require(raw['source_attempts'] == 20 and raw['effective_checkpoints'] == 20
            and len(raw['branches']) == 60 and raw['status'] == 'BLOCKED', 'PARENT_COUNTS_CHANGED')
    return raw, parent


def revised_budget(raw: dict) -> dict:
    """The execution ceiling is inherited; only deterministic preflight deficits change."""
    old = budget_from_parent(raw)
    original = {**old['original_preflight_total'], 'full_preparations': old['original_maximum_preparations']}
    used = {**old['preflight_actual_consumed'], 'full_preparations': old['parent_preparations']}
    required = {**old['all28_preflight_required'], 'full_preparations': old['all28_requires_new_preparations']}
    increment = {k: max(0, used[k]+required[k]-original[k]) for k in original}
    revised = {k: original[k]+increment[k] for k in original}
    allowance = {k: revised[k]-used[k] for k in original}
    require(increment == dict(ssh=2, get=0, weight_bytes=WEIGHT_BYTES, full_preparations=1),
            'UNEXPECTED_PREFLIGHT_MINIMUM_REQUIRES_NEW_REVIEW')
    require(all(allowance[k] == required[k] for k in original), 'PREFLIGHT_ALLOWANCE_NOT_EXACT_MINIMUM')
    return dict(schema_version=2, status='PROPOSED_NOT_APPROVED_NOT_EXECUTABLE', preparation_gate=STATE,
        budget_revision_approved=False, real_execution_authorized=False,
        original_execution_total=old['original_total'], actual_consumed=old['actual_consumed'],
        actual_source=old['actual_source'], actual_branches=old['actual_branches'],
        reserved_in_failed_parent=old['reserved_in_failed_parent'],
        available_after_actual=old['available_after_actual'], available_unreserved=old['available_unreserved'],
        continuation_limit=old['new_continuation_limit'], original_reservation_released=False,
        original_preflight_total=original, preflight_actual_consumed=used,
        original_preflight_available={k:original[k]-used[k] for k in original},
        proposed_preflight_increment=increment, proposed_revised_preflight_total=revised,
        new_preflight_allowance=allowance, remaining28_preflight_required=required,
        time_evidence_schema=SCHEMA, tasks_per_identity_epoch=6, maximum_source_attempts=28,
        complete_pair_reservation=old['complete_pair_reservation'],
        initial_worst_case_budget_group_capacity=old['guaranteed_complete_task_groups'],
        capacity_is_not_a_task_cap=True, all28_completion_guaranteed=False,
        reservation_policy=dict(reserve_complete_pair_before_each_Source=True,
            settle_actual_after_each_task=True, release_unused_new_task_reservation=True,
            release_historical_parent_reservation=False, stop_before_next_task_if_group_cannot_fit=True,
            no_partial_pair_due_to_cohort_admission=True),
        local_task_limits=old['local_task_limits'], source_subcap=old['source_subcap'],
        original_whole_wall_seconds=old['original_whole_wall_seconds'],
        parent_cohort_wall_seconds=old['parent_cohort_wall_seconds'],
        continuation_cohort_wall_seconds=old['new_cohort_wall_seconds'],
        execution_budget_increment={k:0 for k in old['original_total']},
        automatic_network_retries=0, worker_failover=False, additional_probe_allowance=0,
        minimum_increment_verified=True, old_authorization_reused=False, old_budget_reset=False,
        research_dataset_eligible=False)


def can_reserve_full_pair(receipt: dict, group: dict) -> bool:
    """Read a quota receipt only. The durable production reserve remains authoritative."""
    if receipt.get('stopped') or set(group) != set(receipt['limits']):
        return False
    return all(sum(c.get('actual',c['reserved'])[k] for c in receipt['claims'].values())+group[k] <= limit
               for k,limit in receipt['limits'].items())


def validate_spec(manifest: dict, budget: dict, *, parent: dict, raw: dict) -> None:
    """Fail closed on scope, clock contract, extra allowance or model-budget drift."""
    require(budget == revised_budget(raw), 'REVISION_BUDGET_DRIFT')
    expected = remaining_cases(parent,raw)
    require(manifest['remaining_tasks'] == expected and len(expected) == 28, 'CONTINUATION_TASK_BINDING_DRIFT')
    require(manifest['maximum_source_attempts'] == 28 and not manifest['all28_completion_guaranteed'],
            'SIX_GROUP_CAP_OR_COMPLETION_PROMISE_FORBIDDEN')
    require(manifest['time_evidence']['schema'] == SCHEMA
            and manifest['time_evidence']['allow_V1_upgrade'] is False
            and manifest['time_evidence']['required_identity_checks'] == IDENTITY_CHECKS
            and manifest['time_evidence']['freshness_seconds'] == 600
            and manifest['time_evidence']['lifetime_seconds'] == 3600
            and manifest['time_evidence']['minimum_remaining_seconds'] == 3000
            and manifest['time_evidence']['fail_closed'] is True, 'TIME_V2_CONTRACT_REQUIRED')
    require(manifest['budget_sha256'] == canonical_hash(budget), 'REVISION_BUDGET_HASH_MISMATCH')
    require(manifest['proposed_authorization_reference'] == NEW_APPROVAL
            and manifest['real_execution_authorized'] is False
            and manifest['budget_revision_approved'] is False and manifest['nonce_claimed'] is False,
            'PROPOSAL_MUST_NOT_CLAIM_AUTHORIZATION')
    require(manifest['completed_tasks'] == [s['task_id'] for s in raw['source_rows']]
            and manifest['worker_id']=='worker-0' and manifest['worker_failover'] is False
            and manifest['local_task_limits']==budget['local_task_limits']
            and manifest['source_subcap']==budget['source_subcap']
            and manifest['historical_parent_reservation_retained'] is True
            and manifest['stop_before_task_if_full_group_cannot_be_reserved'] is True
            and manifest['settle_actual_release_unused_new_task_reservation'] is True
            and manifest['research_dataset_eligible'] is False
            and manifest['retry_safety_and_idempotency_unchanged'] is True
            and manifest['scientific_protocol_and_sampling_unchanged'] is True
            and manifest['source_and_branch_remaining_budget_equal'] is True
            and manifest['model_id']==parent['model_id']
            and manifest['model_config_sha256']==parent['dependencies']['configs/remote_model_continue_v2_2.yaml']
            and manifest['automatic_network_retries']==0 and manifest['new_probe_allowance']==0
            and manifest['remote_service_or_GPU_changes'] is False and manifest['risk_training_authorized'] is False,
            'ORIGINAL_SCOPE_BUDGET_SAFETY_OR_QUALIFICATION_CHANGED')
    epochs = manifest['identity_epochs']
    require([t for e in epochs for t in e['task_ids']] == [r['task_id'] for r in expected]
            and [len(e['task_ids']) for e in epochs] == [6,6,6,6,4], 'PREFLIGHT_SCOPE_OR_ORDER_DRIFT')
    for k,limit in budget['original_execution_total'].items():
        require(budget['actual_consumed'][k]+budget['reserved_in_failed_parent'][k]+budget['continuation_limit'][k] <= limit,
                'CROSS_RUN_EXECUTION_BUDGET_EXCEEDED')


def dependencies(root: Path) -> dict[str,str]:
    paths = [*sorted((root/'src/risk_agent_d92').glob('*.py')),
             root/'scripts/prepare_p2_d9_continuation_v2.py']
    # Frozen time implementation is inherited, not regenerated or amended.
    paths += [*sorted((root/'src/risk_agent_d91').glob('*.py')), root/TIME_SCHEMA, root/TIME_PROTOCOL]
    return {p.relative_to(root).as_posix():sha(p) for p in paths}


def proposal(root: Path, *, code_commit: str, nonce: str) -> tuple[dict,dict]:
    raw,parent = parent_documents(root)
    budget = revised_budget(raw)
    rows = remaining_cases(parent,raw)
    prior = read(root/'docs/phase2/audits/p2_d9_continuation_manifest_v1.json')
    require(rows == prior['remaining_tasks'], 'D91_RESIDUAL_TASK_BINDING_CHANGED')
    require(len(nonce)==64 and all(c in '0123456789abcdef' for c in nonce)
            and nonce != prior['proposed_authorization_nonce'], 'FRESH_PROPOSED_NONCE_REQUIRED')
    require(not (root/'runs/phase2_p2_d9_continuation'/NEW_RUN).exists(), 'NEW_RUN_ID_ALREADY_EXISTS')
    epochs = [dict(epoch=i//6+1,task_ids=[r['task_id'] for r in rows[i:i+6]],
                   full_preparations=1,refreshes=len(rows[i:i+6]),authenticated_GETs=len(rows[i:i+6]))
              for i in range(0,28,6)]
    manifest = dict(schema_version=2, status='PROPOSED_NOT_APPROVED_NOT_EXECUTABLE', preparation_gate=STATE,
        execution_spec_validated=True, executable_only_after_explicit_approval=True,
        budget_revision_approved=False, real_execution_authorized=False, nonce_claimed=False,
        base_commit=BASE_COMMIT, clock_code_freeze_commit=CLOCK_COMMIT, revision_code_freeze_commit=code_commit,
        parent_run_id=PARENT_RUN, parent_manifest_path=PARENT_MANIFEST, parent_manifest_sha256=PARENT_MANIFEST_SHA,
        parent_raw_manifest_sha256=PARENT_RAW_MANIFEST_SHA, parent_execution_commit=raw['execution_commit'],
        original_protocol_sha256=parent['protocol_sha256'], inherited_time_protocol_path=TIME_PROTOCOL,
        inherited_time_protocol_sha256=sha(root/TIME_PROTOCOL),
        completed_tasks=[s['task_id'] for s in raw['source_rows']], remaining_tasks=deepcopy(rows),
        task_union_equals_original48=True, overlap_with_completed=[], original_source_order_preserved=True,
        new_run_id=NEW_RUN, output_directory='runs/phase2_p2_d9_continuation/'+NEW_RUN,
        proposed_authorization_reference=NEW_APPROVAL, proposed_authorization_nonce=nonce,
        maximum_source_attempts=28, all28_completion_guaranteed=False, initial_group_capacity_is_not_task_cap=True,
        budget_path=BUDGET_PATH, budget_sha256=canonical_hash(budget),
        identity_epochs=epochs, time_evidence=dict(schema=SCHEMA,schema_path=TIME_SCHEMA,
            schema_sha256=sha(root/TIME_SCHEMA),allow_V1_upgrade=False,
            required_identity_checks=list(IDENTITY_CHECKS),
            freshness_seconds=600,lifetime_seconds=3600,minimum_remaining_seconds=3000,
            unverifiable_order='CLOCK_ORDER_UNVERIFIABLE',fail_closed=True),
        worker_id='worker-0',worker_failover=False,model_id=parent['model_id'],
        model_config_path='configs/remote_model_continue_v2_2.yaml',
        model_config_sha256=sha(root/'configs/remote_model_continue_v2_2.yaml'),
        scientific_protocol_and_sampling_unchanged=True,local_task_limits=budget['local_task_limits'],
        source_subcap=budget['source_subcap'],action_semantics='original CONTINUE / public REPLAN / safe applicable RETRY',
        retry_safety_and_idempotency_unchanged=True,source_and_branch_remaining_budget_equal=True,
        stop_before_task_if_full_group_cannot_be_reserved=True,settle_actual_release_unused_new_task_reservation=True,
        historical_parent_reservation_retained=True,
        fatal_stop_conditions=['identity/time/TLS/weight unverifiable','authorization or nonce failure',
            'budget or Usage integrity failure','Checkpoint/Restore hash or isolation failure',
            'evidence write or resource release failure'],
        normal_task_failures_may_continue=True,unexecuted_and_NA_Veto_censoring_Y=None,
        automatic_network_retries=0,new_probe_allowance=0,remote_service_or_GPU_changes=False,
        runtime_vllm_version='UNKNOWN',research_dataset_eligible=False,risk_training_authorized=False,
        actual_network_operations=0,experiment_Run_created=False,dependencies=dependencies(root),
        parent_dependencies=parent['dependencies'])
    validate_spec(manifest,budget,parent=parent,raw=raw)
    return manifest,budget
