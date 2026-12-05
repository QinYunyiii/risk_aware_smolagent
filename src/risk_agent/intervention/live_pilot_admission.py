"""Future live entry reusing the original paired execution engine, not a new Agent."""
from __future__ import annotations

from pathlib import Path
from dataclasses import dataclass
from datetime import datetime,timezone
import hashlib
import threading
from weakref import WeakKeyDictionary

from .live_gate_authorization import (ApprovalEnvelope, AuthorizationSession, NonceLedger,
                                     OperatorApprovalVerifier, LiveAdmissionDenied)
from .live_preflight import admission_expectations, require_clean_worktree
from .live_production_adapter import LiveProductionAdapter
from .model_backed_schema import Action, InputContractViolation


@dataclass
class _B1Seal:
    verifier: object
    ledger: NonceLedger
    digest: str
    server_digest: str
    joint_limit: int
    branch_index: int=0
    action_order: tuple[str, ...]=('CONTINUE','REPLAN','RETRY')


_B1_SESSIONS=WeakKeyDictionary()
_B1_LOCK=threading.RLock()


def open_b1_operator_session(*,root:Path,binding,settings,envelope:ApprovalEnvelope,
                             b0_attestation:bytes,server_attestation:bytes)->AuthorizationSession:
    from .trusted_operator_verifier import TrustedB1OperatorApprovalVerifier
    from .server_identity_attestation import (TrustedServerIdentityVerifier,decode_server_evidence,
                                               validate_b0_result_attestation)
    from .live_preflight import verify_server_identity,tls_metadata,configuration_identity
    from .operator_trust_store import strict_json
    require_clean_worktree(root)
    expected=admission_expectations(root,binding,settings);now=datetime.now(timezone.utc)
    validate_b0_result_attestation(b0_attestation,expected,now)
    evidence=decode_server_evidence(server_attestation)
    verifier=TrustedServerIdentityVerifier(root,settings,expected['worker_id'])
    tls,_=tls_metadata(settings)
    verify_server_identity(evidence,verifier,configuration_identity(settings,expected['worker_id']),tls['ca_sha256'],now)
    from .live_gate_authorization import _date
    if not 0<=(now-_date(evidence.observed_at)).total_seconds()<=600:
        raise LiveAdmissionDenied('B1_requires_fresh_server_identity')
    proof=strict_json(envelope.proof)
    prerequisites=proof.get('b1_prerequisites',{})
    if (prerequisites.get('b0_receipt_sha256')!=hashlib.sha256(b0_attestation).hexdigest()
            or prerequisites.get('server_attestation_sha256')!=hashlib.sha256(server_attestation).hexdigest()):
        raise LiveAdmissionDenied('B1_signed_evidence_digest_mismatch')
    trusted=TrustedB1OperatorApprovalVerifier.from_operator_config(root=root,binding=binding,settings=settings,prerequisites=prerequisites)
    if type(trusted) is not TrustedB1OperatorApprovalVerifier:raise LiveAdmissionDenied('B1_test_verifier_rejected')
    trusted.verify(envelope);ledger=trusted.open_ledger()
    session=AuthorizationSession(envelope,verifier=trusted,ledger=ledger,expected=expected,
        maximum_total_tokens=prerequisites['maximum_total_tokens'])
    with _B1_LOCK:_B1_SESSIONS[session]=_B1Seal(trusted,ledger,envelope.authorization.digest,
        hashlib.sha256(server_attestation).hexdigest(),prerequisites['maximum_total_tokens'])
    return session


def require_b1_production_session(session,evidence,server_verifier,*,claim_action=None)->None:
    from .trusted_operator_verifier import TrustedB1OperatorApprovalVerifier
    from .server_identity_attestation import TrustedServerIdentityVerifier
    from .user_confirmed_admission import UserConfirmedApprovalVerifier, UserReviewedSSHIdentityVerifier
    from .frozen_batch_admission import BatchCheckpointVerifier
    with _B1_LOCK:
        seal=_B1_SESSIONS.get(session)
        if (seal is None or (type(seal.verifier), type(server_verifier)) not in (
                (TrustedB1OperatorApprovalVerifier, TrustedServerIdentityVerifier),
                (UserConfirmedApprovalVerifier, UserReviewedSSHIdentityVerifier),
                (BatchCheckpointVerifier, UserReviewedSSHIdentityVerifier))):
            raise LiveAdmissionDenied('trusted_B1_production_admission_required')
        session.check();seal.verifier.assert_current();seal.ledger.validate_storage()
        if (type(seal.verifier) is BatchCheckpointVerifier
                and server_verifier.allow_unknown_vllm_version is not seal.verifier.batch.allows_unknown_engineering):
            raise LiveAdmissionDenied('B2_runtime_identity_policy_differs_from_sealed_parent')
        if (session.authorization.digest!=seal.digest or session.maximum_total_tokens!=seal.joint_limit
                or hashlib.sha256(evidence.proof).hexdigest()!=seal.server_digest):
            raise LiveAdmissionDenied('B1_admission_state_changed')
        if claim_action is not None:
            order=seal.action_order
            if seal.branch_index>=len(order) or claim_action!=order[seal.branch_index]:
                raise LiveAdmissionDenied('B1_branch_order_or_replay_rejected')
            seal.branch_index+=1


def _register_frozen_batch_session(session, verifier, ledger, evidence, action_order) -> None:
    """Only a consumed-parent CP factory may seal the unchanged live adapter."""
    from .frozen_batch_admission import BatchCheckpointVerifier, CP_SCOPE
    if type(verifier) is not BatchCheckpointVerifier or session.authorization.approval_scope != CP_SCOPE:
        raise LiveAdmissionDenied('B2_parent_factory_required')
    verifier.assert_current()
    if (verifier.batch.active.get('session') is not session
            or tuple(session.authorization.permitted_actions) != action_order):
        raise LiveAdmissionDenied('B2_unregistered_child_or_action_set')
    with _B1_LOCK:
        _B1_SESSIONS[session]=_B1Seal(verifier,ledger,session.authorization.digest,
            hashlib.sha256(evidence.proof).hexdigest(),session.maximum_total_tokens,action_order=action_order)


def open_b1_user_session(*, root: Path, binding, settings, envelope: ApprovalEnvelope,
                         approval_reference: str, b0_receipt: bytes, server_evidence: bytes) -> AuthorizationSession:
    from .user_confirmed_admission import open_user_session, validate_user_b1_prerequisites
    if envelope.authorization.approval_scope != 'GATE_B1_SINGLE_CHECKPOINT':
        raise LiveAdmissionDenied('separate_B1_user_confirmation_required')
    validate_user_b1_prerequisites(root=root, binding=binding, settings=settings, envelope=envelope,
        b0_receipt=b0_receipt, server_evidence=server_evidence)
    session, verifier, ledger = open_user_session(root=root, binding=binding, settings=settings,
        envelope=envelope, approval_reference=approval_reference)
    with _B1_LOCK:
        _B1_SESSIONS[session] = _B1Seal(verifier, ledger, envelope.authorization.digest,
            hashlib.sha256(server_evidence).hexdigest(), session.maximum_total_tokens)
    return session


def open_live_session(*, root: Path, binding, settings, envelope: ApprovalEnvelope,
                      ledger: NonceLedger, verifier: OperatorApprovalVerifier | None = None) -> AuthorizationSession:
    if envelope.authorization.approval_scope == 'GATE_B0_MODELS_PREFLIGHT':
        raise LiveAdmissionDenied('B0_requires_open_b0_operator_session_not_injected_verifier_or_ledger')
    require_clean_worktree(root)
    return AuthorizationSession(envelope, verifier=verifier, ledger=ledger,
                                expected=admission_expectations(root, binding, settings))


def run_live_branch(runner, binding, action: Action, adapter: LiveProductionAdapter) -> dict:
    """No CLI invokes this. Real use still requires external trust and separate approval."""
    if type(adapter) is not LiveProductionAdapter or adapter.action != Action(action).value:
        raise LiveAdmissionDenied("explicit_live_action_adapter_required")
    if runner.replan_prompt != runner._frozen_replan_prompt:
        raise InputContractViolation("replan_prompt_differs_from_frozen_proposal")
    adapter.validate_binding(binding, runner.root)
    # Mock-only injected regression does not claim to execute an approved live
    # run. The actual live entry requires a clean reviewed commit again here.
    if adapter.identity()["transport_mode"] == "LiveHTTPTransport":
        require_clean_worktree(runner.root)
    resources = adapter.acquire()
    try:
        result = runner._run_checkpoint_engine(binding.checkpoint, action, resources.model,
                                               resources=resources, binding=binding, adapter=adapter)
        if result["resource_release"]["cleanup_errors"] or result["status"] == "INFRASTRUCTURE_CENSORING":
            adapter.session.abort()
        return result
    except BaseException:
        adapter.session.abort()
        raise
    finally:
        resources.close()
