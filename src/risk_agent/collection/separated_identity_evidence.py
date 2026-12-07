"""Explicit composite evidence: prior full scan plus fresh metadata, never a fake scan."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta
import hashlib
import json
import math
import stat
from pathlib import Path

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied, _date
from risk_agent.intervention.live_preflight import ServerIdentityEvidence, configuration_identity
from risk_agent.intervention.server_identity_attestation import validate_metadata
from .separated_identity_remote import PROFILE, FILE_SIZES, WEIGHT_BYTES, build_remote_program

STABLE_FIELDS = (
    'hostname','uid','worker_id','host','port','pid','process_start_ticks','process_start_time',
    'deployment_id','worker_process_identity_sha256','physical_gpu_id','gpu_uuid',
    'vllm_version','vllm_version_status','vllm_version_audit','model_id','model_path',
    'context_window','dtype','tool_call_parser','automatic_tool_choice',
    'model_generation_defaults','peer_certificate_sha256','ca_sha256',
    'engineering_pilot_only','research_dataset_eligible',
)


def deny(condition: bool, reason: str) -> None:
    if not condition:
        raise LiveAdmissionDenied(reason)


def validate_packet(packet: dict, *, phase: str, binding: dict, root: Path) -> dict:
    document, audit = packet['document'], packet['ssh_audit']
    raw = packet['raw_stdout_utf8'].encode()
    deny(json.loads(raw) == document and hashlib.sha256(raw).hexdigest() == audit['stdout_sha256'],
         'separated_original_stdout_hash_mismatch')
    deny(document['profile'] == PROFILE and document['phase'] == phase
         and document['binding'] == binding, 'separated_packet_scope_mismatch')
    deny(audit['profile'] == PROFILE and audit['phase'] == phase and audit['binding'] == binding
         and audit['ssh_attempts'] == 1 and audit['remote_commands'] == 1
         and audit['ssh_exit_code'] == 0 and audit['ssh_process_reaped'] is True
         and audit['publickey_authenticated'] is True and audit['remote_exit_status_zero'] is True
         and audit['release_confirmed'] is True and audit['automatic_retries'] == 0
         and audit['tunnels_created'] == 0 and audit['batch_mode'] is True
         and audit['strict_host_key_checking'] is True and audit['clear_all_forwardings'] is True
         and type(audit['elapsed_seconds']) in (int,float) and math.isfinite(audit['elapsed_seconds'])
         and 0 <= audit['elapsed_seconds'] <= (14400 if phase == 'prepare' else 120)
         and audit.get('local_timeout', False) is False,
         'separated_strict_ssh_or_release_incomplete')
    deny(audit['collector_sha256'] == hashlib.sha256((root/'scripts/collect_worker1_identity.py').read_bytes()).hexdigest(),
         'separated_collector_changed')
    expected_program=build_remote_program(root,phase=phase,binding=binding,
        prepared_snapshot=document['file_snapshot'] if phase=='refresh' else None)
    deny(audit['program_sha256']==hashlib.sha256(expected_program).hexdigest(),
         'separated_remote_program_mismatch')
    deny(set(document['file_snapshot']) == set(FILE_SIZES), 'separated_file_set_changed')
    for name, size in FILE_SIZES.items():
        item = document['file_snapshot'][name]
        deny(all(type(item['target'][k]) is int for k in ('device','inode','size','mtime_ns','ctime_ns','mode'))
             and item['target']['size'] == size and stat.S_ISREG(item['target']['mode'])
             and item['chain'] and Path(item['resolved']).is_absolute()
             and Path(item['path'])==Path(document['metadata']['model_path'])/name,
             'separated_file_snapshot_incomplete')
    deny(document['full_weight_hashes_computed'] is (phase == 'prepare')
         and type(document['weight_bytes_read']) is int
         and document['weight_bytes_read'] == (WEIGHT_BYTES if phase == 'prepare' else 0),
         'separated_weight_read_claim_invalid')
    metadata = document['metadata']
    if phase == 'prepare':
        validate_metadata(metadata, root, allow_unknown_vllm_version=True, worker_id='worker-0')
    else:
        deny('weights' not in metadata and 'weight_file_times' not in metadata
             and 'weight_files_predate_process_start' not in metadata,
             'refresh_cannot_claim_full_weight_hashes')
        deny(metadata['deployment_ownership_verified'] is True
             and metadata['listener_owned_by_process'] is True
             and metadata['process_alive_before_after'] is True,
             'separated_current_worker_not_live_or_owned')
    return document


def validate_pair(preparation: dict, refresh: dict, *, binding: dict, root: Path,
                  now: datetime, require_fresh: bool = True) -> tuple[dict, dict]:
    first = validate_packet(preparation, phase='prepare', binding=binding, root=root)
    second = validate_packet(refresh, phase='refresh', binding=binding, root=root)
    deny(first['file_snapshot'] == second['file_snapshot'], 'separated_file_identity_changed')
    a, b = first['metadata'], second['metadata']
    deny(all(k in a and k in b and a[k] == b[k] for k in STABLE_FIELDS),
         'separated_worker_or_configuration_changed')
    full_time, quick_time = _date(a['observed_at']), _date(b['observed_at'])
    deny(full_time <= quick_time <= now, 'separated_observation_time_order_invalid')
    expiry = full_time + timedelta(seconds=3600)
    deny(now < expiry, 'separated_full_scan_evidence_expired')
    if require_fresh:
        deny(0 <= (now-full_time).total_seconds() <= 600
             and (expiry-now).total_seconds() >= 900,
             'separated_prepared_identity_too_old_for_admission')
    return first, second


class SeparatedIdentityVerifier:
    """Trusted-local one-run proof; no claim of operator signature or new full scan."""
    def __init__(self, *, root: Path, settings, binding: dict, preparation: dict, refresh: dict,
                 now: datetime):
        validate_pair(preparation, refresh, binding=binding, root=root, now=now)
        self.root, self.settings = root, settings
        self.binding = json.loads(json.dumps(binding))
        self._payload = dict(profile=PROFILE, binding=self.binding,
            preparation=preparation, refresh=refresh,
            evidence_role='PRIOR_FULL_HASH_PLUS_CURRENT_METADATA_NOT_A_FRESH_FULL_SCAN',
            research_dataset_eligible=False)
        self._seal = canonical_hash(self._payload)
        meta = preparation['document']['metadata']
        raw = json.dumps(self._payload, sort_keys=True, separators=(',',':')).encode()
        self.evidence = ServerIdentityEvidence(
            configuration_identity(settings, 'worker-0'), meta['ca_sha256'], meta['peer_certificate_sha256'],
            canonical_hash(meta['weights']), meta['worker_process_identity_sha256'], 8192,
            meta['observed_at'], (_date(meta['observed_at'])+timedelta(seconds=3600)).isoformat(),
            'USER_REVIEWED_SEPARATED_FULL_SCAN_AND_METADATA_NOT_INDEPENDENTLY_SIGNED', raw)
        self._evidence_seal = canonical_hash({k:v for k,v in asdict(self.evidence).items() if k!='proof'})

    def verify(self, evidence: ServerIdentityEvidence) -> bool:
        deny(canonical_hash(self._payload) == self._seal
             and json.loads(evidence.proof) == self._payload
             and canonical_hash({k:v for k,v in asdict(evidence).items() if k!='proof'}) == self._evidence_seal
             and evidence.identity == configuration_identity(self.settings, 'worker-0'),
             'separated_composite_proof_modified')
        # Original hash/identity validator remains authoritative at every request.
        validate_packet(self._payload['preparation'], phase='prepare', binding=self.binding, root=self.root)
        validate_packet(self._payload['refresh'], phase='refresh', binding=self.binding, root=self.root)
        return True
