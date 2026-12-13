"""Remote R1 proposals, CPU evidence and pre-nonce admission. No network on import."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.live_preflight import require_clean_worktree,git_head,tls_metadata
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent_epr.integration.identity_observation import checked_path,checked_json
from risk_agent_epr.integration.cpu_calibration import MEASUREMENT,MEASUREMENT_SHA256
from .contracts import C6_REMOTE,require,sha
from .c6_proposal import manifest_c6,c6_dependencies,verify_c5
from .c6_offline import read
from .c6_remote_spec import remote_spec,calibration_jobs
from .c6_remote_protocol import digest,PROTOCOL,STARTUP_SECONDS,RPC_SECONDS,REQUEST_BYTES,RESPONSE_BYTES

C6_DELIVERY = 'docs/phase2/audits/p2_d10c6_offline_delivery_manifest.json'
C6_DELIVERY_SHA = '02ed6fe000b2c8901b5a332c52e1865c5210e15bd184b2be69e60086fbdba2e6'


def verify_c6_history(root):
    require(sha(root/C6_DELIVERY) == C6_DELIVERY_SHA,'remote_C6_delivery_history_changed')
    doc = read(root/C6_DELIVERY)
    for name,spec in {**doc['members_excluding_this_manifest'],**doc['source_changes']}.items():
        raw = subprocess.check_output(['git','show',C6_REMOTE.base+':'+name],cwd=root)
        require(hashlib.sha256(raw).hexdigest() == spec['sha256'],'remote_C6_historical_blob_changed:'+name)
        if name in doc['members_excluding_this_manifest']:
            require(sha(root/name) == spec['sha256'],'remote_C6_historical_artifact_changed:'+name)
    return dict(c5=verify_c5(root),c6_commit=C6_REMOTE.base,c6_manifest_sha256=C6_DELIVERY_SHA)


def remote_dependencies(root):
    return dict(sorted({**c6_dependencies(root),MEASUREMENT:MEASUREMENT_SHA256,C6_DELIVERY:C6_DELIVERY_SHA}.items()))


def manifest_remote(root,*,code_freeze_commit,run_id,renderer_audit=None):
    from .c6_remote_meter import program_sha
    require(re.fullmatch(r'p2_d10c6_remote_r1_[0-9]{8}T[0-9]{6}Z_[0-9a-f]{8}',run_id) is not None,'remote_run_id')
    # Build the exact unchanged task/budget definition through the C6 factory.
    value = manifest_c6(root,code_freeze_commit=code_freeze_commit,
                        run_id=run_id.replace('p2_d10c6_remote_r1_','p2_d10c6_single_'))
    spec = remote_spec(root)
    value.update(schema_version='p2_d10c6_remote_r1_manifest_v1',stage=C6_REMOTE.stage,
        previous_delivery_head=C6_REMOTE.base,previous_manifest_sha256=C6_DELIVERY_SHA,
        dependencies=remote_dependencies(root),run_id=run_id,
        private_output='runs/phase2_p2_d10c6_remote_r1/'+run_id+'/',grant_schema=C6_REMOTE.grant_schema,
        renderer_spec=spec,renderer_program_sha256=program_sha(),renderer_audit=renderer_audit,renderer_prepared=renderer_audit is not None,
        context_identity=dict(schema='p2_d10c6_remote_renderer_binding_v1',spec_sha256=digest(spec),
                              protocol=PROTOCOL,backend='PERSISTENT_SSH_CPU'),
        connection_limits=dict(identity_preflight_ssh=2,renderer_persistent_ssh=1,total_gate_ssh=3,GET=1),
        renderer_limits=dict(startup_seconds=STARTUP_SECONDS,rpc_seconds=RPC_SECONDS,request_bytes=REQUEST_BYTES,
            response_bytes=RESPONSE_BYTES,calibration_RPC=17,live_RPC=21,total_RPC=38,
            stderr_bytes=1024*1024,RSS_max_bytes=2*1024**3,
            automatic_reconnect=0,automatic_retries=0,CPU_threads=1),
        entry=dict(module='risk_agent_epr.live.runner.execute_live',CLI='scripts/run_p2_d10c6_remote_r1.py',
                   CLI_default='plan',actual_TTY_confirmation_required=True,scope_overrides=False))
    return value


def validate_remote_manifest(root,manifest):
    expected = manifest_remote(root,code_freeze_commit=manifest['code_freeze_commit'],run_id=manifest['run_id'],
                               renderer_audit=manifest['renderer_audit'])
    require(manifest == expected,'remote_manifest_not_exact')


def verify_cpu_audit(root,binding):
    require(type(binding) is dict and set(binding) == {'path','sha256'},'remote_CPU_audit_binding')
    receipt_path = checked_path(root,binding['path']);receipt = checked_json(receipt_path,binding['sha256'])
    require(receipt['schema'] == 'p2_d10c6_remote_r1_CPU_audit_v1' and receipt['status'] == 'REMOTE_CPU_RENDERER_PASS'
        and receipt['real_SSH_connections'] == 1 and receipt['HTTP_requests'] == receipt['model_calls'] ==
        receipt['production_nonce_claims'] == receipt['real_runs_created'] == 0,'remote_CPU_audit_scope')
    require(receipt['spec'] == remote_spec(root),'remote_CPU_audit_spec_changed')
    from .c6_remote_meter import program_sha
    require(receipt['channel']['program_sha256'] == program_sha(),'remote_CPU_audit_program_changed')
    channel = receipt['channel']
    require(channel['closed'] is True and channel['state'] == 'CLOSED' and channel['cleanup_errors'] == []
        and channel['fatal_error'] is None and channel['synthetic_fixture'] is False
        and channel['ssh_attempts'] == 1 and channel['automatic_reconnect'] == 0
        and channel['release']['released'] is True and channel['measurements'] == channel['calibration_count'] == 17
        and channel['live_count'] == 0,'remote_CPU_audit_cleanup_or_counts')
    jobs = calibration_jobs(root)
    require(len(channel['calibration']) == len(channel['measurement_records']) == 17,'remote_CPU_audit_calibration_set')
    from .c6_remote_protocol import validate_measurement
    for job,row,record in zip(jobs,channel['calibration'],channel['measurement_records']):
        require(row['name'] == job['name'] and row['wire_hash'] == job['wire_hash']
            and record['request']['wire'] == job['wire'] and record['request']['purpose'] == 'calibration',
            'remote_CPU_audit_wire_binding')
        require(row == dict(name=job['name'],expected=job['expected'],**record['response']),
                'remote_CPU_audit_calibration_receipt_changed')
        validate_measurement(record['response'],record['request'],channel['identity'])
        for field in ('token_ids_sha256','rendered_utf8_sha256'):
            if 'expected_'+field in job:
                require(record['response'][field] == job['expected_'+field],'remote_CPU_historical_render_hash')
        require(row['prompt_tokens'] == record['response']['prompt_tokens'] and
            (job['expected'] is None or row['prompt_tokens'] == job['expected']),'remote_CPU_audit_count_mismatch')
    for name,spec in receipt['artifacts'].items():
        path = checked_path(root,name)
        require(sha(path) == spec['sha256'] and path.stat().st_size == spec['size_bytes'],'remote_CPU_audit_artifact_changed')
    base = receipt_path.parent.relative_to(root).as_posix()
    require({base+'/channel/'+n for n in ('stdout.raw','stderr.raw','ssh_client.log','epr_audit.jsonl')} <= set(receipt['artifacts']),
            'remote_CPU_raw_evidence_required')
    require(read(root/receipt['artifacts_root'])['actual_SSH_attempts'] == 1,'remote_CPU_audit_authorization_claim')
    from .c6_remote_protocol import decode_frame
    frames = [decode_frame(line) for line in (receipt_path.parent/'channel/stdout.raw').read_bytes().splitlines(keepends=True)]
    require(frames == [channel['hello'],*[r['response'] for r in channel['measurement_records']],channel['closed_frame']],
            'remote_CPU_original_stdout_binding')
    require(channel['hello']['mode'] == 'AUDIT','remote_CPU_audit_not_gate_session')
    return receipt


def verify_remote_freeze(root,manifest):
    from .c6_validation import verify_freeze_blobs
    subprocess.run(['git','merge-base','--is-ancestor',C6_REMOTE.base,manifest['code_freeze_commit']],
                   cwd=root,check=True,capture_output=True)
    verify_freeze_blobs(root,manifest)


def require_worker_listener(settings: RemoteModelSettings) -> None:
    """Check the WSL end of the existing loopback forward without a TCP probe."""
    worker = next(w for w in settings.workers if w.worker_id == 'worker-0')
    url = urlsplit(worker.base_url)
    require(url.hostname in ('localhost', '127.0.0.1') and url.port is not None,
            'remote_worker0_loopback_required')
    # Linux /proc/net/tcp represents 127.0.0.1 in little-endian byte order.
    address = f'0100007F:{url.port:04X}'
    rows = (line.split() for line in Path('/proc/net/tcp').read_text().splitlines()[1:])
    require(any(row[1] == address and row[3] == '0A' for row in rows),
            'remote_worker0_local_forward_missing_before_nonce')


def validate_remote_readiness(root,manifest,acceptance):
    require_clean_worktree(root);verify_c6_history(root);validate_remote_manifest(root,manifest)
    require(acceptance['schema'] == 'p2_d10c6_remote_r1_acceptance_v1' and
        acceptance['status'] == C6_REMOTE.acceptance_status and
        acceptance['manifest_sha256'] == sha(root/C6_REMOTE.manifest) and
        acceptance['dependencies_hash'] == digest(manifest['dependencies']) and
        acceptance['code_freeze_commit'] == manifest['code_freeze_commit'],'remote_offline_acceptance_binding')
    verify_remote_freeze(root,manifest)
    verify_cpu_audit(root,manifest['renderer_audit'])
    from .c6_remote_tests import validate_remote_tests
    proof = acceptance['offline_evidence']
    tested = validate_remote_tests(root,checked_path(root,proof['directory']),checked_path(root,proof['freeze']))
    require(digest(tested) == proof['validation_hash'],'remote_offline_tests_changed')
    settings = RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
    require(bool(settings.resolve_api_key()),'remote_model_API_key_required');tls_metadata(settings)
    require(not (root/manifest['private_output']).exists(),'remote_new_run_required')
    require_worker_listener(settings)
    return dict(status='READY_FOR_ACTUAL_TTY_CONFIRMATION',renderer='REMOTE_CPU',research_dataset_eligible=False)


def open_remote_parent(*,root,grant_bytes,confirmation_witness):
    from .admission import _open
    from .contracts import receipt_scope
    from risk_agent.intervention.operator_trust_store import strict_json
    from risk_agent.intervention.user_confirmed_admission import require_user_confirmation_witness
    from datetime import datetime,timezone
    grant = strict_json(grant_bytes)
    record = require_user_confirmation_witness(confirmation_witness,scope_hash=receipt_scope(grant),now=datetime.now(timezone.utc))
    require(record.get('stage') == C6_REMOTE.stage,'remote_actual_TTY_witness_stage')
    raw = (root/C6_REMOTE.manifest).read_bytes();manifest = read(root/C6_REMOTE.manifest)
    return _open(root=root,directory=root.resolve()/manifest['private_output'],manifest=manifest,raw_manifest=raw,
        grant=grant,witness=confirmation_witness,offline=False,protocol=C6_REMOTE)
