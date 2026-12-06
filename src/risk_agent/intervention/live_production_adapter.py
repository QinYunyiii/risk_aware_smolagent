"""Independent live SDK adapter; default admission cannot authorize any send.

No changes to ProductionAdapter's exact MockTransport-only boundary. Future
operators must separately provision both approval and server-evidence verifiers.
"""
from __future__ import annotations

import contextvars
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import ssl
import sys
import time
import types
from typing import Any

import httpx2
from risk_agent.agent import RecordingModel, agent_factory
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.monitoring.provider_response_audit import sanitize_audit_value
from .live_gate_authorization import AuthorizationSession, LiveAdmissionDenied
from .live_preflight import (ServerIdentityEvidence, ServerIdentityVerifier, admission_expectations,
                             configuration_identity, tls_metadata, verify_server_identity)
from .production_adapter import ResourceLease
from .train_task_binding import BoundTask

_LIVE_RECORDING = contextvars.ContextVar("live_recording_boundary", default=None)


class _GuardedTransport(httpx2.BaseTransport):
    def __init__(self, adapter: LiveProductionAdapter, backend: httpx2.BaseTransport) -> None:
        self.adapter, self.backend = adapter, backend

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        return self.adapter._send(request, self.backend)

    def close(self) -> None:
        self.backend.close()


class LiveProductionAdapter:
    def __init__(self, *, root: Path, binding: BoundTask, settings: RemoteModelSettings,
                 session: AuthorizationSession, action: str,
                 server_evidence: ServerIdentityEvidence, server_verifier: ServerIdentityVerifier | None,
                 transport: httpx2.MockTransport | None = None) -> None:
        if type(binding) is not BoundTask or type(session) is not AuthorizationSession:
            raise LiveAdmissionDenied("explicit_live_admission_required")
        if transport is not None and type(transport) is not httpx2.MockTransport:
            raise LiveAdmissionDenied("only_exact_MockTransport_injection_is_supported")
        self.root, self.binding, self.settings = root.resolve(), binding, settings
        self.session, self.action = session, str(action)
        self.worker = next(w for w in settings.workers if w.worker_id == binding.record["worker_id"])
        self.server_evidence, self.server_verifier = server_evidence, server_verifier
        self._injected_transport = transport
        self._is_mock = transport is not None
        self.http_clients: list[Any] = []
        self.models: list[Any] = []
        self.wire_records: list[dict] = []
        self.constructor_cleanup_failures: list[dict] = []
        self._recorder: RecordingModel | None = None
        self._identity = configuration_identity(settings, self.worker.worker_id)
        self._source = json.loads((binding.checkpoint.checkpoint_path / "manifest.json").read_text())["runtime_state"]["budget_state"]
        self._branch_started = session.clock()
        self._validate()
        if not self._is_mock:
            from .live_pilot_admission import require_b1_production_session
            require_b1_production_session(session,server_evidence,server_verifier,claim_action=self.action)
        session.begin_branch(binding.record["pilot_candidate_id"], binding.checkpoint.checkpoint_id, self.action)

    def _validate(self) -> tuple[dict, ssl.SSLContext]:
        self.session.check()
        if not self._is_mock:
            from .live_pilot_admission import require_b1_production_session
            require_b1_production_session(self.session,self.server_evidence,self.server_verifier)
        expected = admission_expectations(self.root, self.binding, self.settings)
        for key, value in expected.items():
            if getattr(self.session.authorization, key) != value:
                raise LiveAdmissionDenied("live_binding_changed:" + key)
        ident = configuration_identity(self.settings, self.worker.worker_id)
        if ident != self._identity:
            raise LiveAdmissionDenied("live_configuration_changed")
        payload = json.loads((self.binding.checkpoint.checkpoint_path / "agent/agent_state.json").read_text())["payload"]
        if payload["model"]["generation"] != ident["generation_config"]:
            raise LiveAdmissionDenied("generation_differs_from_original_checkpoint")
        # Same frozen endpoint as the Source client. YAML alone never supplies
        # server model-version or Worker-ownership evidence.
        frozen = RemoteModelSettings.from_yaml(self.root / "configs/remote_model_continue_v2_2.yaml")
        if ident != configuration_identity(frozen, self.worker.worker_id):
            raise LiveAdmissionDenied("identity_differs_from_frozen_client")
        tls, context = tls_metadata(self.settings)
        verify_server_identity(self.server_evidence, self.server_verifier, ident, tls["ca_sha256"],
                               self.session._utc_clock())
        return tls, context

    def validate_binding(self, binding: BoundTask, root: Path) -> None:
        if binding is not self.binding or root.resolve() != self.root:
            raise LiveAdmissionDenied("live_adapter_binding_mismatch")
        self._validate()

    def identity(self) -> dict:
        local = self.server_evidence.evidence_source == 'USER_REVIEWED_STRICT_SSH_NOT_INDEPENDENTLY_SIGNED'
        try:proof=json.loads(self.server_evidence.proof)
        except (ValueError,UnicodeError):
            if not self._is_mock:raise LiveAdmissionDenied('server_identity_evidence_not_JSON') from None
            proof={}
        metadata=proof.get('metadata',proof.get('payload',{}).get('metadata',{}))
        return {**self._identity, "remote_identity_status": "USER_REVIEWED_STRICT_SSH_EVIDENCE" if local else "INDEPENDENT_SERVER_EVIDENCE_VERIFIED",
                "vllm_runtime_version":metadata.get('vllm_version','NOT_RECORDED'),
                "vllm_runtime_version_status":metadata.get('vllm_version_status','LEGACY_EVIDENCE'),
                "environment_limitations":["VLLM_RUNTIME_VERSION_UNKNOWN"] if metadata.get('vllm_version')=='UNKNOWN' else [],
                "worker_runtime_version": self.server_evidence.evidence_source,
                "transport_mode": "MockTransport" if self._is_mock else "LiveHTTPTransport",
                "evidence_role": "offline_fixture_not_formal" if self._is_mock else "live_engineering_pilot_not_formal"}

    def acquire(self) -> ResourceLease:
        self._validate()
        if self.models:
            raise LiveAdmissionDenied("each_live_branch_requires_its_own_client")
        created: list[Any] = []
        def http_client(settings: Any, ca: Path) -> httpx2.Client:
            _, context = self._validate()
            backend = self._injected_transport if self._is_mock else httpx2.HTTPTransport(
                verify=context, trust_env=False, retries=0)
            client = httpx2.Client(transport=_GuardedTransport(self, backend), trust_env=False,
                follow_redirects=False, timeout=httpx2.Timeout(settings.request_timeout_seconds,
                                                              connect=settings.connect_timeout_seconds))
            created.append(client)
            self.http_clients.append(client)
            return client
        original = agent_factory._create_openai_server_model
        factory = types.FunctionType(original.__code__, {**original.__globals__, "_http_client": http_client},
                                     original.__name__, original.__defaults__, original.__closure__)
        try:
            model = factory(self.settings, self.worker)
            if model.client.max_retries != 0 or model.retryer.max_attempts != 1:
                raise LiveAdmissionDenied("implicit_provider_retries_forbidden")
            self.models.append(model)
            return ResourceLease(model, owned=True)
        except BaseException:
            for client in created:
                try:
                    client.close()
                except BaseException as exc:
                    self.constructor_cleanup_failures.append({"resource": "live_http_pool", "error_type": type(exc).__name__})
            self.session.abort()
            raise

    def bind_recorder(self, recorder: RecordingModel) -> None:
        if not isinstance(recorder, RecordingModel) or recorder.underlying not in self.models or self._recorder is not None:
            raise LiveAdmissionDenied("live_RecordingModel_ownership_mismatch")
        self._recorder = recorder
        original = recorder.generate
        def recorded(this, *args, **kwargs):
            token = _LIVE_RECORDING.set({"recorder": recorder, "consumed": False})
            try:
                return original(*args, **kwargs)
            finally:
                _LIVE_RECORDING.reset(token)
        recorder.generate = types.MethodType(recorded, recorder)

    def _send(self, request: httpx2.Request, backend: httpx2.BaseTransport) -> httpx2.Response:
        # All checks precede handle_request, even for an exposed SDK Client.
        self._validate()
        recorder = self._recorder
        permit = _LIVE_RECORDING.get()
        if (not isinstance(permit, dict) or permit.get('recorder') is not recorder or permit['consumed'] or recorder is None or
                not self._recorder_boundary_verified(recorder) or recorder._provider_audit is None):
            raise LiveAdmissionDenied("RecordingModel_verified_input_boundary_required")
        # One SDK send for this exact recorder delegation, including nested SDK
        # calls and accidental hidden middleware retries in the same context.
        permit['consumed'] = True
        if self.models[0].client.max_retries != 0 or self.models[0].retryer.max_attempts != 1:
            raise LiveAdmissionDenied("implicit_provider_retries_forbidden")
        if request.method != "POST" or str(request.url) != self.worker.base_url + "/chat/completions":
            raise LiveAdmissionDenied("unapproved_HTTP_destination_or_method")
        if request.headers.get('authorization') != 'Bearer ' + self.settings.resolve_api_key():
            raise LiveAdmissionDenied('request_authentication_configuration_changed')
        body = json.loads(request.content)
        generation = self._identity["generation_config"]
        cap = body.get("max_tokens")
        if (body.get("stream", False) or body.get("model") != self._identity["model_id"] or
                body.get("seed") != generation["seed"] or body.get("temperature") != generation["temperature"] or
                body.get("chat_template_kwargs") != generation["extra_body"]["chat_template_kwargs"] or
                type(cap) is not int or not 0 < cap <= generation["max_tokens"]):
            raise LiveAdmissionDenied("wire_generation_or_model_mismatch")
        runtime = recorder._runtime_state
        if runtime is None:
            raise LiveAdmissionDenied("restored_runtime_budget_required")
        if len(self.wire_records) >= self._source["max_model_calls"] - self._source["model_calls_used"]:
            raise LiveAdmissionDenied("source_model_request_budget_exhausted")
        # Reserve a whole context for prompt size without an untrusted local token
        # estimate. The independently attested server enforces this context cap.
        prompt_cap = self.server_evidence.context_window
        if runtime.budget.max_tokens - runtime.budget.tokens_used < prompt_cap + cap:
            raise LiveAdmissionDenied("source_token_budget_cannot_reserve_request")
        branch_remaining = self._source["max_latency_seconds"] - self._source["latency_seconds_used"] - (self.session.clock() - self._branch_started)
        timeout = min(self.settings.request_timeout_seconds, branch_remaining,
            self.session.authorization.maximum_wall_time - (self.session.clock() - self.session.started),
            self.session.authorization.maximum_compute_or_cost_budget - self.session.compute_seconds)
        ticket = self.session.reserve_request(prompt=prompt_cap, completion=cap, timeout=timeout, model=True)
        timeout = ticket['timeout']
        request.extensions["timeout"] = {name: min(timeout, self.settings.connect_timeout_seconds) if name == "connect" else timeout
                                         for name in ("connect", "read", "write", "pool")}
        started = self.session.clock()
        row = {"wire_request_index": len(self.wire_records) + 1,
               "request_timestamp": datetime.now(timezone.utc).isoformat(),
               "sdk_messages_hash": canonical_hash(body.get("messages")),
               "sdk_tool_schema_hash": canonical_hash(body.get("tools")),
               "http_status": None, "transport_error_type": None,
               "wire_provider_request_id": None, "wire_provider_response_id": None}
        response = None
        try:
            response = backend.handle_request(request)
            row["http_status"] = response.status_code
            if not self._is_mock:
                stream = response.extensions.get("network_stream")
                tls = stream.get_extra_info("ssl_object") if stream else None
                # httpcore2 exposes _ssl._SSLSocket, whose getpeercert accepts
                # the DER flag positionally only. SSLObject accepts this too.
                if tls is None or hashlib.sha256(tls.getpeercert(True)).hexdigest() != self.server_evidence.peer_certificate_sha256:
                    raise LiveAdmissionDenied("server_peer_certificate_evidence_mismatch")
            response.read()
            snapshot = response.json()
            # Private wire evidence still never records a credential even if an
            # adversarial server echoes it. Exceptions below suppress raw messages.
            secret = self.settings.resolve_api_key()
            leaked = False
            def redact(value):
                nonlocal leaked
                if isinstance(value, str):
                    if secret in value:
                        leaked = True
                        return value.replace(secret, "[REDACTED]")
                    return value
                if isinstance(value, list):
                    return [redact(v) for v in value]
                if isinstance(value, dict):
                    return {redact(k): redact(v) for k, v in value.items()}
                return value
            row["raw_response_snapshot"] = sanitize_audit_value(redact(snapshot))
            if leaked:
                raise LiveAdmissionDenied("provider_response_contains_credential")
            row["wire_provider_request_id"] = response.headers.get("x-request-id")
            row["wire_provider_response_id"] = snapshot.get("id")
            if response.status_code != 200 or snapshot.get("model") != self._identity["model_id"]:
                raise LiveAdmissionDenied("provider_HTTP_or_model_identity_failure")
            usage = snapshot.get("usage", {})
            self.session.settle(ticket, prompt=usage.get("prompt_tokens"), completion=usage.get("completion_tokens"),
                                elapsed=self.session.clock() - started)
            return response
        except BaseException as exc:
            self.session.abort()
            row["transport_error_type"] = type(exc).__name__
            # The original provider message may include a credential. The audit
            # preserves the category, never its untrusted diagnostic text.
            raise LiveAdmissionDenied("provider_request_failed:" + type(exc).__name__) from None
        finally:
            primary_error_active = sys.exc_info()[0] is not None
            close_failed = False
            if response is not None:
                try:
                    response.close()
                except BaseException as exc:
                    close_failed = True
                    row['response_close_error_type'] = type(exc).__name__
                    self.session.abort()
            row["response_timestamp"] = datetime.now(timezone.utc).isoformat()
            row["request_latency"] = self.session.clock() - started
            self.wire_records.append(row)
            if close_failed and not primary_error_active:
                raise LiveAdmissionDenied("provider_response_close_failed") from None

    def _recorder_boundary_verified(self, recorder: RecordingModel) -> bool:
        """Legacy restored clients retain their exact verified-input requirement."""
        return recorder._contract_state == recorder._VERIFIED
