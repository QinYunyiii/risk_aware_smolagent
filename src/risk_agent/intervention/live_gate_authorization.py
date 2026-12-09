"""Operator-owned trust boundary. This module validates approvals; it cannot issue them.

A verifier is an explicit, trusted application dependency, never selected from YAML,
an environment variable, or an approval's contents. The default verifier denies;
the separate B0 production verifier requires an independently installed trust root.
Python code execution itself is outside this boundary (this is not an OS sandbox).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import stat
import threading
import time
from typing import Any, Callable, Protocol
from urllib.parse import urlsplit
from urllib.parse import quote

from risk_agent.agent.agent_state_adapter import canonical_hash


class LiveAdmissionDenied(PermissionError):
    """Fail before a provider send. Never contains credentials or approval proofs."""


def _positive(value: Any, name: str, *, zero: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < (0 if zero else 1e-12):
        raise LiveAdmissionDenied("invalid_limit:" + name)


def origin(endpoint: str) -> str:
    u = urlsplit(endpoint)
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise LiveAdmissionDenied("invalid_https_endpoint")
    # Explicit origin includes the port, including the implicit HTTPS port.
    return f"https://{u.hostname}:{u.port or 443}"


def _date(text: str) -> datetime:
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise LiveAdmissionDenied("approval_time_requires_timezone")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class LiveGateAuthorization:
    approval_id: str
    approval_scope: str
    approved_by: str
    issued_at: str
    expires_at: str
    repository_commit: str
    pilot_manifest_sha256: str
    candidate_ids: tuple[str, ...]
    checkpoint_ids: tuple[str, ...]
    permitted_actions: tuple[str, ...]
    binding_hash: str
    model_id: str
    model_version: str
    endpoint: str
    endpoint_id: str
    worker_id: str
    prompt_version: str
    generation_config_hash: str
    sdk_version: str
    smolagents_version: str
    maximum_branch_count: int
    maximum_model_requests: int
    maximum_network_requests: int
    maximum_completion_tokens: int
    maximum_prompt_tokens: int
    maximum_wall_time: float
    maximum_compute_or_cost_budget: float
    compute_budget_unit: str
    allowed_network_destinations: tuple[str, ...]
    authorization_nonce: str = field(repr=False)

    def validate(self) -> None:
        for name in ("approval_id", "approved_by", "model_id", "model_version", "endpoint_id", "worker_id",
                     "prompt_version", "sdk_version", "smolagents_version", "authorization_nonce"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise LiveAdmissionDenied("missing_approval_field:" + name)
        for name, size in (("repository_commit", 40), ("pilot_manifest_sha256", 64),
                           ("binding_hash", 64), ("generation_config_hash", 64)):
            value = getattr(self, name)
            if len(value) != size or any(c not in "0123456789abcdef" for c in value):
                raise LiveAdmissionDenied("invalid_approval_digest:" + name)
        expansion = self.approval_scope == 'GATE_EXPANSION_TASK_SOURCE_CONTINUE'
        if (type(self.candidate_ids) is not tuple or len(self.candidate_ids) != 1 or
                type(self.checkpoint_ids) is not tuple or len(self.checkpoint_ids) != (4 if expansion else 1)
                or len(set(self.checkpoint_ids)) != len(self.checkpoint_ids)):
            raise LiveAdmissionDenied("only_one_explicit_checkpoint_per_approval")
        d10c = self.approval_scope in {'GATE_D10C_SINGLE_TASK', 'GATE_D10C_PHASE'}
        actions = {"CONTINUE", "REPLAN", "EPR"} if d10c else {"CONTINUE", "REPLAN", "RETRY"}
        if (type(self.permitted_actions) is not tuple or len(set(self.permitted_actions)) != len(self.permitted_actions)
                or not set(self.permitted_actions) <= actions):
            raise LiveAdmissionDenied("invalid_action_scope")
        if self.allowed_network_destinations != (origin(self.endpoint),):
            raise LiveAdmissionDenied("network_destination_scope_mismatch")
        if urlsplit(self.endpoint).path != "/v1":
            raise LiveAdmissionDenied("endpoint_path_must_be_v1")
        for name in ("maximum_branch_count", "maximum_model_requests", "maximum_network_requests",
                     "maximum_completion_tokens", "maximum_prompt_tokens"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise LiveAdmissionDenied("invalid_integer_limit:" + name)
        for name in ("maximum_wall_time", "maximum_compute_or_cost_budget"):
            _positive(getattr(self, name), name)
        if self.compute_budget_unit != "provider_wall_seconds":
            raise LiveAdmissionDenied("unsupported_compute_budget_unit")
        if _date(self.expires_at) <= _date(self.issued_at):
            raise LiveAdmissionDenied("invalid_approval_validity")
        if d10c:
            from risk_agent_epr.live.contracts import validate_native_scope
            validate_native_scope(self)
        elif self.approval_scope == "GATE_B0_MODELS_PREFLIGHT":
            if self.permitted_actions or self.maximum_branch_count or self.maximum_model_requests or self.maximum_completion_tokens or self.maximum_prompt_tokens or self.maximum_network_requests != 1:
                raise LiveAdmissionDenied("B0_must_be_one_GET_and_no_generation")
        elif self.approval_scope in {"GATE_B1_SINGLE_CHECKPOINT", "GATE_B2_FROZEN_CHECKPOINT", "GATE_EXPANSION_TASK_SOURCE_CONTINUE"}:
            if (not self.permitted_actions or not 1 <= self.maximum_branch_count <= len(self.permitted_actions)
                    or self.maximum_model_requests < 1 or self.maximum_network_requests != self.maximum_model_requests
                    or min(self.maximum_prompt_tokens, self.maximum_completion_tokens) < 1):
                raise LiveAdmissionDenied("invalid_B1_limits")
            if expansion and (self.permitted_actions != ('CONTINUE',) or self.maximum_branch_count != 1
                    or self.maximum_model_requests != 10 or self.maximum_prompt_tokens != 50000
                    or self.maximum_completion_tokens != 10240 or self.maximum_wall_time > 900
                    or self.maximum_compute_or_cost_budget > 900):
                raise LiveAdmissionDenied('expansion_task_must_preserve_original_budget_and_action')
        else:
            raise LiveAdmissionDenied("unknown_approval_scope")

    @property
    def digest(self) -> str:
        return canonical_hash(asdict(self))


@dataclass(frozen=True)
class ApprovalEnvelope:
    authorization: LiveGateAuthorization
    proof: bytes = field(repr=False)


class OperatorApprovalVerifier(Protocol):
    """An operator provisions this dependency out of band, including its trust anchor."""

    def verify(self, envelope: ApprovalEnvelope) -> bool: ...


class UnconfiguredApprovalVerifier:
    def verify(self, envelope: ApprovalEnvelope) -> bool:
        raise LiveAdmissionDenied("BLOCKED_BY_OPERATOR_APPROVAL: trusted verifier not configured")


class NonceLedger:
    """Durable atomic single use, across controller instances and process restarts.

    The operator owns this persistent location. Deleting/replacing it is not a
    supported reset. Claims survive failed preflight and failed model requests.
    """

    def __init__(self, path: Path) -> None:
        # Development/Mock initialization only. Production uses open_operator_owned
        # and can never create or initialize a missing database.
        self.path = Path(path).absolute()
        self._no_symlinks(self.path)
        self._operator_guard = None
        self._operator_ledger_id = None
        self._journal_identity = None
        self.timeout = 5.0
        try:
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise LiveAdmissionDenied('nonce_ledger_must_be_regular_file')
                os.fchmod(fd, 0o600)
            finally:
                os.close(fd)
            db = sqlite3.connect(self.path)
            try:
                with db:
                    db.execute("CREATE TABLE IF NOT EXISTS claims (nonce TEXT PRIMARY KEY, digest TEXT NOT NULL)")
            finally:
                db.close()
            self._pin_storage()
        except Exception as exc:
            raise LiveAdmissionDenied("nonce_ledger_unavailable") from exc

    @staticmethod
    def _no_symlinks(path: Path) -> None:
        for component in (path, *path.parents):
            if component.is_symlink():
                raise LiveAdmissionDenied('nonce_ledger_symlink_forbidden')
        if not path.parent.is_dir():
            raise LiveAdmissionDenied('nonce_ledger_directory_missing')

    def _pin_storage(self) -> None:
        self._original_path = self.path
        self._file_identity = (self.path.stat().st_dev, self.path.stat().st_ino)
        self._parents = {p: (p.stat().st_dev, p.stat().st_ino) for p in self.path.parents}

    @classmethod
    def open_operator_owned(cls, path: Path, *, file_identity: tuple[int, int],
                            journal_identity: tuple[int, int], ledger_id: str,
                            storage_guard: Callable[[], None]) -> NonceLedger:
        """Existing-only production mode; pins come from independent Operator policy.

        The directory is not writable by the Agent. Operator precreates a persistent
        rollback journal so SQLite can commit without gaining unlink/create rights.
        The same claims table and atomic INSERT are reused, not a second ledger.
        """
        obj = cls.__new__(cls)
        obj.path = Path(path).absolute()
        obj._operator_guard = storage_guard
        obj._operator_ledger_id = ledger_id
        obj._journal_identity = journal_identity
        obj.timeout = 5.0
        try:
            storage_guard()
            obj._no_symlinks(obj.path)
            if (obj.path.stat().st_dev, obj.path.stat().st_ino) != file_identity:
                raise LiveAdmissionDenied('operator_nonce_file_replaced')
            obj._pin_storage()
            with obj._connect() as db:
                obj._validate_schema(db)
            return obj
        except LiveAdmissionDenied:
            raise
        except Exception as exc:
            raise LiveAdmissionDenied('operator_nonce_ledger_unavailable') from exc

    def validate_storage(self) -> None:
        self._no_symlinks(self.path)
        if self.path != self._original_path:
            raise LiveAdmissionDenied('nonce_ledger_path_changed')
        for path, identity in self._parents.items():
            st = path.stat()
            if (st.st_dev, st.st_ino) != identity:
                raise LiveAdmissionDenied('nonce_ledger_parent_replaced')
        st = self.path.stat()
        if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or
                (st.st_dev, st.st_ino) != self._file_identity or
                not os.access(self.path, os.R_OK | os.W_OK)):
            raise LiveAdmissionDenied('nonce_ledger_replaced_or_inaccessible')
        if self._operator_guard is not None:
            self._operator_guard()
            journal = Path(str(self.path) + '-journal')
            self._no_symlinks(journal)
            st = journal.stat()
            if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or
                    (st.st_dev, st.st_ino) != self._journal_identity):
                raise LiveAdmissionDenied('operator_nonce_journal_replaced')

    def _validate_schema(self, db: sqlite3.Connection) -> None:
        columns = [(r[1], r[2], r[3], r[5]) for r in db.execute('PRAGMA table_info(claims)')]
        if columns != [('nonce', 'TEXT', 0, 1), ('digest', 'TEXT', 1, 0)]:
            raise LiveAdmissionDenied('nonce_ledger_schema_corrupt')
        if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
            raise LiveAdmissionDenied('nonce_ledger_integrity_failure')
        if self._operator_ledger_id is not None:
            if db.execute('SELECT ledger_id FROM operator_ledger_identity').fetchall() != [(self._operator_ledger_id,)]:
                raise LiveAdmissionDenied('operator_nonce_generation_mismatch')
            if db.execute("SELECT name FROM sqlite_master WHERE type IN ('view','trigger')").fetchall():
                raise LiveAdmissionDenied('operator_nonce_unexpected_schema_code')

    @contextmanager
    def _connect(self):
        self.validate_storage()
        fd = os.open(self.path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
        db = None
        try:
            st = os.fstat(fd)
            if (st.st_dev, st.st_ino) != self._file_identity or os.read(fd, 16) != b'SQLite format 3\x00':
                raise LiveAdmissionDenied('nonce_ledger_header_or_identity_corrupt')
            db = sqlite3.connect('file:' + quote(str(self.path), safe='/') + '?mode=rw',
                                 uri=True, timeout=self.timeout)
            db.execute('PRAGMA trusted_schema=OFF')
            self._validate_schema(db)
            if self._operator_ledger_id is not None:
                if db.execute('PRAGMA journal_mode=PERSIST').fetchone() != ('persist',):
                    raise LiveAdmissionDenied('operator_nonce_journal_mode_mismatch')
                db.execute('PRAGMA synchronous=FULL')
            self.validate_storage()
            with db:
                yield db
            self.validate_storage()
        finally:
            if db is not None:
                db.close()
            os.close(fd)

    def claim(self, authorization: LiveGateAuthorization) -> None:
        self.claim_record(authorization.authorization_nonce, authorization.digest)

    def claim_record(self, nonce: str, digest: str) -> None:
        """Same durable claim store for a batch and its individually spent CPs."""
        if (not isinstance(nonce, str) or not nonce.strip() or not isinstance(digest, str)
                or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest)):
            raise LiveAdmissionDenied('invalid_nonce_claim_record')
        try:
            with self._connect() as db:
                db.execute("INSERT INTO claims VALUES (?, ?)", (
                    hashlib.sha256(nonce.encode()).hexdigest(), digest))
        except sqlite3.IntegrityError as exc:
            raise LiveAdmissionDenied("authorization_nonce_replayed") from exc
        except Exception as exc:
            raise LiveAdmissionDenied("nonce_claim_failed_closed") from exc


class AuthorizationSession:
    """One consumed approval; at most one independent branch per permitted action."""

    def __init__(self, envelope: ApprovalEnvelope, *, verifier: OperatorApprovalVerifier | None,
                 ledger: NonceLedger, expected: dict[str, Any],
                 maximum_total_tokens: int | None = None,
                 utc_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 clock: Callable[[], float] = time.monotonic) -> None:
        if type(envelope) is not ApprovalEnvelope or type(envelope.authorization) is not LiveGateAuthorization:
            raise LiveAdmissionDenied("explicit_operator_envelope_required")
        self.authorization = envelope.authorization
        self.authorization.validate()
        self._utc_clock, self.clock = utc_clock, clock
        self.started = clock()
        self.closed = False
        self.failed = False
        self.branches: set[str] = set()
        self.requests = self.model_requests = self.prompt_tokens = self.completion_tokens = 0
        self.compute_seconds = 0.0
        if maximum_total_tokens is not None and (type(maximum_total_tokens) is not int or maximum_total_tokens <= 0):
            raise LiveAdmissionDenied('invalid_joint_authorization_token_limit')
        self.maximum_total_tokens = maximum_total_tokens
        self._parent_check = None
        self._parent_abort = None
        if self.authorization.approval_scope in {'GATE_D10C_SINGLE_TASK', 'GATE_D10C_PHASE'}:
            from risk_agent_epr.live.admission import D10CSessionVerifier
            if type(verifier) is not D10CSessionVerifier:
                raise LiveAdmissionDenied('D10C_consumed_parent_verifier_required')
            self._parent_check = verifier.assert_current
            self._parent_abort = verifier.parent.abort
        if self.authorization.approval_scope == 'GATE_B2_FROZEN_CHECKPOINT':
            from .frozen_batch_admission import BatchCheckpointVerifier
            if type(verifier) is not BatchCheckpointVerifier:
                raise LiveAdmissionDenied('B2_consumed_parent_verifier_required')
            self._parent_check = verifier.assert_current
            self._parent_abort = verifier.batch.abort
        if self.authorization.approval_scope == 'GATE_EXPANSION_TASK_SOURCE_CONTINUE':
            from risk_agent.collection.exploratory_admission import ExpansionTaskVerifier
            if type(verifier) is not ExpansionTaskVerifier:
                raise LiveAdmissionDenied('expansion_consumed_parent_verifier_required')
            self._parent_check = verifier.assert_current
            self._parent_abort = verifier.batch.abort
        self.lock = threading.RLock()
        self._digest = self.authorization.digest
        try:
            if (verifier or UnconfiguredApprovalVerifier()).verify(envelope) is not True:
                raise LiveAdmissionDenied("operator_approval_proof_rejected")
            # No inferred or wildcard expectations. The admission caller must bind
            # every supplied immutable expectation, in addition to the signed scope.
            for key, value in expected.items():
                if getattr(self.authorization, key, object()) != value:
                    raise LiveAdmissionDenied("authorization_binding_mismatch:" + key)
            if not {"repository_commit", "pilot_manifest_sha256", "candidate_ids", "checkpoint_ids",
                    "binding_hash", "model_id", "model_version", "endpoint", "endpoint_id", "worker_id",
                    "prompt_version", "generation_config_hash", "sdk_version", "smolagents_version"} <= expected.keys():
                raise LiveAdmissionDenied("incomplete_admission_expectations")
            self.check()
            ledger.claim(self.authorization)
        except LiveAdmissionDenied:
            raise
        except Exception as exc:
            raise LiveAdmissionDenied("authorization_verification_failed_closed") from exc

    def check(self) -> None:
        if self._parent_check is not None:
            try:self._parent_check()
            except BaseException:
                self.abort()
                raise
        a = self.authorization
        if self.closed or self.failed or a.digest != self._digest:
            raise LiveAdmissionDenied("authorization_session_closed_or_changed")
        now = self._utc_clock()
        if now.tzinfo is None or not _date(a.issued_at) <= now < _date(a.expires_at):
            if self._parent_abort is not None:self.abort()
            raise LiveAdmissionDenied("approval_expired_or_not_yet_valid")
        if self.clock() - self.started >= a.maximum_wall_time:
            self.abort()
            raise LiveAdmissionDenied("authorization_wall_budget_exhausted")

    def begin_branch(self, candidate_id: str, checkpoint_id: str, action: str) -> None:
        with self.lock:
            self.check()
            a = self.authorization
            if (a.approval_scope not in {"GATE_B1_SINGLE_CHECKPOINT", "GATE_B2_FROZEN_CHECKPOINT", "GATE_EXPANSION_TASK_SOURCE_CONTINUE", "GATE_D10C_PHASE"} or candidate_id not in a.candidate_ids
                    or checkpoint_id not in a.checkpoint_ids or action not in a.permitted_actions):
                if self._parent_abort is not None:self.abort()
                raise LiveAdmissionDenied("branch_outside_authorization_scope")
            if a.approval_scope == 'GATE_EXPANSION_TASK_SOURCE_CONTINUE' and checkpoint_id != a.checkpoint_ids[0]:
                self.abort()
                raise LiveAdmissionDenied('only_primary_checkpoint_has_independent_continue')
            if action in self.branches or len(self.branches) >= a.maximum_branch_count:
                if self._parent_abort is not None:self.abort()
                raise LiveAdmissionDenied("branch_replay_or_branch_budget")
            if (a.approval_scope == 'GATE_B2_FROZEN_CHECKPOINT'
                    and action != a.permitted_actions[len(self.branches)]):
                self.abort()
                raise LiveAdmissionDenied('B2_branch_order_or_replay_rejected')
            self.branches.add(action)

    def reserve_request(self, *, prompt: int, completion: int, timeout: float, model: bool) -> dict:
        with self.lock:
            self.check()
            for value in (prompt, completion):
                if type(value) is not int or value < 0:
                    raise LiveAdmissionDenied("invalid_token_reservation")
            _positive(timeout, "request_timeout")
            a = self.authorization
            # Time advances between computing a caller's remaining deadline and
            # this atomic reservation. Clamp to the current wall allowance.
            remaining = a.maximum_wall_time - (self.clock() - self.started)
            timeout = min(timeout, remaining)
            _positive(timeout, "remaining_request_timeout")
            if (self.requests + 1 > a.maximum_network_requests or
                    (self.maximum_total_tokens is not None and self.prompt_tokens+self.completion_tokens+prompt+completion > self.maximum_total_tokens) or
                    self.model_requests + int(model) > a.maximum_model_requests or
                    self.prompt_tokens + prompt > a.maximum_prompt_tokens or
                    self.completion_tokens + completion > a.maximum_completion_tokens or
                    self.compute_seconds + timeout > a.maximum_compute_or_cost_budget):
                if self._parent_abort is not None:self.abort()
                raise LiveAdmissionDenied("authorization_request_or_token_or_compute_budget_exhausted")
            self.requests += 1
            self.model_requests += int(model)
            self.prompt_tokens += prompt
            self.completion_tokens += completion
            self.compute_seconds += timeout
            return {"prompt": prompt, "completion": completion, "timeout": timeout, "settled": False}

    def settle(self, reservation: dict, *, prompt: int, completion: int, elapsed: float) -> None:
        with self.lock:
            if (reservation["settled"] or type(prompt) is not int or type(completion) is not int
                    or min(prompt, completion) < 0 or prompt > reservation["prompt"]
                    or completion > reservation["completion"] or not math.isfinite(elapsed)
                    or elapsed < 0 or elapsed > reservation["timeout"]):
                self.abort()
                raise LiveAdmissionDenied("provider_usage_or_time_exceeds_reservation")
            reservation["settled"] = True
            self.prompt_tokens -= reservation["prompt"] - prompt
            self.completion_tokens -= reservation["completion"] - completion
            self.compute_seconds -= reservation["timeout"] - elapsed
            self.check()

    def abort(self) -> None:
        # Unknown response/usage retains worst-case reservation and stops all branches.
        self.failed = True
        if self._parent_abort is not None:self._parent_abort()

    def close(self) -> None:
        self.closed = True

    def receipt(self) -> dict:
        return {"approval_id": self.authorization.approval_id, "authorization_digest": self._digest,
                "branches": sorted(self.branches), "network_requests": self.requests,
                "model_requests": self.model_requests, "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens, "provider_wall_seconds": self.compute_seconds,
                "closed": self.closed, "failed": self.failed}
