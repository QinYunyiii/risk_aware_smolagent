"""Trusted local project delegation for new, bounded, preregistered pilots."""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import re

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.user_confirmed_admission import _check_file
from .c6_offline import read
from .contracts import D14, D15, D17, D18, D19, require, sha, timed_pilot
from .pilot import batch_limits, checked_size

MODE = "DELEGATED_LOCAL_PROJECT_NOT_INDEPENDENTLY_SIGNED"
SOURCE = "local_project_delegation"
POLICY = Path("runs/phase2_pilot_delegation/worker0.json")
MAX_TASKS = 24
D14_POLICY = POLICY.with_name("d14.json")
D15_POLICY = POLICY.with_name("d15.json")
D18_POLICY = POLICY.with_name("d18.json")
D18_CONTROLS_SHA256 = "913a4f63bf8f2d4f0227b165dc2c4bba801d84937f34864c965bf9b2f06fe277"
D17_POLICY = POLICY.with_name("d17.json")
D17_CONTROLS_SHA256 = "3ac86461309e82fa81823876826fa9d3ac56da5b13b0332d30e40619569b8e7c"
D15_CONTROLS_SHA256 = "bc69416e1ab4a45e4dc9d6ffddc16b8fa02f84cf6a83a642501c507976b0b6f2"
# The approved D14 schedule and tool response rules replace just two D13-C controls.
D14_CONTROLS_SHA256 = "c396bd46d246d6a9c2b560d96c2bac4e65547b7728ba7c67a8d2e042ff4fe7b8"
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


def d14_record(root: Path, parent: str, instruction_sha256: str) -> dict:
    from .d14 import INPUTS_SHA
    return {**policy_record(root, instruction_sha256), "schema": "pilot_delegation_d14_v1",
            "stage": D14.stage, "parent_policy_sha256": parent, "input_index_sha256": INPUTS_SHA,
            "controls_sha256": D14_CONTROLS_SHA256, "tasks": 24, "batches": 1}


def d15_record(root: Path, parent: str, instruction_sha256: str) -> dict:
    from .d15 import INPUTS_SHA
    return {**policy_record(root, instruction_sha256), "schema": "pilot_delegation_d15_v1",
            "stage": D15.stage, "parent_policy_sha256": parent, "input_index_sha256": INPUTS_SHA,
            "controls_sha256": D15_CONTROLS_SHA256, "tasks": 24, "batches": 1}


def d17_record(root: Path, parent: str, instruction_sha256: str) -> dict:
    from .d15 import D17_INPUTS_SHA
    from .d17 import request_contract
    return {**policy_record(root, instruction_sha256), "schema": "pilot_delegation_d17_v1",
            "stage": D17.stage, "parent_policy_sha256": parent, "input_index_sha256": D17_INPUTS_SHA,
            "controls_sha256": D17_CONTROLS_SHA256, "tasks": 24, "batches": 1,
            "epr_request_contract": request_contract()}


def d18_record(root: Path, parent: str, instruction_sha256: str) -> dict:
    from .d15 import D18_INPUTS_SHA
    from .d17 import request_contract
    return {**policy_record(root, instruction_sha256), "schema": "pilot_delegation_d18_v1",
            "stage": D18.stage, "parent_policy_sha256": parent, "input_index_sha256": D18_INPUTS_SHA,
            "controls_sha256": D18_CONTROLS_SHA256, "tasks": 24, "batches": 1,
            "epr_request_contract": request_contract(D18)}


D19_POLICY = POLICY.with_name("d19.json")
D19_CONTROLS_SHA256 = "2c61942c30054b5849f069dad8d8cb8d75536f413f688c32ee4fdf52bb0050e7"


def d19_record(root: Path, parent: str, instruction_sha256: str) -> dict:
    from .d19_roster import contract
    return {**policy_record(root,instruction_sha256),"schema":"pilot_delegation_d19_v1",
            "stage":D19.stage,"parent_policy_sha256":parent,"controls_sha256":D19_CONTROLS_SHA256,
            "protocol":contract(root),"tasks":24,"batches":1}


def active_policy(root: Path, stage: str | None = None) -> str:
    path = root / POLICY
    require(path.is_file(), "delegation_absent_or_revoked")
    _check_file(path.parent, directory=True)
    _check_file(path)
    value = read(path)
    require(isinstance(value, dict) and
            canonical_hash(value) == canonical_hash(policy_record(root, value.get("instruction_sha256", ""))),
            "delegation_scope")
    scoped_stages = {D14.stage: (D14, D14_POLICY, d14_record), D15.stage: (D15, D15_POLICY, d15_record),
                     D17.stage: (D17, D17_POLICY, d17_record), D18.stage: (D18, D18_POLICY, d18_record),
                     D19.stage: (D19, D19_POLICY, d19_record)}
    if stage in scoped_stages:
        protocol, path, record = scoped_stages[stage]
        extra = root / path
        require(extra.is_file(), f"delegation_{protocol.namespace}_absent_or_revoked")
        _check_file(extra)
        scoped = read(extra)
        require(isinstance(scoped, dict) and canonical_hash(scoped) == canonical_hash(
            record(root, canonical_hash(value), scoped.get("instruction_sha256", ""))), f"delegation_{protocol.namespace}_scope")
        return canonical_hash(scoped)
    return canonical_hash(value)


def for_registration(root: Path, protocol) -> str | None:
    """No enrollment on other machines. A broken local marker cannot silently opt in."""
    if not timed_pilot(protocol) or not os.path.lexists(root / POLICY):
        return None
    require(not os.path.lexists(root / protocol.manifest) and not os.path.lexists(root / protocol.acceptance),
            "delegation_new_registration_required")
    return active_policy(root, protocol.stage)


def bind(batch: dict, protocol, policy_sha256: str) -> None:
    require(timed_pilot(protocol) and batch["stage"] == protocol.stage and
            isinstance(policy_sha256, str) and bool(re.fullmatch(r"[0-9a-f]{64}", policy_sha256)), "delegation_protocol")
    size = checked_size(batch)
    approved = {D14: D14_CONTROLS_SHA256, D15: D15_CONTROLS_SHA256,
                D17: D17_CONTROLS_SHA256, D18: D18_CONTROLS_SHA256}.get(protocol, CONTROLS_SHA256)
    if protocol in (D17, D18):
        from .d17 import request_contract
        contract = request_contract(protocol)
        require(batch.get("epr_request_contract") == contract
                and all(r["prompt_hashes"]["epr_candidate"] == contract["planning_sha256"]
                        and r["prompt_hashes"]["epr_final_answer"] == contract["final_sha256"]
                        for r in batch["roster"]), "d17_delegated_prompts")
    maximum = batch_limits(size)
    actual = canonical_hash({k:batch[k] for k in CONTROLS})
    if protocol is D19:
        from .d19_roster import controls, limits
        maximum,actual,approved = limits(), controls(batch), D19_CONTROLS_SHA256
    ids = {r["task"]["task_id"] for r in batch["roster"]}
    require(0 < size <= MAX_TASKS and len(ids) == size and ids.isdisjoint(batch["excluded_historical_task_ids"])
            and canonical_hash(batch["batch_limits"]) == canonical_hash(maximum)
            and batch["research_dataset_eligible"] is False and batch["approval_received"] is False
            and all(r["task"]["split"] == "train" for r in batch["roster"])
            and actual == approved, "delegation_controls")
    batch["trusted_confirmation"] = dict(mode=MODE, source=SOURCE, json_or_cli_flag_alone_sufficient=False,
                                         real_witness_issued_this_stage=False)
    batch["final_review_head_binding"] = "Bind the exact local delivery HEAD at issue and recheck before nonce claim"
    batch["entry"].update(confirmation_scope=SOURCE, actual_TTY_confirmation_required=False,
                          delegation_sha256=policy_sha256)


def validate_live_policy(root: Path, batch: dict, protocol, manifest_sha: str) -> str:
    digest = active_policy(root, protocol.stage)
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
