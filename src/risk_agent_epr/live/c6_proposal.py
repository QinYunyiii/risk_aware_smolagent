"""C6 proposals and immutable C5 provenance; never an execution permission."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import subprocess

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent_epr.integration.c4_replay import historical_tokenizer_identity, verify_inventory, RUN
from risk_agent_epr.integration.identity_observation import OBSERVATION
from .contracts import C6, ORDER, sha, require
from .proposal import manifest_v2, dependencies, private_dependencies

C5_MANIFEST = 'docs/phase2/audits/p2_d10c5_final_20261211_manifest.json'
C5_MANIFEST_SHA = '051c937df0e0b15ed8d3d772461c1032dea2d0c39bedb1e48f76aec771ead570'
RUN_PATTERN = r'p2_d10c6_single_[0-9]{8}T[0-9]{6}Z_[0-9a-f]{8}'


def verify_c5(root: Path) -> dict:
    require(sha(root/C5_MANIFEST) == C5_MANIFEST_SHA, 'C5_manifest_changed')
    manifest = json.loads((root/C5_MANIFEST).read_bytes())
    import hashlib
    for name, spec in manifest['members_excluding_this_manifest'].items():
        blob = subprocess.check_output(['git','show',C6.base+':'+name],cwd=root)
        require(hashlib.sha256(blob).hexdigest() == spec['sha256'], 'C5_git_blob_changed:'+name)
    for name, expected in manifest['protected_baseline_files'].items():
        require(sha(root/name) == expected, 'protected_history_changed:'+name)
    return dict(c5_commit=C6.base,c5_manifest_sha256=C5_MANIFEST_SHA,
                protected_files=len(manifest['protected_baseline_files']),c4_inventory=verify_inventory(root/RUN))


def c6_dependencies(root: Path) -> dict:
    values = dependencies(root)
    for pattern in ('tests/**/*.py','tests/fixtures/**/*','scripts/*.py','schemas/*.json','configs/*'):
        values.update({p.relative_to(root).as_posix():sha(p) for p in root.glob(pattern) if p.is_file()})
    for pattern in ('scripts/*p2_d10c6*.py','tests/test_p2_d10c6*.py','schemas/*p2_d10c6*.json'):
        values.update({p.relative_to(root).as_posix():sha(p) for p in root.glob(pattern)})
    values[C5_MANIFEST] = sha(root/C5_MANIFEST)
    values['docs/phase2/audits/p2_d10c5_worker0_identity_20261211.json'] = sha(
        root/'docs/phase2/audits/p2_d10c5_worker0_identity_20261211.json')
    return dict(sorted(values.items()))


def manifest_c6(root: Path, *, code_freeze_commit: str, run_id: str,
                context_identity: dict | None = None) -> dict:
    require(re.fullmatch(RUN_PATTERN,run_id) is not None, 'C6_run_id')
    require(re.fullmatch(r'[0-9a-f]{40}',code_freeze_commit) is not None,'C6_code_freeze')
    manifest = copy.deepcopy(manifest_v2(root,code_freeze_commit=code_freeze_commit))
    profile = historical_tokenizer_identity(root,identity_observation=root/OBSERVATION)
    manifest.update(schema_version='p2_d10c6_single_task_manifest_v1',stage=C6.stage,
        previous_delivery_head=C6.base,previous_manifest_sha256=C5_MANIFEST_SHA,
        base_c5_commit=C6.base,c5_manifest_sha256=C5_MANIFEST_SHA,
        dependencies=c6_dependencies(root),private_evidence_dependencies=private_dependencies(root),
        run_id=run_id,private_output='runs/phase2_p2_d10c6_prospective/'+run_id+'/',
        grant_schema=C6.grant_schema,execution_order=list(ORDER),context_identity=context_identity,
        renderer_prepared=context_identity is not None,runtime_vllm_version='0.34.0',
        source_eligibility=dict(first_public_boundary_unchanged=True,require_triggered_fault='F2_API_503',
            target_tool='read_csv',call_index=1,visible_error_required='503 Service Unavailable',
            ineligible='NO_ELIGIBLE_CHECKPOINT',resample=False),
        entry=dict(module='risk_agent_epr.live.runner.execute_live',CLI='scripts/run_p2_d10c6_single_task.py',
            CLI_default='plan',actual_TTY_confirmation_required=True,scope_overrides=False),
        trusted_confirmation=dict(mode='USER_CONFIRMED_LOCAL_NOT_INDEPENDENTLY_SIGNED',
            source='actual controlling-terminal event; witness retained in the same process',
            json_or_cli_flag_alone_sufficient=False,real_witness_issued_this_stage=False),
        identity_requirements=dict(worker_id='worker-0',model_id='Qwen/Qwen3-8B',
            time_schema='separated_identity_time_evidence_v2',strict_known_hosts=True,
            strict_TLS_CA_and_hostname=True,weights_hash_required=True,tokenizer_hash_required=True,
            boot_PID_process_start_required=True,new_challenge_nonce=True,
            vllm_UNKNOWN_engineering_only=False,context_profile=profile,tokenizer_class='Qwen2Tokenizer',
            vllm_version='0.34.0',context_window=8192,research_dataset_eligible=False))
    manifest['task']['task_selection'] = 'User-approved repeat of the C4 instance for engineering validation only'
    manifest['preflight'].update(version_UNKNOWN_allowed_only_as_engineering_research_ineligible=False,
                                  tokenizer_read_bytes_maximum=31762144)
    if context_identity is not None:
        from .c6_renderer import scope_files
        manifest['private_evidence_dependencies'].update(scope_files(root,context_identity))
    return manifest


def validate_manifest(root: Path, manifest: dict) -> None:
    expected = manifest_c6(root,code_freeze_commit=manifest['code_freeze_commit'],
                           run_id=manifest['run_id'],context_identity=manifest['context_identity'])
    require(manifest == expected,'C6_manifest_not_exact')


def proposed_preflight() -> dict:
    from .contracts import PREFLIGHT_LIMITS
    return dict(schema='p2_d10c6_preflight_plan_v1',status='PROPOSED_NOT_APPROVED_NOT_EXECUTABLE',
        limits=dict(PREFLIGHT_LIMITS),maximum_wall_seconds=14550,tokenizer_read_bytes_maximum=31762144,
        phases=['prepare','refresh','GET /v1/models'],worker_id='worker-0',automatic_retries=0,
        failover=False,tunnels_created=0,remote_service_or_model_writes=False,
        current_profile_required=True,independent_server_attestation=False)
