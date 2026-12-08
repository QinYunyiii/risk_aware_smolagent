"""V2 producer wiring and strict admission, without a live execution entry.

This module constructs reviewed remote source bytes but never starts SSH. A
future authorized transport must wrap its *actual* send/receive boundary using
the supplied challenge. Existing V1 packets are never relabelled as V2.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta
import ast
import hashlib
import json
from pathlib import Path
import types

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.collection import separated_identity_evidence as legacy
from risk_agent.collection.separated_identity_remote import build_remote_program
from risk_agent.intervention.live_preflight import ServerIdentityEvidence, configuration_identity
from .time_evidence import (SCHEMA, Challenge, LocalSample, TimeEvidenceSession,
                            require, validate_pair_time, iso, NS)

PROFILE = 'separated-identity-time-v2'


def build_remote_program_v2(root: Path, *, phase: str, binding: dict, challenge: Challenge,
                             prepared_snapshot: dict | None = None) -> bytes:
    """Same read-only collector/limits/weights; append real kernel clock fields."""
    require(challenge.phase == phase and challenge.binding_hash == canonical_hash(binding), 'REMOTE_PROGRAM_CHALLENGE_SCOPE')
    source = build_remote_program(root, phase=phase, binding=binding, prepared_snapshot=prepared_snapshot).decode()
    constants = dict(schema=SCHEMA, evidence_id=challenge.evidence_id, challenge_nonce=challenge.challenge_nonce,
                     phase=phase, binding_hash=challenge.binding_hash)
    # Called only AFTER original collector ownership/file checks. No new remote
    # command, time-daemon query, disk write, import of vLLM or weight reread.
    remote_helper = '''
def _d91_stamp(document, constants):
 import pathlib,socket,datetime,time
 meta=document['metadata'];pid=meta['pid'];proc=pathlib.Path('/proc')/str(pid)
 boot_before=pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip()
 ticks=proc.joinpath('stat').read_text().split(') ',1)[1].split()[19]
 if ticks!=str(meta['process_start_ticks']):raise RuntimeError('D91_worker_restarted_before_stamp')
 mono=time.monotonic_ns();wall=datetime.datetime.now(datetime.timezone.utc).isoformat()
 boot_after=pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip()
 if boot_before!=boot_after or proc.joinpath('stat').read_text().split(') ',1)[1].split()[19]!=ticks:
  raise RuntimeError('D91_boot_or_worker_changed_during_stamp')
 return dict(constants,remote_hostname=socket.gethostname(),remote_host_boot_id=boot_before,
  remote_worker_pid=pid,remote_process_start_time=meta['process_start_time'],remote_process_start_ticks=ticks,
  remote_wall_utc=wall,remote_monotonic_ns=mono,remote_clock_sync_status='UNKNOWN',
  remote_reported_clock_offset='UNKNOWN',remote_reported_clock_uncertainty='UNKNOWN')
'''
    # The old source contains its own builder's launcher *string* too. Modify
    # only the real top-level launch AST, never a matching string literal.
    tree = ast.parse(source)
    launches = [node for node in tree.body if isinstance(node, ast.Try)
                and any(isinstance(s, ast.Assign) and isinstance(s.value, ast.Call)
                        and isinstance(s.value.func, ast.Name) and s.value.func.id == 'collect_document'
                        for s in node.body)]
    require(len(launches) == 1, 'REVIEWED_REMOTE_LAUNCHER_CHANGED')
    launch = launches[0]
    emits = [s for s in launch.body if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)
             and isinstance(s.value.func, ast.Name) and s.value.func.id == 'print']
    require(len(emits) == 1, 'REVIEWED_REMOTE_EMIT_CHANGED')
    additions = ast.parse("document['profile']=" + repr(PROFILE) + '\n'
                         + "document['time_evidence']=_d91_stamp(document," + repr(constants) + ')').body
    index = launch.body.index(emits[0]); launch.body[index:index] = additions
    index = tree.body.index(launch); tree.body[index:index] = ast.parse(remote_helper).body
    return ast.unparse(ast.fix_missing_locations(tree)).encode()


def validate_packet_v2(packet: dict, *, root: Path, binding: dict, challenge: Challenge) -> dict:
    require(packet.get('document', {}).get('profile') == PROFILE
            and packet['document'].get('time_evidence', {}).get('schema') == SCHEMA,
            'V1_TIME_EVIDENCE_CANNOT_UPGRADE')
    def program(root, *, phase, binding, prepared_snapshot=None):
        return build_remote_program_v2(root, phase=phase, binding=binding, challenge=challenge,
                                       prepared_snapshot=prepared_snapshot)
    # Reuse *all* original non-time packet, program, strict SSH, CA/weight,
    # ownership and release checks against the new actual program hash/profile.
    check = types.FunctionType(legacy.validate_packet.__code__,
        {**legacy.validate_packet.__globals__, 'PROFILE': PROFILE, 'build_remote_program': program},
        'validate_packet_v2', legacy.validate_packet.__defaults__, legacy.validate_packet.__closure__)
    return check(packet, phase=challenge.phase, binding=binding, root=root)


def accept_packet_v2(session: TimeEvidenceSession, packet: dict, *, root: Path,
                     binding: dict, challenge: Challenge, received: LocalSample) -> dict:
    # A failed packet may not be corrected/replayed under its old nonce.
    # Consume the clock envelope before structural validation; it grants nothing
    # until BOTH the actual transport/program evidence and temporal proof pass.
    raw = packet.get('raw_stdout_utf8', '').encode()
    temporal = session.accept(challenge, packet.get('document', {}).get('time_evidence', {}),
                              received=received, document_hash=hashlib.sha256(raw).hexdigest())
    try:
        document = validate_packet_v2(packet, root=root, binding=binding, challenge=challenge)
        require(temporal['remote_worker_pid'] == document['metadata']['pid']
                and temporal['remote_process_start_ticks'] == str(document['metadata']['process_start_ticks'])
                and temporal['remote_process_start_time'] == document['metadata']['process_start_time']
                and temporal['remote_hostname'] == document['metadata']['hostname'], 'TIME_AND_COLLECTOR_IDENTITY_MISMATCH')
        return dict(packet=packet, challenge=asdict(challenge), time=temporal)
    except BaseException as exc:
        # An accepted clock-only envelope must not become an admission receipt.
        session._receipts.pop(challenge.evidence_id, None)
        session._write(challenge.evidence_id+'_admission_rejected.json',
                       dict(status='REJECTED', error_type=type(exc).__name__, error=str(exc),
                            original_document_sha256=hashlib.sha256(raw).hexdigest()))
        raise


class SeparatedIdentityVerifierV2:
    """Composite live-admission proof format, exercised exclusively with Mock here."""
    def __init__(self, *, root: Path, settings, binding: dict, session: TimeEvidenceSession,
                 preparation: dict, refresh: dict):
        self.root, self.settings, self.binding, self.session = root, settings, dict(binding), session
        self.first, self.second = preparation, refresh
        self._payload = dict(profile=PROFILE, binding=binding, preparation=preparation, refresh=refresh,
                             time_evidence_schema=SCHEMA, research_dataset_eligible=False,
                             evidence_role='FULL_HASH_AND_REFRESH_WITH_CHALLENGE_TIME_V2')
        self._seal = canonical_hash(self._payload)
        self._validate()
        metadata = preparation['packet']['document']['metadata']
        first_time = preparation['time']
        # Conservative local challenge send bound, explicitly NOT pretending to
        # be the remote full scan's UTC timestamp.
        start = first_time['local_send_anchored_utc_ns']
        self.evidence = ServerIdentityEvidence(configuration_identity(settings, 'worker-0'),
            metadata['ca_sha256'], metadata['peer_certificate_sha256'], canonical_hash(metadata['weights']),
            metadata['worker_process_identity_sha256'], 8192, iso(start), iso(start+3600*NS),
            'LOCAL_CHALLENGE_BOUND_TIME_V2_NOT_REMOTE_WALL_OR_INDEPENDENT_SIGNATURE',
            json.dumps(self._payload, sort_keys=True, separators=(',', ':')).encode())
        self._identity_seal = canonical_hash({k: v for k, v in asdict(self.evidence).items() if k != 'proof'})

    def _validate(self) -> dict:
        require(canonical_hash(self._payload) == self._seal, 'TIME_COMPOSITE_PROOF_MODIFIED')
        first, second = self.first['packet']['document'], self.second['packet']['document']
        require(first['file_snapshot'] == second['file_snapshot'], 'separated_file_identity_changed')
        require(all(first['metadata'].get(k) == second['metadata'].get(k)
                    and k in first['metadata'] and k in second['metadata'] for k in legacy.STABLE_FIELDS),
                'separated_worker_or_configuration_changed')
        # Challenges and strict packet/program/release evidence are revalidated
        # without consuming the already sealed single-use receipt again.
        from .time_evidence import Challenge, LocalSample
        for envelope in (self.first, self.second):
            c = dict(envelope['challenge']); c['send'] = LocalSample(**c['send'])
            challenge = Challenge(**c)
            validate_packet_v2(envelope['packet'], root=self.root, binding=self.binding, challenge=challenge)
            require(envelope['time']['original_document_sha256'] == hashlib.sha256(
                envelope['packet']['raw_stdout_utf8'].encode()).hexdigest(), 'TIME_DOCUMENT_CHANGED')
        return validate_pair_time(self.session, self.first['time'], self.second['time'])

    def identity_now(self) -> datetime:
        self._validate()
        return self.session.effective_now()

    def verify(self, evidence: ServerIdentityEvidence) -> bool:
        self._validate()
        require(json.loads(evidence.proof) == self._payload
                and canonical_hash({k: v for k, v in asdict(evidence).items() if k != 'proof'}) == self._identity_seal
                and evidence.identity == configuration_identity(self.settings, 'worker-0'), 'TIME_IDENTITY_PROOF_MODIFIED')
        return True
