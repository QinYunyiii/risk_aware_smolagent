"""Pre-nonce C6 admission checks. None of these checks authorizes network I/O."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_preflight import git_head,require_clean_worktree,tls_metadata
from .contracts import C6,require,sha
from .c6_proposal import verify_c5,validate_manifest


def verify_freeze_blobs(root,manifest):
    freeze = manifest['code_freeze_commit'];head = git_head(root)
    subprocess.run(['git','merge-base','--is-ancestor',C6.base,freeze],cwd=root,check=True,capture_output=True)
    subprocess.run(['git','merge-base','--is-ancestor',freeze,head],cwd=root,check=True,capture_output=True)
    for name,expected in manifest['dependencies'].items():
        raw = subprocess.check_output(['git','show',freeze+':'+name],cwd=root)
        require(hashlib.sha256(raw).hexdigest() == expected,'C6_code_freeze_blob_changed:'+name)


def validate_readiness(root: Path,manifest: dict,acceptance: dict):
    require_clean_worktree(root)
    verify_c5(root)
    validate_manifest(root,manifest)
    require(acceptance.get('schema') == 'p2_d10c6_live_admission_acceptance_v1'
        and acceptance.get('status') == C6.acceptance_status
        and acceptance.get('manifest_sha256') == sha(root/C6.manifest)
        and acceptance.get('dependencies_hash') == canonical_hash(manifest['dependencies'])
        and acceptance.get('code_freeze_commit') == manifest['code_freeze_commit'], 'C6_offline_acceptance_binding')
    require(manifest['renderer_prepared'] is True and manifest['context_identity'] is not None,
            'C6_renderer_not_prepared')
    verify_freeze_blobs(root,manifest)
    from .c6_offline import validate_test_evidence
    evidence = acceptance['offline_evidence']
    from risk_agent_epr.integration.identity_observation import checked_path
    checked = validate_test_evidence(root,checked_path(root,evidence['directory']),checked_path(root,evidence['freeze']))
    require(canonical_hash(checked) == evidence['validation_hash'],'C6_offline_evidence_changed')
    from .c6_renderer import load_local_meter
    meter = load_local_meter(root,manifest['context_identity'])
    # Local CA and key availability only. No socket, GET or model construction.
    settings = RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
    require(bool(settings.resolve_api_key()),'C6_API_key_environment_required')
    tls_metadata(settings)
    require(not (root/manifest['private_output']).exists(),'C6_run_already_exists')
    return dict(status='READY_FOR_ACTUAL_TTY_CONFIRMATION',meter_identity=meter.identity,
                independent_server_attestation=False,research_dataset_eligible=False)
