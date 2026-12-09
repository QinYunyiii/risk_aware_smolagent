"""Static scope checks for the NEXT user grant; does not claim a nonce or send."""
import hashlib
import json


def validate_approval_bindings(*, manifest_bytes: bytes, approval: dict, actual_head: str) -> dict:
    manifest = json.loads(manifest_bytes)
    if manifest["status"] != "PROPOSED_NOT_APPROVED_NOT_EXECUTABLE" or manifest["approval_received"]:
        raise PermissionError("proposal_must_not_self_approve")
    expected = dict(final_head=actual_head, manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
        code_freeze_commit=manifest["code_freeze_commit"], task_id=manifest["task"]["task_id"],
        run_id=manifest["run_id"], worker_id=manifest["model"]["worker_id"], actions=manifest["actions"],
        task_spec_hash=manifest["task"]["task_spec_hash"], budget=manifest["budget"])
    if any(approval.get(k) != v for k, v in expected.items()):
        raise PermissionError("single_task_approval_scope_or_final_HEAD_mismatch")
    if not approval.get("reference", "").startswith("USER_CONFIRMED_P2_D10C_SINGLE_TASK"):
        raise PermissionError("new_explicit_user_approval_reference_required")
    if not approval.get("nonce") or not approval.get("trusted_user_confirmation_receipt"):
        raise PermissionError("trusted_confirmation_and_new_nonce_required")
    return dict(static_scope_match=True, live_execution_authorized_by_this_function=False,
        requires_existing_trusted_parent_and_durable_nonce_claim=True,
        requires_fresh_identity_TLS_and_time_v2_evidence=True, research_dataset_eligible=False)
