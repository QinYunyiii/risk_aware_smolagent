"""V2 proposal and code hashes. No user consent, nonce or real Run is produced."""
from pathlib import Path
import copy

from risk_agent_epr.integration.proposal import proposed_manifest
from .contracts import BASE, PARENT_LIMITS, PREFLIGHT_LIMITS, sha, ACTIONS


def dependencies(root: Path) -> dict:
    paths = set()
    for package in ('risk_agent', 'risk_agent_d9', 'risk_agent_d91', 'risk_agent_d93', 'risk_agent_epr'):
        paths.update(p.relative_to(root).as_posix() for p in (root/'src'/package).rglob('*.py'))
    paths.update(p.relative_to(root).as_posix() for p in (root/'tests').glob('test_p2_d10c4*.py'))
    paths.update(p.relative_to(root).as_posix() for p in (root/'scripts').glob('*p2_d10c4*.py'))
    paths.update(p.relative_to(root).as_posix() for p in (root/'schemas').glob('*p2_d10c_live*.json'))
    paths.update(['configs/remote_model_continue_v2_2.yaml', 'configs/answer_contracts_v1.json',
        'configs/formal_intervention_expansion_v1.yaml', 'docs/phase2/formal_intervention_expansion_manifest_v1.json',
        'schemas/p2_d10b_epr_schema_v1.json', 'scripts/collect_worker1_identity.py',
        'docs/phase2/audits/p2_d7_single_positive_manifest.json',
        'tests/test_p2_d93_production.py', 'tests/test_separated_identity.py', 'tests/test_p2_d8_pilot.py'])
    # The reviewed SSH argv and trusted CA/weight baseline remain read-only.
    return {p: sha(root/p) for p in sorted(paths)}


def private_dependencies(root):
    from risk_agent.collection.separated_identity import SSH_SOURCE
    return {SSH_SOURCE:sha(root/SSH_SOURCE)}


def manifest_v2(root: Path, *, code_freeze_commit: str) -> dict:
    m = copy.deepcopy(proposed_manifest(root, frozen_code_commit=code_freeze_commit))
    m.update(schema_version='p2_d10c_single_task_manifest_v2', stage='P2-D10-C4',
        previous_manifest_sha256='220242d0ee52a01133a0e96c70a7b483537a156e56456344ede2f1a3632d5b9d',
        previous_delivery_head=BASE, dependencies=dependencies(root), private_evidence_dependencies=private_dependencies(root),
        run_id='p2_d10c4_prospective_single_20261209_001',
        private_output='runs/phase2_p2_d10c_prospective/p2_d10c4_prospective_single_20261209_001/',
        grant_schema='p2_d10c_single_task_grant_v1',
        identity_requirements=dict(worker_id='worker-0', model_id='Qwen/Qwen3-8B',
            time_schema='separated_identity_time_evidence_v2', strict_known_hosts=True,
            strict_TLS_CA_and_hostname=True, weights_hash_required=True, tokenizer_hash_required=True,
            boot_PID_process_start_required=True, new_challenge_nonce=True,
            vllm_UNKNOWN_engineering_only=True, research_dataset_eligible=False),
        trusted_confirmation=dict(mode='USER_CONFIRMED_LOCAL_NOT_INDEPENDENTLY_SIGNED',
            source='trusted interactive user event witnessed by existing local-account admission module',
            json_or_cli_flag_alone_sufficient=False, signed_or_independent_attestation_claimed=False,
            real_witness_issued_this_stage=False),
        entry=dict(module='risk_agent_epr.live.runner.execute_live',
            CLI='scripts/run_p2_d10c4_single_task.py', CLI_default='plan',
            CLI_live_requires_in_memory_trusted_confirmation_witness=True,
            old_offline_entry_unchanged=True, task_worker_action_budget_overrides=False),
        dynamic_schema_rule=dict(authority='PlanGenerator.bound_schema(actual_public_context)',
            candidate_base_hash=m['candidate_schema_base_hash'], actual_hash=None,
            registration_before_candidate_send=True, fabricated_or_fixture_hash_allowed_for_live=False))
    return m


def preflight_plan() -> dict:
    return dict(schema='p2_d10c_production_preflight_plan_v1',
        status='PROPOSED_NOT_APPROVED_NOT_EXECUTABLE', worker_id='worker-0',
        limits=PREFLIGHT_LIMITS, maximum_wall_seconds=14550, phases=['prepare','refresh','GET /v1/models'],
        time_evidence='separated_identity_time_evidence_v2', TLS_verification=True,
        strict_known_hosts=True, automatic_retries=0, failover=False, tunnels_created=0,
        remote_writes=False, vllm_operations=False, GPU_operations=False,
        owned_windows_proxy_cleanup='only this SSH-created PID AND exact UTC process-start identity',
        required_software_metadata=['service PID and Python environment','vLLM package/version or UNKNOWN',
            'model/weight/tokenizer identity','CUDA/driver/launch metadata or UNKNOWN'],
        research_dataset_eligible=False)
