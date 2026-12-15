"""Single-user approval explicitly requested on 2026-12-03; no independent signature.

The controller must first receive a separate, scoped user approval in the chat.
References below are audit records, not cryptographic proof of a chat message.
This mode trusts the local account. It does not resist that account deliberately
editing receipts or rolling back its own ledger. Strict Operator mode is retained.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
from weakref import WeakKeyDictionary

from .live_gate_authorization import ApprovalEnvelope, AuthorizationSession, LiveAdmissionDenied, LiveGateAuthorization, NonceLedger, _date, origin
from .live_preflight import ServerIdentityEvidence, admission_expectations, configuration_identity, require_clean_worktree, tls_metadata, verify_server_identity
from .operator_trust_store import strict_json
from .server_identity_attestation import validate_metadata, validate_b0_receipt
from .trusted_operator_verifier import canonical_bytes, decode_signed_approval, source_pilot_ceilings, validate_b0_caps, validate_b1_caps

MODE = 'USER_CONFIRMED_LOCAL_NOT_INDEPENDENTLY_SIGNED'
POLICY_CHANGE = '2026-12-03 user explicitly requested skipping independent keys, signatures and administrator setup'


def state_directory() -> Path:
    return Path.home() / '.local/state/risk-agent/user-confirmed-pilot'


def _check_file(path: Path, *, directory: bool = False) -> os.stat_result:
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise LiveAdmissionDenied('user_approval_state_symlink')
    s = path.stat()
    if (s.st_uid != os.getuid() or stat.S_IMODE(s.st_mode) != (0o700 if directory else 0o600)
            or not (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode) and s.st_nlink == 1)):
        raise LiveAdmissionDenied('user_approval_state_permissions')
    return s


def _check_store() -> Path:
    directory = state_directory()
    _check_file(directory, directory=True)
    marker = directory / 'storage_identity.json'
    _check_file(marker)
    record = strict_json(marker.read_bytes())
    database = directory / 'nonces.sqlite3'
    s = _check_file(database)
    if record != {'device': s.st_dev, 'inode': s.st_ino}:
        raise LiveAdmissionDenied('user_approval_ledger_replaced_no_automatic_reset')
    return database


def _open_local_ledger() -> NonceLedger:
    """Create once; subsequent opens validate existing storage before constructor."""
    directory = state_directory()
    if not directory.exists():
        if directory.is_symlink():
            raise LiveAdmissionDenied('user_approval_state_symlink')
        directory.parent.mkdir(parents=True, exist_ok=True)
        directory.mkdir(mode=0o700)  # Concurrent/partial initialization fails closed.
        ledger = NonceLedger(directory / 'nonces.sqlite3')
        s = _check_file(ledger.path)
        with (directory / 'storage_identity.json').open('xb') as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(canonical_bytes({'device': s.st_dev, 'inode': s.st_ino}))
            f.flush()
            os.fsync(f.fileno())
        return ledger
    database = _check_store()
    # Do not let CREATE IF NOT EXISTS repair a deleted claims table on reopen.
    with sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True) as db:
        columns = [(r[1], r[2], r[3], r[5]) for r in db.execute('PRAGMA table_info(claims)')]
        if columns != [('nonce', 'TEXT', 0, 1), ('digest', 'TEXT', 1, 0)] or db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
            raise LiveAdmissionDenied('user_approval_ledger_corrupt_no_automatic_reset')
    return NonceLedger(database)


def make_user_envelope(*, root: Path, binding, settings, scope: str,
                       approval_reference: str, budget: dict | None = None,
                       prerequisites: dict | None = None) -> ApprovalEnvelope:
    """Called only after explicit CLI confirmation; never itself grants approval."""
    if not approval_reference or not approval_reference.strip():
        raise LiveAdmissionDenied('separate_explicit_user_approval_required')
    expected = admission_expectations(root, binding, settings)
    if scope == 'GATE_B0_MODELS_PREFLIGHT':
        limits = dict(maximum_branch_count=0, maximum_model_requests=0, maximum_network_requests=1,
                      maximum_completion_tokens=0, maximum_prompt_tokens=0, maximum_wall_time=30,
                      maximum_compute_or_cost_budget=30)
        actions, lifetime, joint = (), 600, 0
        if budget or prerequisites:
            raise LiveAdmissionDenied('B0_cannot_include_B1_budget_or_prerequisites')
        prerequisites = {}
    elif scope == 'GATE_B1_SINGLE_CHECKPOINT':
        if not budget or not prerequisites:
            raise LiveAdmissionDenied('explicit_B1_budget_and_real_prerequisites_required')
        names = ('maximum_branch_count', 'maximum_model_requests', 'maximum_network_requests',
                 'maximum_completion_tokens', 'maximum_prompt_tokens', 'maximum_wall_time', 'maximum_compute_or_cost_budget')
        limits = {name: budget[name] for name in names}
        actions, lifetime, joint = ('CONTINUE', 'REPLAN', 'RETRY'), 3600, prerequisites['maximum_total_tokens']
    else:
        raise LiveAdmissionDenied('unknown_user_approval_scope')
    now = datetime.now(timezone.utc)
    # A repeated approval reference in the same scope remains spent even after a
    # restart or changed timestamp. No newly generated nonce can silently retry it.
    nonce = hashlib.sha256((scope + '\0' + approval_reference).encode()).hexdigest()
    auth = LiveGateAuthorization(**expected, **limits, approval_id=nonce, approval_scope=scope,
        approved_by='explicit_user_chat_confirmation', issued_at=now.isoformat(),
        expires_at=(now + timedelta(seconds=lifetime)).isoformat(), permitted_actions=actions,
        compute_budget_unit='provider_wall_seconds', allowed_network_destinations=(origin(expected['endpoint']),), authorization_nonce=nonce)
    proof = {'schema_version': 1, 'approval_mode': MODE, 'policy_change': POLICY_CHANGE,
             'approval_reference': approval_reference, 'authorization_payload': asdict(auth),
             'maximum_total_tokens': joint, 'prerequisites': prerequisites}
    return decode_signed_approval(canonical_bytes(proof))  # Reuse the exact DTO decoder; no signature is claimed.


class UserConfirmedApprovalVerifier:
    def __init__(self, *, root: Path, binding, settings, envelope: ApprovalEnvelope, approval_reference: str) -> None:
        self.root, self.binding, self.settings = root, binding, settings
        self.expected = admission_expectations(root, binding, settings)
        self.reference, self.digest = approval_reference, envelope.authorization.digest

    def assert_current(self) -> None:
        require_clean_worktree(self.root)
        if admission_expectations(self.root, self.binding, self.settings) != self.expected:
            raise LiveAdmissionDenied('user_approval_commit_or_binding_changed')
        _check_store()

    def verify(self, envelope: ApprovalEnvelope) -> bool:
        self.assert_current()
        d = strict_json(envelope.proof)
        a = envelope.authorization
        if (not self.reference.strip() or a.digest != self.digest
                or d.get('approval_reference') != self.reference or d.get('approval_mode') != MODE
                or d.get('policy_change') != POLICY_CHANGE or d.get('schema_version') != 1
                or d.get('authorization_payload') != json.loads(canonical_bytes(asdict(a)))
                or set(d) != {'schema_version', 'approval_mode', 'policy_change', 'approval_reference', 'authorization_payload', 'maximum_total_tokens', 'prerequisites'}
                or a.approved_by != 'explicit_user_chat_confirmation'
                or a.authorization_nonce != hashlib.sha256((a.approval_scope + '\0' + self.reference).encode()).hexdigest()
                or not _date(a.issued_at) <= datetime.now(timezone.utc) < _date(a.expires_at)):
            raise LiveAdmissionDenied('explicit_user_confirmation_record_mismatch')
        for k, v in self.expected.items():
            if getattr(a, k) != v:
                raise LiveAdmissionDenied('user_approval_binding_mismatch:' + k)
        if a.approval_scope == 'GATE_B0_MODELS_PREFLIGHT':
            # Separate one-GET approvals for the two frozen representative CPs.
            # admission_expectations above still binds the full original CP.
            validate_b0_caps(a, allow_frozen_worker0=True)
            if d['prerequisites'] or d['maximum_total_tokens'] != 0:
                raise LiveAdmissionDenied('B0_cannot_upgrade_to_B1')
        else:
            validate_b1_caps(a, source_pilot_ceilings(self.binding), d['prerequisites'])
            if d['maximum_total_tokens'] != d['prerequisites']['maximum_total_tokens']:
                raise LiveAdmissionDenied('user_joint_budget_mismatch')
        return True


def open_user_session(*, root: Path, binding, settings, envelope: ApprovalEnvelope,
                      approval_reference: str) -> tuple[AuthorizationSession, UserConfirmedApprovalVerifier, NonceLedger]:
    require_clean_worktree(root)
    if strict_json(envelope.proof).get('approval_mode') != MODE:
        raise LiveAdmissionDenied('explicit_user_confirmation_mode_required')
    ledger = _open_local_ledger()
    verifier = UserConfirmedApprovalVerifier(root=root, binding=binding, settings=settings,
        envelope=envelope, approval_reference=approval_reference)
    proof = strict_json(envelope.proof)
    return AuthorizationSession(envelope, verifier=verifier, ledger=ledger, expected=verifier.expected,
        maximum_total_tokens=proof['maximum_total_tokens'] or None), verifier, ledger


def make_user_server_evidence(*, root: Path, settings, raw_metadata: bytes, ssh_audit: dict,
                              worker_id: str = 'worker-1', allow_unknown_vllm_version: bool = True) -> bytes:
    metadata = strict_json(raw_metadata)
    validate_metadata(metadata, root, allow_unknown_vllm_version=allow_unknown_vllm_version, worker_id=worker_id)
    evidence = {'identity': configuration_identity(settings, worker_id), 'ca_sha256': metadata['ca_sha256'],
        'peer_certificate_sha256': metadata['peer_certificate_sha256'],
        'model_weights_sha256': hashlib.sha256(canonical_bytes(metadata['weights'])).hexdigest(),
        'worker_process_identity_sha256': metadata['worker_process_identity_sha256'], 'context_window': 8192,
        'observed_at': metadata['observed_at'],
        'expires_at': (_date(metadata['observed_at']) + timedelta(seconds=3600)).isoformat(),
        'evidence_source': 'USER_REVIEWED_STRICT_SSH_NOT_INDEPENDENTLY_SIGNED'}
    raw = canonical_bytes({'approval_mode': MODE, 'evidence': evidence, 'metadata': metadata,
        'raw_metadata_utf8': raw_metadata.decode('utf-8'), 'ssh_audit': ssh_audit})
    verifier = UserReviewedSSHIdentityVerifier(root, settings, worker_id,
        allow_unknown_vllm_version=allow_unknown_vllm_version)
    verifier.verify(decode_user_server_evidence(raw))
    return raw


def decode_user_server_evidence(raw: bytes) -> ServerIdentityEvidence:
    d = strict_json(raw)
    return ServerIdentityEvidence(**d['evidence'], proof=raw)


class UserReviewedSSHIdentityVerifier:
    """Local review of real SSH evidence; explicitly not an Operator attestation."""
    def __init__(self, root: Path, settings, worker_id: str, *, allow_unknown_vllm_version: bool = True) -> None:
        self.root, self.expected = root, configuration_identity(settings, worker_id)
        self.worker_id, self.allow_unknown_vllm_version = worker_id, allow_unknown_vllm_version

    def verify(self, evidence: ServerIdentityEvidence) -> bool:
        d = strict_json(evidence.proof)
        audit, m = d['ssh_audit'], d['metadata']
        if (d.get('approval_mode') != MODE or d['evidence'] != {k: v for k, v in asdict(evidence).items() if k != 'proof'}
                or evidence.identity != self.expected or strict_json(d['raw_metadata_utf8'].encode()) != m
                or audit.get('evidence_role') != 'live_read_only_ssh_collection'
                or audit.get('ssh_exit_code') != 0 or audit.get('ssh_attempts') != 1
                or audit.get('remote_commands') != 1 or audit.get('tunnels_created') != 0
                or audit.get('batch_mode') is not True or audit.get('strict_host_key_checking') is not True
                or audit.get('clear_all_forwardings') is not True or not audit.get('user_approval_reference')
                or audit.get('stdout_sha256') != hashlib.sha256(d['raw_metadata_utf8'].encode()).hexdigest()):
            raise LiveAdmissionDenied('real_strict_SSH_collection_and_user_review_required')
        validate_metadata(m, self.root, allow_unknown_vllm_version=self.allow_unknown_vllm_version,
            worker_id=self.worker_id)
        if (evidence.ca_sha256 != m['ca_sha256'] or evidence.peer_certificate_sha256 != m['peer_certificate_sha256']
                or evidence.worker_process_identity_sha256 != m['worker_process_identity_sha256']
                or evidence.model_weights_sha256 != hashlib.sha256(canonical_bytes(m['weights'])).hexdigest()
                or evidence.observed_at != m['observed_at'] or evidence.context_window != 8192
                or not 0 < (_date(evidence.expires_at) - _date(evidence.observed_at)).total_seconds() <= 3600):
            raise LiveAdmissionDenied('user_reviewed_server_evidence_binding_mismatch')
        return True


def validate_user_b1_prerequisites(*, root: Path, binding, settings, envelope: ApprovalEnvelope,
                                   b0_receipt: bytes, server_evidence: bytes):
    now = datetime.now(timezone.utc)
    receipt = strict_json(b0_receipt)
    if receipt.get('status') != 'PASS':
        raise LiveAdmissionDenied('B1_requires_actual_B0_PASS')
    validate_b0_receipt(receipt, admission_expectations(root, binding, settings))
    if not 0 <= (now - _date(receipt['completed_at'])).total_seconds() <= 3600:
        raise LiveAdmissionDenied('B0_result_stale')
    evidence = decode_user_server_evidence(server_evidence)
    verifier = UserReviewedSSHIdentityVerifier(root, settings, 'worker-1')
    tls, _ = tls_metadata(settings)
    verify_server_identity(evidence, verifier, configuration_identity(settings, 'worker-1'), tls['ca_sha256'], now)
    if not 0 <= (now - _date(evidence.observed_at)).total_seconds() <= 600:
        raise LiveAdmissionDenied('B1_requires_fresh_server_identity')
    p = strict_json(envelope.proof)['prerequisites']
    if (p['b0_receipt_sha256'] != hashlib.sha256(b0_receipt).hexdigest()
            or p['server_attestation_sha256'] != hashlib.sha256(server_evidence).hexdigest()):
        raise LiveAdmissionDenied('B1_user_reviewed_evidence_digest_mismatch')
    return evidence, verifier


# Application trust input for new finite scopes. This is the same trusted-local-
# account mode, not an independent signature or an OS/Python sandbox. A trusted
# interactive host calls witness_user_message with its ACTUAL user event. No CLI
# or approval-file decoder in this project calls that function.
_USER_WITNESSES = WeakKeyDictionary()


class UserConfirmationWitness:
    def __init__(self):
        raise LiveAdmissionDenied('trusted_interactive_user_event_required')


def witness_user_message(*, user_message: str, user_event_id: str, final_head: str,
                         manifest_sha256: str, approval_reference: str, scope_hash: str,
                         issued_at: str, expires_at: str) -> UserConfirmationWitness:
    """Trusted host boundary, never a file/CLI consent flag or an approval issuer.

    Like the existing user-confirmed mode this cannot resist deliberate Python
    execution by the same local account. It does reject a static JSON pretending
    to be a witnessed user message. Do not call before a NEW scoped user event.
    """
    if (type(user_message) is not str or not (user_message.strip().startswith('批准执行 P2-D10-C4')
            or user_message.strip().lower().startswith('approve p2-d10-c4'))
            or not user_event_id.startswith('user:')
            or not approval_reference.startswith('USER_CONFIRMED_P2_D10C4_')
            or any(v not in user_message for v in (final_head, manifest_sha256, approval_reference))
            or len(final_head) != 40 or any(c not in '0123456789abcdef' for c in final_head)
            or any(len(v) != 64 or any(c not in '0123456789abcdef' for c in v) for v in (manifest_sha256, scope_hash))
            or not 0 < (_date(expires_at)-_date(issued_at)).total_seconds() <= 18000):
        raise LiveAdmissionDenied('scoped_actual_user_confirmation_required')
    witness = UserConfirmationWitness.__new__(UserConfirmationWitness)
    witness.record = dict(approval_mode=MODE, user_event_id=user_event_id,
        source_message_sha256=hashlib.sha256(user_message.encode()).hexdigest(),
        final_head=final_head, manifest_sha256=manifest_sha256, reference=approval_reference,
        scope_hash=scope_hash, issued_at=issued_at, expires_at=expires_at)
    _USER_WITNESSES[witness] = canonical_bytes(witness.record)
    return witness


def require_user_confirmation_witness(witness, *, scope_hash: str, now: datetime) -> dict:
    if (type(witness) is not UserConfirmationWitness or witness not in _USER_WITNESSES
            or canonical_bytes(witness.record) != _USER_WITNESSES[witness]
            or witness.record['scope_hash'] != scope_hash
            or not _date(witness.record['issued_at']) <= now < _date(witness.record['expires_at'])):
        raise LiveAdmissionDenied('trusted_user_confirmation_witness_missing_or_changed')
    if 'delegation_sha256' in witness.record:
        from risk_agent_epr.live.pilot_delegation import active_policy
        if active_policy(Path(witness.record['project_root']), witness.record['stage']) != witness.record['delegation_sha256']:
            raise LiveAdmissionDenied('pilot_delegation_revoked')
    return dict(witness.record)


def witness_delegated_pilot(*, root: Path, batch: dict, grant: dict, protocol) -> UserConfirmationWitness:
    """Issue an in-memory grant witness from project delegation, never from a terminal transcript."""
    from risk_agent_epr.live.contracts import receipt_scope, require
    from risk_agent_epr.live.pilot_delegation import MODE as delegated_mode, event_hash, validate_live_policy
    policy = validate_live_policy(root, batch, protocol, grant['manifest_sha256'])
    require(grant['evidence_role'] == delegated_mode and grant['delegation_sha256'] == policy
            and grant['reference'].startswith(protocol.approval_prefix)
            and grant['run_id'] in {r['run_id'] for r in batch['roster']}, 'delegation_grant')
    event = event_hash(batch, grant['final_head'], grant['manifest_sha256'], grant['reference'],
                       grant['issued_at'], grant['expires_at'])
    witness = UserConfirmationWitness.__new__(UserConfirmationWitness)
    witness.record = dict(approval_mode=delegated_mode, stage=protocol.stage, project_root=str(root.resolve()),
        delegation_sha256=policy, delegation_event_sha256=event, final_head=grant['final_head'],
        manifest_sha256=grant['manifest_sha256'], reference=grant['reference'], scope_hash=receipt_scope(grant),
        issued_at=grant['issued_at'], expires_at=grant['expires_at'])
    _USER_WITNESSES[witness] = canonical_bytes(witness.record)
    return witness


def witness_c6_user_message(*, user_message: str, user_event_id: str, final_head: str,
                            manifest_sha256: str, approval_reference: str, scope_hash: str,
                            issued_at: str, expires_at: str, protocol=None) -> UserConfirmationWitness:
    """C6 terminal-event issuer, sharing the existing in-memory witness registry.

    This is trusted-local-account mode, not a signature or resistance to arbitrary
    Python code deliberately executed by that same account. No JSON decoder calls it.
    """
    stage,prefix = 'P2-D10-C6','USER_CONFIRMED_P2_D10C6_'
    if protocol is not None:
        from risk_agent_epr.live.contracts import remote_protocol
        if not remote_protocol(protocol):
            raise LiveAdmissionDenied('unregistered_C6_terminal_protocol')
        stage,prefix = protocol.stage,protocol.approval_prefix
    if (type(user_message) is not str or not user_event_id.startswith('user:tty:')
            or not approval_reference.startswith(prefix)
            or user_message != f'批准执行 {stage} {final_head} {manifest_sha256} {approval_reference}'
            or len(final_head) != 40 or any(c not in '0123456789abcdef' for c in final_head)
            or any(len(v) != 64 or any(c not in '0123456789abcdef' for c in v)
                   for v in (manifest_sha256,scope_hash))
            or not 0 < (_date(expires_at)-_date(issued_at)).total_seconds() <= 18000):
        raise LiveAdmissionDenied('C6_actual_scoped_terminal_confirmation_required')
    witness = UserConfirmationWitness.__new__(UserConfirmationWitness)
    witness.record = dict(approval_mode=MODE,stage=stage,user_event_id=user_event_id,
        source_message_sha256=hashlib.sha256(user_message.encode()).hexdigest(),final_head=final_head,
        manifest_sha256=manifest_sha256,reference=approval_reference,scope_hash=scope_hash,
        issued_at=issued_at,expires_at=expires_at)
    _USER_WITNESSES[witness] = canonical_bytes(witness.record)
    return witness
