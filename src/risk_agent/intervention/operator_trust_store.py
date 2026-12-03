"""Fixed, independently owned B0 policy. No environment/YAML/approval key lookup.

Only an external Operator provisions these paths. This module never creates them.
The Agent must run under a different UID; root-controlled policy and non-writable
ancestor directories are the local trust anchor, not a key's presence in a repo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import stat
from typing import Any

from .live_gate_authorization import LiveAdmissionDenied, NonceLedger

OPERATOR_UID = 0
POLICY_PATH = Path('/etc/risk-agent/operator/b0-trust.json')
KEY_DIRECTORY = Path('/etc/risk-agent/operator')
LEDGER_PATH = Path('/var/lib/risk-agent/operator/nonces.sqlite3')


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise LiveAdmissionDenied('duplicate_JSON_key')
        result[key] = value
    return result


def strict_json(raw: bytes) -> dict[str, Any]:
    if len(raw) > 65536:
        raise LiveAdmissionDenied('approval_or_policy_document_too_large')
    def invalid(value):
        raise LiveAdmissionDenied('nonfinite_JSON_value')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object, parse_constant=invalid)
        if type(value) is not dict:
            raise LiveAdmissionDenied('JSON_object_required')
        return value
    except LiveAdmissionDenied:
        raise
    except Exception as exc:
        raise LiveAdmissionDenied('invalid_operator_JSON') from exc


def assert_operator_path(path: Path, *, writable_file: bool = False) -> os.stat_result:
    """Reject symlinks, same-UID ownership and Agent-writable ancestors (incl ACLs)."""
    if os.geteuid() == OPERATOR_UID or not path.is_absolute():
        raise LiveAdmissionDenied('independent_operator_UID_required')
    for component in (*reversed(path.parents), path):
        info = component.lstat()
        is_leaf = component == path
        if stat.S_ISLNK(info.st_mode) or info.st_uid != OPERATOR_UID:
            raise LiveAdmissionDenied('operator_path_owner_or_symlink_invalid')
        if is_leaf:
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise LiveAdmissionDenied('operator_file_not_regular_single_link')
            if info.st_mode & (0o007 if writable_file else 0o022):
                raise LiveAdmissionDenied('operator_file_permissions_invalid')
            if not os.access(component, os.R_OK) or (writable_file and not os.access(component, os.W_OK)):
                raise LiveAdmissionDenied('operator_file_not_accessible')
            if not writable_file and os.access(component, os.W_OK):
                raise LiveAdmissionDenied('operator_policy_or_key_Agent_writable')
        elif (not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o022 or os.access(component, os.W_OK)):
            raise LiveAdmissionDenied('operator_directory_Agent_writable')
    return path.stat()


def _read_protected(path: Path) -> bytes:
    before = assert_operator_path(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        current = os.fstat(fd)
        if (before.st_dev, before.st_ino) != (current.st_dev, current.st_ino):
            raise LiveAdmissionDenied('operator_file_changed_during_open')
        raw = os.read(fd, 65537)
    finally:
        os.close(fd)
    after = assert_operator_path(path)
    if (before.st_dev, before.st_ino, before.st_mtime_ns, before.st_size) != (
            after.st_dev, after.st_ino, after.st_mtime_ns, after.st_size):
        raise LiveAdmissionDenied('operator_file_changed_during_read')
    return raw


@dataclass(frozen=True)
class OperatorB0Policy:
    key_id: str
    operator_id: str
    source_id: str
    public_key_fingerprint: str
    ledger_id: str
    file_identity: tuple[int, int]
    journal_identity: tuple[int, int]
    policy_sha256: str
    public_key: bytes = field(repr=False)

    def revalidate(self) -> None:
        if load_operator_policy() != self:
            raise LiveAdmissionDenied('operator_trust_policy_changed')

    def validate_store(self) -> None:
        self.revalidate()
        for path, expected in ((LEDGER_PATH, self.file_identity),
                               (Path(str(LEDGER_PATH) + '-journal'), self.journal_identity)):
            info = assert_operator_path(path, writable_file=True)
            if (info.st_dev, info.st_ino) != expected:
                raise LiveAdmissionDenied('operator_nonce_storage_replaced')

    def open_ledger(self) -> NonceLedger:
        return NonceLedger.open_operator_owned(LEDGER_PATH, file_identity=self.file_identity,
            journal_identity=self.journal_identity, ledger_id=self.ledger_id, storage_guard=self.validate_store)


def load_operator_policy() -> OperatorB0Policy:
    """No path argument: ordinary project configuration cannot select a trust root."""
    try:
        raw = _read_protected(POLICY_PATH)
        data = strict_json(raw)
        expected = {'schema_version', 'key_id', 'operator_id', 'source_id', 'public_key_path',
                    'public_key_fingerprint', 'ledger_path', 'ledger_id', 'ledger_device', 'ledger_inode',
                    'journal_device', 'journal_inode'}
        if set(data) != expected or type(data['schema_version']) is not int or data['schema_version'] != 1:
            raise LiveAdmissionDenied('operator_policy_schema_invalid')
        key_path = Path(data['public_key_path'])
        if not key_path.is_absolute() or not key_path.is_relative_to(KEY_DIRECTORY) or Path(data['ledger_path']) != LEDGER_PATH:
            raise LiveAdmissionDenied('operator_policy_paths_not_fixed')
        public_key = _read_protected(key_path)
        fingerprint = 'sha256:' + hashlib.sha256(public_key).hexdigest()
        if len(public_key) != 32 or data['public_key_fingerprint'] != fingerprint:
            raise LiveAdmissionDenied('operator_public_key_fingerprint_mismatch')
        for name in ('key_id', 'operator_id', 'source_id', 'ledger_id'):
            if type(data[name]) is not str or not data[name].strip():
                raise LiveAdmissionDenied('operator_policy_identity_missing')
        for name in ('ledger_device', 'ledger_inode', 'journal_device', 'journal_inode'):
            if type(data[name]) is not int or data[name] < 0:
                raise LiveAdmissionDenied('operator_storage_pin_invalid')
        return OperatorB0Policy(data['key_id'], data['operator_id'], data['source_id'], fingerprint,
            data['ledger_id'], (data['ledger_device'], data['ledger_inode']),
            (data['journal_device'], data['journal_inode']), hashlib.sha256(raw).hexdigest(), public_key)
    except LiveAdmissionDenied:
        raise
    except Exception as exc:
        raise LiveAdmissionDenied('BLOCKED_BY_OPERATOR_TRUST_ANCHOR') from exc
