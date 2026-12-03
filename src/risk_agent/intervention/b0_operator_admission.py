"""Production-only B0 admission. No injectable verifier, key, policy path or ledger."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import threading
from weakref import WeakKeyDictionary

from .live_gate_authorization import ApprovalEnvelope, AuthorizationSession, LiveAdmissionDenied, NonceLedger
from .live_preflight import admission_expectations, require_clean_worktree
from .trusted_operator_verifier import TrustedOperatorApprovalVerifier


@dataclass
class _ProductionSeal:
    verifier: object
    ledger: NonceLedger
    authorization_digest: str
    send_claimed: bool = False


_SESSIONS: WeakKeyDictionary = WeakKeyDictionary()
_LOCK = threading.Lock()


def open_b0_operator_session(*, root: Path, binding, settings, envelope: ApprovalEnvelope) -> AuthorizationSession:
    require_clean_worktree(root)
    verifier = TrustedOperatorApprovalVerifier.from_operator_config(root=root, binding=binding, settings=settings)
    if type(verifier) is not TrustedOperatorApprovalVerifier:
        raise LiveAdmissionDenied('test_verifier_not_allowed_in_production_B0')
    verifier.verify(envelope)
    ledger = verifier.open_ledger()
    session = AuthorizationSession(envelope, verifier=verifier, ledger=ledger,
                                   expected=admission_expectations(root, binding, settings))
    with _LOCK:
        _SESSIONS[session] = _ProductionSeal(verifier, ledger, session.authorization.digest)
    return session


def consume_b0_send_permit(session: AuthorizationSession) -> None:
    """Must precede real HTTPTransport creation, once only even after an I/O error."""
    with _LOCK:
        from .user_confirmed_admission import UserConfirmedApprovalVerifier
        seal = _SESSIONS.get(session)
        if seal is None or seal.send_claimed or type(seal.verifier) not in (TrustedOperatorApprovalVerifier, UserConfirmedApprovalVerifier):
            raise LiveAdmissionDenied('trusted_operator_B0_production_admission_required')
        session.check()
        seal.verifier.assert_current()
        seal.ledger.validate_storage()
        if seal.authorization_digest != session.authorization.digest:
            raise LiveAdmissionDenied('production_B0_authorization_changed')
        seal.send_claimed = True


def open_b0_user_session(*, root: Path, binding, settings, envelope: ApprovalEnvelope,
                         approval_reference: str) -> AuthorizationSession:
    """Explicit single-user path; does not pretend to have an Operator signature."""
    from .user_confirmed_admission import open_user_session
    if envelope.authorization.approval_scope != 'GATE_B0_MODELS_PREFLIGHT':
        raise LiveAdmissionDenied('separate_B0_user_confirmation_required')
    session, verifier, ledger = open_user_session(root=root, binding=binding, settings=settings,
        envelope=envelope, approval_reference=approval_reference)
    with _LOCK:
        _SESSIONS[session] = _ProductionSeal(verifier, ledger, session.authorization.digest)
    return session
