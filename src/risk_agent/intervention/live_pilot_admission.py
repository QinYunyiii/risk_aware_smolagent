"""Future live entry reusing the original paired execution engine, not a new Agent."""
from __future__ import annotations

from pathlib import Path

from .live_gate_authorization import (ApprovalEnvelope, AuthorizationSession, NonceLedger,
                                     OperatorApprovalVerifier, LiveAdmissionDenied)
from .live_preflight import admission_expectations, require_clean_worktree
from .live_production_adapter import LiveProductionAdapter
from .model_backed_schema import Action, InputContractViolation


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
