"""Trusted local project delegation for new, bounded, preregistered pilots."""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import re

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.user_confirmed_admission import _check_file
from .c6_offline import read
from .contracts import require, sha, timed_pilot
from .pilot import batch_limits, checked_size

MODE = "DELEGATED_LOCAL_PROJECT_NOT_INDEPENDENTLY_SIGNED"
SOURCE = "local_project_delegation"
POLICY = Path("runs/phase2_pilot_delegation/worker0.json")
MAX_TASKS = 24
# D13-C controls, excluding the roster, execution IDs and release commit.
CONTROLS = ("budget", "model", "identity_requirements", "connection_limits", "renderer_limits",
            "inference_policy", "preconnect_clock", "evaluator_only_fault", "execution_order",
            "source_eligibility", "checkpoint", "proposed_grant_validity_seconds", "actions",
            "stop_conditions", "preflight", "batch_stop", "prompt_hash", "verifier", "candidate_schema_base_hash")
CONTROLS_SHA256 = "3ba19f1ae6b1bba2b04d87194ec263cd8ee308692d1bb1d8a24d16707efdf88b"


def policy_record(root: Path, instruction_sha256: str) -> dict:
    """Describe the local consent scope. Never create a policy during registration or execution."""
    require(isinstance(instruction_sha256, str) and bool(re.fullmatch(r"[0-9a-f]{64}", instruction_sha256)),
            "delegation_instruction")
    return dict(schema="pilot_delegation_v1", mode=MODE, project=canonical_hash(str(root.resolve())),
                uid=os.getuid(), instruction_sha256=instruction_sha256, controls_sha256=CONTROLS_SHA256,
                max_tasks=MAX_TASKS, worker_id="worker-0", model_id="Qwen/Qwen3-8B",
                engineering_only=True, automatic_retries=0, service_changes=False)


def active_policy(root: Path) -> str:
    path = root / POLICY
    require(path.is_file(), "delegation_absent_or_revoked")
    _check_file(path.parent, directory=True)
    _check_file(path)
    value = read(path)
    require(isinstance(value, dict) and
            canonical_hash(value) == canonical_hash(policy_record(root, value.get("instruction_sha256", ""))),
            "delegation_scope")
    return canonical_hash(value)


def for_registration(root: Path, protocol) -> str | None:
    """No enrollment on other machines. A broken local marker cannot silently opt in."""
    if not timed_pilot(protocol) or not os.path.lexists(root / POLICY):
        return None
    require(not os.path.lexists(root / protocol.manifest) and not os.path.lexists(root / protocol.acceptance),
            "delegation_new_registration_required")
    return active_policy(root)


def bind(batch: dict, protocol, policy_sha256: str) -> None:
    require(timed_pilot(protocol) and batch["stage"] == protocol.stage and
            isinstance(policy_sha256, str) and bool(re.fullmatch(r"[0-9a-f]{64}", policy_sha256)), "delegation_protocol")
    size = checked_size(batch)
    ids = {r["task"]["task_id"] for r in batch["roster"]}
    require(0 < size <= MAX_TASKS and len(ids) == size and ids.isdisjoint(batch["excluded_historical_task_ids"])
            and canonical_hash(batch["batch_limits"]) == canonical_hash(batch_limits(size))
            and batch["research_dataset_eligible"] is False and batch["approval_received"] is False
            and all(r["task"]["split"] == "train" for r in batch["roster"])
            and canonical_hash({k: batch[k] for k in CONTROLS}) == CONTROLS_SHA256, "delegation_controls")
    batch["trusted_confirmation"] = dict(mode=MODE, source=SOURCE, json_or_cli_flag_alone_sufficient=False,
                                         real_witness_issued_this_stage=False)
    batch["final_review_head_binding"] = "Bind the exact local delivery HEAD at issue and recheck before nonce claim"
    batch["entry"].update(confirmation_scope=SOURCE, actual_TTY_confirmation_required=False,
                          delegation_sha256=policy_sha256)


def validate_live_policy(root: Path, batch: dict, protocol, manifest_sha: str) -> str:
    digest = active_policy(root)
    copy = {**batch, "entry": dict(batch["entry"])}
    bind(copy, protocol, digest)
    require(canonical_hash(copy) == canonical_hash(batch) and batch["entry"]["actual_TTY_confirmation_required"] is False
            and batch["entry"]["scope_overrides"] is False, "delegation_binding")
    require(sha(root / protocol.manifest) == manifest_sha
            and canonical_hash(read(root / protocol.manifest)) == canonical_hash(batch), "delegation_manifest")
    return digest


def event_hash(batch: dict, head: str, manifest_sha: str, reference: str, issued: str, expires: str) -> str:
    lifetime = (datetime.fromisoformat(expires) - datetime.fromisoformat(issued)).total_seconds()
    require(lifetime == batch["proposed_grant_validity_seconds"] == 18000, "delegation_lifetime")
    return canonical_hash(dict(source=SOURCE, policy_sha256=batch["entry"]["delegation_sha256"],
                               stage=batch["stage"], batch_id=batch["batch_id"], head=head,
                               manifest_sha256=manifest_sha, reference=reference, issued_at=issued, expires_at=expires))
