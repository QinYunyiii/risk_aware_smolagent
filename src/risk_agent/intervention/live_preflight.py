"""Offline readiness and a separately authorized one-GET B0 boundary.

Local declarations, historical deployment observations and fresh server identity
evidence are three different things. A models-list response attests only its model
IDs, never a weight revision, physical GPU or Worker ownership.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import time
from typing import Any, Protocol

import httpx2
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from .live_gate_authorization import AuthorizationSession, LiveAdmissionDenied, origin
from .train_task_binding import PILOT_PATH, PILOT_SHA, BoundTask, load_pilot_bindings


def git_head(root: Path) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True,
                          text=True, capture_output=True).stdout.strip()


def require_clean_worktree(root: Path) -> None:
    p = subprocess.run(["git", "status", "--porcelain"], cwd=root, check=True,
                       text=True, capture_output=True)
    if p.stdout.strip():
        raise LiveAdmissionDenied("live_execution_requires_reviewed_clean_commit")


def configuration_identity(settings: RemoteModelSettings, worker_id: str) -> dict:
    worker = next(w for w in settings.workers if w.worker_id == worker_id)
    generation = {"seed": settings.inference["seed"], "temperature": settings.inference["temperature"],
                  "max_tokens": settings.inference["max_tokens"],
                  "extra_body": {"chat_template_kwargs": settings.inference["chat_template_kwargs"]}}
    return {"model_id": settings.model_id, "model_version": settings.model_version,
            "endpoint": worker.base_url, "worker_id": worker_id,
            "endpoint_id": canonical_hash({"worker_id": worker_id, "endpoint": worker.base_url}),
            "prompt_version": settings.prompt_version, "generation_config": generation,
            "generation_config_hash": canonical_hash(generation),
            "sdk_version": version("openai"), "smolagents_version": version("smolagents")}


def tls_metadata(settings: RemoteModelSettings) -> tuple[dict, ssl.SSLContext]:
    ca = settings.resolve_ca_bundle()
    if not ca.is_file() or not os.access(ca, os.R_OK):
        raise LiveAdmissionDenied("CA_bundle_not_readable")
    context = ssl.create_default_context(cafile=str(ca))
    if context.verify_mode != ssl.CERT_REQUIRED or context.check_hostname is not True:
        raise LiveAdmissionDenied("TLS_verification_disabled")
    # Readability only: never return the credential or certificate contents.
    key_readable = bool(settings.resolve_api_key())
    return {"ca_readable": True, "ca_sha256": hashlib.sha256(ca.read_bytes()).hexdigest(),
            "certificate_verification": True, "hostname_verification": True,
            "api_key_readable": key_readable, "trust_env": False}, context


@dataclass(frozen=True)
class ServerIdentityEvidence:
    identity: dict[str, Any]
    ca_sha256: str
    peer_certificate_sha256: str
    model_weights_sha256: str
    worker_process_identity_sha256: str
    context_window: int
    observed_at: str
    expires_at: str
    evidence_source: str
    proof: bytes = field(repr=False)


class ServerIdentityVerifier(Protocol):
    """Trusted independent server evidence verification; not a YAML assertion."""

    def verify(self, evidence: ServerIdentityEvidence) -> bool: ...


def verify_server_identity(evidence: ServerIdentityEvidence, verifier: ServerIdentityVerifier | None,
                           expected: dict, ca_hash: str, now: datetime) -> None:
    try:
        if type(evidence) is not ServerIdentityEvidence or verifier is None or verifier.verify(evidence) is not True:
            raise LiveAdmissionDenied("BLOCKED_SERVER_IDENTITY_EVIDENCE_REQUIRED")
        if evidence.identity != expected or evidence.ca_sha256 != ca_hash:
            raise LiveAdmissionDenied("server_identity_or_CA_mismatch")
        for value in (evidence.model_weights_sha256, evidence.worker_process_identity_sha256,
                      evidence.peer_certificate_sha256):
            if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
                raise LiveAdmissionDenied("incomplete_server_identity_evidence")
        if type(evidence.context_window) is not int or evidence.context_window != 8192:
            raise LiveAdmissionDenied("server_context_window_not_frozen_8192")
        start = datetime.fromisoformat(evidence.observed_at)
        end = datetime.fromisoformat(evidence.expires_at)
        if start.tzinfo is None or end.tzinfo is None or not start <= now < end or not evidence.evidence_source:
            raise LiveAdmissionDenied("server_identity_evidence_stale_or_incomplete")
    except LiveAdmissionDenied:
        raise
    except Exception as exc:
        raise LiveAdmissionDenied("server_identity_verification_failed_closed") from exc


def admission_expectations(root: Path, binding: BoundTask, settings: RemoteModelSettings) -> dict:
    binding.validate(root)
    ident = configuration_identity(settings, binding.record["worker_id"])
    return {"repository_commit": git_head(root), "pilot_manifest_sha256": PILOT_SHA,
            "candidate_ids": (binding.record["pilot_candidate_id"],),
            "checkpoint_ids": (binding.checkpoint.checkpoint_id,), "binding_hash": binding.commitment,
            **{k: ident[k] for k in ("model_id", "model_version", "endpoint", "endpoint_id", "worker_id",
                                   "prompt_version", "generation_config_hash", "sdk_version", "smolagents_version")}}


def build_b1_plan(root: Path, bindings: list[BoundTask], settings: RemoteModelSettings) -> dict:
    pilot = json.loads((root / PILOT_PATH).read_text())
    candidate = next(r for r in pilot["records"] if r["public_retry_applicable"])
    if candidate["pilot_candidate_id"] != "pilot_day4_01":
        raise LiveAdmissionDenied("first_public_retry_candidate_changed")
    binding = next(b for b in bindings if b.record["pilot_candidate_id"] == candidate["pilot_candidate_id"])
    binding.validate(root)
    path = binding.checkpoint.checkpoint_path
    manifest = json.loads((path / "manifest.json").read_text())
    payload = json.loads((path / "agent/agent_state.json").read_text())["payload"]
    b = manifest["runtime_state"]["budget_state"]
    tokens = b["max_tokens"] - b["prompt_tokens_used"] - b["completion_tokens_used"]
    calls = b["max_model_calls"] - b["model_calls_used"]
    wall = b["max_latency_seconds"] - b["latency_seconds_used"]
    cap = settings.inference["max_tokens"]
    if tokens != candidate["remaining_tokens"] or calls != candidate["remaining_steps"]:
        raise LiveAdmissionDenied("candidate_budget_drift")
    if payload["model"]["generation"] != configuration_identity(settings, binding.record["worker_id"])["generation_config"]:
        raise LiveAdmissionDenied("generation_drift_from_source")
    # Component ceilings are not additive. Prompt+completion share the original
    # remaining total budget; a terminal/fallback call still consumes model calls.
    per = {"maximum_model_requests": calls, "maximum_prompt_tokens": min(tokens, calls * 8192),
           "maximum_completion_tokens": min(tokens, calls * cap), "maximum_total_tokens": tokens,
           "maximum_wall_seconds": wall, "maximum_provider_wall_seconds": wall,
           "per_request_completion_cap": cap, "context_window": 8192}
    return {"status": "PROPOSED_NOT_APPROVED_NOT_EXECUTABLE", "real_execution_authorized": False,
            "live_gate_b_authorized": False, "candidate_id": candidate["pilot_candidate_id"],
            "checkpoint_id": candidate["checkpoint_id"], "source_run_id": candidate["source_run_id"],
            "selection_basis": "first RETRY-applicable candidate in unchanged public Manifest order; no labels",
            "task_binding": {k: binding.record[k] for k in ("taskspec_hash", "source_checkpoint_hash",
                             "verifier_id", "verifier_version", "verifier_content_hash", "catalog_hash",
                             "tool_catalog_content_hash")}, "binding_hash": binding.commitment,
            "identity_configuration": configuration_identity(settings, binding.record["worker_id"]),
            "source_remaining_budget": per, "branch_order": ["CONTINUE", "REPLAN", "RETRY"],
            "branches": [{"branch": label, "action": action, "independent_restore": True,
                          "independent_workspace_memory_sqlite_budget_client": True, "limits": per.copy()}
                         for label, action in (("B1-C", "CONTINUE"), ("B1-RP", "REPLAN"), ("B1-RT", "RETRY"))],
            "combined_upper_bounds": {"branches": 3, "model_requests": 3 * calls,
                "prompt_tokens": 3 * per["maximum_prompt_tokens"],
                "completion_tokens": 3 * per["maximum_completion_tokens"],
                "joint_prompt_plus_completion_tokens": 3 * tokens,
                "wall_seconds_sequential": 3 * wall, "provider_wall_seconds": 3 * wall},
            "component_token_bounds_not_additive": True,
            "retry_semantics": "one controller retry, same original arguments, new identity, safety/replay checks; distinct from model tool repetition; consumes one original step/tool call",
            "replan_semantics": "only frozen public REPLAN suffix; no evaluator plans or hidden controls",
            "continue_semantics": "original exact next model input; resume until termination then bound Verifier",
            "operator_budget_status": "BLOCKED_BY_OPERATOR_BUDGET",
            "proposed_authorization_validity_seconds": 3600,
            "actual_issued_at": None, "actual_expires_at": None,
            "approved_compute_budget": None, "compute_budget_unit": "provider_wall_seconds",
            "resource_note": "one specified existing Worker, no GPU operations; provider wall seconds is an operational resource proxy, not measured GPU kernel time or money",
            "stop_rule": "stop on infrastructure, identity, audit, cleanup or authorization failure; retain all results; no automatic retries/failover/replacement"}


def dry_run(root: Path, output: Path) -> dict:
    """Pure local checks. Does not acquire an SDK client, consume a nonce or send."""
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    settings = RemoteModelSettings.from_yaml(root / "configs/remote_model_continue_v2_2.yaml")
    bindings = load_pilot_bindings(root, output / "private_task_bindings")
    for b in bindings:
        b.validate(root)
    tls, _ = tls_metadata(settings)
    plan = build_b1_plan(root, bindings, settings)
    report = {"mode": "DRY_RUN", "local_checks": "PASS", "readiness": "READY_FOR_OPERATOR_REVIEW",
              "repository_commit": git_head(root), "pilot_manifest_sha256": PILOT_SHA,
              "bindings_verified": len(bindings), "binding_hashes": [b.commitment for b in bindings],
              "identity_configuration": plan["identity_configuration"], "tls_local_metadata": tls,
              "SDK_client_created": False, "SDK_max_retries_required": 0, "smolagents_max_attempts_required": 1,
              "HTTP_middleware_retries_required": 0,
              "worker_identity_status": "DECLARED_NOT_REVALIDATED_THIS_STAGE",
              "model_version_status": "DECLARED_NOT_SERVER_ATTESTED_THIS_STAGE",
              "remote_TLS_status": "NOT_REQUESTED_THIS_STAGE", "remote_preflight_executed": False,
              "authorization_status": "BLOCKED_BY_OPERATOR_APPROVAL", "budget_status": "BLOCKED_BY_OPERATOR_BUDGET",
              "trusted_approval_verifier_configured": False, "server_identity_verifier_configured": False,
              "nonce_consumed": False, "real_execution_authorized": False, "live_gate_b_authorized": False,
              "real_network_requests": 0, "real_qwen_calls": 0, "plan": plan}
    (output / "dry_run.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def models_preflight(session: AuthorizationSession, settings: RemoteModelSettings, *, root: Path, binding: BoundTask,
                     transport: httpx2.BaseTransport | None = None) -> dict:
    """Future B0: independently approved, one GET only; no automatic B1 promotion.

    Real transport requires open_b0_operator_session and its single-use admission seal.
    Injection of MockTransport exercises the same SDK-free GET path offline.
    """
    a = session.authorization
    session.check()
    if transport is not None and type(transport) is not httpx2.MockTransport:
        raise LiveAdmissionDenied("unapproved_preflight_transport")
    if transport is None:
        from .b0_operator_admission import consume_b0_send_permit
        consume_b0_send_permit(session)
        require_clean_worktree(root)
    for key, value in admission_expectations(root, binding, settings).items():
        if getattr(a, key) != value:
            raise LiveAdmissionDenied("preflight_source_or_commit_changed:" + key)
    if a.approval_scope != "GATE_B0_MODELS_PREFLIGHT":
        raise LiveAdmissionDenied("separate_B0_approval_required")
    ident = configuration_identity(settings, a.worker_id)
    for key in ("model_id", "model_version", "endpoint", "endpoint_id", "worker_id", "prompt_version",
                "generation_config_hash", "sdk_version", "smolagents_version"):
        if getattr(a, key) != ident[key]:
            raise LiveAdmissionDenied("preflight_configuration_mismatch:" + key)
    _, context = tls_metadata(settings)
    timeout = min(settings.request_timeout_seconds, a.maximum_wall_time - (session.clock() - session.started),
                  a.maximum_compute_or_cost_budget)
    ticket = session.reserve_request(prompt=0, completion=0, timeout=timeout, model=False)
    timeout = ticket['timeout']
    start = session.clock()
    client = None
    result = None
    try:
        backend = transport if transport is not None else httpx2.HTTPTransport(verify=context, retries=0, trust_env=False)
        client = httpx2.Client(transport=backend, trust_env=False, follow_redirects=False, timeout=timeout)
        response = client.get(a.endpoint + "/models", headers={"Authorization": "Bearer " + settings.resolve_api_key()})
        response.raise_for_status()
        ids = [item["id"] for item in response.json()["data"]]
        if a.model_id not in ids:
            raise LiveAdmissionDenied("server_model_id_mismatch")
        session.settle(ticket, prompt=0, completion=0, elapsed=session.clock() - start)
        result = {"http_status": response.status_code, "model_ids": ids,
                  "TLS_verified": transport is None,
                  "latency_seconds": session.clock() - start, "models_get_count": 1,
                  "model_generations": 0, "model_version_status": "REQUIRES_INDEPENDENT_SERVER_EVIDENCE",
                  "worker_identity_status": "REQUIRES_INDEPENDENT_SERVER_EVIDENCE",
                  "ready_to_execute_B1": False}
        return result
    except BaseException:
        session.abort()
        raise
    finally:
        primary_error_active = sys.exc_info()[0] is not None
        if client is not None:
            try:
                client.close()
                if not client.is_closed:
                    raise LiveAdmissionDenied("preflight_pool_still_open")
                if result is not None:
                    result['client_closed'] = True
            except BaseException:
                session.abort()
                if not primary_error_active:
                    raise LiveAdmissionDenied("preflight_client_close_failed") from None
