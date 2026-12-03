"""Explicit fake approvals/identity. Never imported by production code."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import socket

import certifi
import httpx2
import pytest

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import (
    ApprovalEnvelope, AuthorizationSession, LiveGateAuthorization, NonceLedger, origin)
from risk_agent.intervention.live_preflight import (ServerIdentityEvidence, admission_expectations,
                                                   configuration_identity, tls_metadata)
from risk_agent.intervention.live_production_adapter import LiveProductionAdapter
from risk_agent.intervention.model_backed_runner import ModelBackedInterventionRunner
from risk_agent.intervention.pilot_mock_provider import PublicPilotMockProvider
from production_adapter_helpers import ROOT, local_binding


@pytest.fixture(autouse=True)
def no_live_network(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("Offline tests cannot access DNS or external sockets")
    monkeypatch.setattr(socket, "getaddrinfo", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setenv("RISK_AGENT_API_KEY", "offline-fake-day4-2-credential")
    monkeypatch.setenv("RISK_AGENT_CA_BUNDLE", certifi.where())


class FakeApprovalVerifier:
    def __init__(self, digest): self.digest = digest
    def verify(self, envelope):
        return envelope.proof == b"offline-proof-not-an-operator-approval" and envelope.authorization.digest == self.digest


class FakeIdentityVerifier:
    def verify(self, evidence):
        return evidence.proof == b"offline-server-evidence"


def authorization(binding, settings, *, now=None, **changes):
    expected = admission_expectations(ROOT, binding, settings)
    now = datetime.now(timezone.utc) if now is None else now
    auth = LiveGateAuthorization(
        **expected, approval_id="offline-approval", approval_scope="GATE_B1_SINGLE_CHECKPOINT",
        approved_by="offline-test-operator", issued_at=(now-timedelta(seconds=5)).isoformat(),
        expires_at=(now+timedelta(hours=1)).isoformat(), permitted_actions=("CONTINUE", "REPLAN", "RETRY"),
        maximum_branch_count=3, maximum_model_requests=27, maximum_network_requests=27,
        maximum_completion_tokens=27648, maximum_prompt_tokens=144849, maximum_wall_time=2694,
        maximum_compute_or_cost_budget=2694, compute_budget_unit="provider_wall_seconds",
        allowed_network_destinations=(origin(expected["endpoint"]),), authorization_nonce="offline-test-nonce")
    return replace(auth, **changes)


def session(tmp_path, binding, settings, *, utc_now=None, **changes):
    auth = authorization(binding, settings, now=utc_now, **changes)
    clock_options = {} if utc_now is None else {'utc_clock': lambda: utc_now}
    return AuthorizationSession(ApprovalEnvelope(auth, b"offline-proof-not-an-operator-approval"),
        verifier=FakeApprovalVerifier(auth.digest), ledger=NonceLedger(tmp_path/"nonce.sqlite"),
        expected=admission_expectations(ROOT, binding, settings), **clock_options)


def evidence(settings, worker_id, *, now=None):
    now = datetime.now(timezone.utc) if now is None else now
    tls, _ = tls_metadata(settings)
    return ServerIdentityEvidence(configuration_identity(settings, worker_id), tls["ca_sha256"],
        "a"*64, "b"*64, "c"*64, 8192, (now-timedelta(seconds=1)).isoformat(),
        (now+timedelta(hours=1)).isoformat(), "offline-fake-server-attestor", b"offline-server-evidence")


def setup_live(tmp_path, binding, action="CONTINUE", handler=None, authorization_changes=None):
    b = local_binding(tmp_path, binding)
    settings = RemoteModelSettings.from_yaml(ROOT/"configs/remote_model_continue_v2_2.yaml")
    provider = PublicPilotMockProvider() if handler is None else handler
    # A valid Fake identity and its Session must observe the same test clock.
    # Host wall-clock adjustments must not turn a setup fixture into a future identity.
    utc_now = datetime.now(timezone.utc)
    s = session(tmp_path, b, settings, utc_now=utc_now, **(authorization_changes or {}))
    adapter = LiveProductionAdapter(root=ROOT, binding=b, settings=settings, session=s, action=action,
        server_evidence=evidence(settings, b.record["worker_id"], now=utc_now), server_verifier=FakeIdentityVerifier(),
        transport=httpx2.MockTransport(provider))
    runner = ModelBackedInterventionRunner(root=ROOT, output_directory=tmp_path/"runner")
    return b, adapter, runner, provider
