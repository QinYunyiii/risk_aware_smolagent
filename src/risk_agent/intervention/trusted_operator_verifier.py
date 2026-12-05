"""Operator Ed25519 verification with separate B0/B1 domains; no keys or issuer."""
from __future__ import annotations

import base64
from dataclasses import asdict, fields
from datetime import datetime, timezone
import json
from typing import Any, Callable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .live_gate_authorization import (ApprovalEnvelope, LiveGateAuthorization, LiveAdmissionDenied, _date)
from .operator_trust_store import OperatorB0Policy, load_operator_policy, strict_json

DOMAIN = 'risk-agent-live-gate-b0-approval-v1'
DOMAIN_B1 = 'risk-agent-live-gate-b1-approval-v1'
ALGORITHM = 'Ed25519'


def canonical_bytes(value: Any) -> bytes:
    """UTF-8, sorted keys, compact separators, no NaN or Unicode normalization."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def signing_document(authorization: LiveGateAuthorization, key_id: str, ledger_id: str) -> dict:
    # An unsigned document is not an approval. The independent Operator signs it.
    return {'schema_version': 1, 'signature_algorithm': ALGORITHM, 'key_id': key_id,
            'authorization_digest': authorization.digest, 'domain_separation': DOMAIN,
            'authorization_payload': asdict(authorization), 'ledger_id': ledger_id}


def signing_message(authorization: LiveGateAuthorization, key_id: str, ledger_id: str) -> bytes:
    return canonical_bytes(signing_document(authorization, key_id, ledger_id))


def decode_signed_approval(raw: bytes) -> ApprovalEnvelope:
    """Decode operator data, never a public key, verifier selector or trust policy."""
    document = strict_json(raw)
    payload = document.get('authorization_payload')
    if type(payload) is not dict or set(payload) != {f.name for f in fields(LiveGateAuthorization)}:
        raise LiveAdmissionDenied('signed_authorization_payload_schema_invalid')
    payload = dict(payload)
    for name in ('candidate_ids', 'checkpoint_ids', 'permitted_actions', 'allowed_network_destinations'):
        if type(payload[name]) is not list:
            raise LiveAdmissionDenied('signed_authorization_array_required')
        payload[name] = tuple(payload[name])
    try:
        auth = LiveGateAuthorization(**payload)
        auth.validate()
        return ApprovalEnvelope(auth, canonical_bytes(document))
    except LiveAdmissionDenied:
        raise
    except Exception as exc:
        raise LiveAdmissionDenied('invalid_signed_authorization') from exc


def validate_b0_caps(a: LiveGateAuthorization, *, allow_frozen_worker0: bool = False) -> None:
    a.validate()
    targets = {(('pilot_day4_01',), 'worker-1', 'https://localhost:8001/v1')}
    if allow_frozen_worker0:
        targets.add((('pilot_day4_02',), 'worker-0', 'https://localhost:8000/v1'))
    if (a.approval_scope != 'GATE_B0_MODELS_PREFLIGHT'
            or (a.candidate_ids, a.worker_id, a.endpoint) not in targets or a.model_id != 'Qwen/Qwen3-8B'
            or a.maximum_wall_time > 30 or a.maximum_compute_or_cost_budget > 30
            or (_date(a.expires_at) - _date(a.issued_at)).total_seconds() > 600):
        raise LiveAdmissionDenied('B0_frozen_scope_budget_or_validity_exceeded')


class Ed25519B0ApprovalVerifier:
    """Cryptographic core. A raw-key instance is NOT a production trust anchor.

    Tests may use isolated temporary keys here. Only TrustedOperatorApprovalVerifier
    from the fixed protected Operator policy can create production admission seals.
    """
    def __init__(self, *, public_key: bytes, key_id: str, operator_id: str, ledger_id: str,
                 expected: dict, utc_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self.public_key = Ed25519PublicKey.from_public_bytes(public_key)
        self.key_id, self.operator_id, self.ledger_id = key_id, operator_id, ledger_id
        self.expected, self.utc_clock = dict(expected), utc_clock

    def validate_scope(self, authorization: LiveGateAuthorization) -> None:
        validate_b0_caps(authorization)

    def document(self, authorization: LiveGateAuthorization) -> dict:
        return signing_document(authorization, self.key_id, self.ledger_id)

    def verify(self, envelope: ApprovalEnvelope) -> bool:
        try:
            if type(envelope) is not ApprovalEnvelope or type(envelope.authorization) is not LiveGateAuthorization:
                raise LiveAdmissionDenied('signed_ApprovalEnvelope_required')
            a = envelope.authorization
            self.validate_scope(a)
            now = self.utc_clock()
            if now.tzinfo is None or not _date(a.issued_at) <= now < _date(a.expires_at):
                raise LiveAdmissionDenied('signed_approval_expired_or_future')
            if a.approved_by != self.operator_id:
                raise LiveAdmissionDenied('signed_operator_identity_mismatch')
            for key, value in self.expected.items():
                if getattr(a, key, object()) != value:
                    raise LiveAdmissionDenied('signed_approval_binding_mismatch:' + key)
            proof = strict_json(envelope.proof)
            unsigned = self.document(a)
            if (set(proof) != set(unsigned) | {'signature'} or type(proof['schema_version']) is not int
                    or canonical_bytes({k: v for k, v in proof.items() if k != 'signature'}) != canonical_bytes(unsigned)):
                raise LiveAdmissionDenied('signature_metadata_or_payload_mismatch')
            signature = base64.b64decode(proof['signature'], validate=True)
            if len(signature) != 64:
                raise LiveAdmissionDenied('invalid_Ed25519_signature_length')
            self.public_key.verify(signature, canonical_bytes(unsigned))
            return True
        except LiveAdmissionDenied:
            raise
        except InvalidSignature:
            raise LiveAdmissionDenied('operator_signature_invalid') from None
        except Exception:
            raise LiveAdmissionDenied('operator_signature_verification_failed_closed') from None


class TrustedOperatorApprovalVerifier:
    """Production verifier; no raw-key constructor and no configurable import path."""
    def __init__(self) -> None:
        raise LiveAdmissionDenied('use_fixed_operator_policy_factory')

    @classmethod
    def from_operator_config(cls, *, root, binding, settings) -> TrustedOperatorApprovalVerifier:
        from .live_preflight import admission_expectations
        policy = load_operator_policy()
        obj = cls.__new__(cls)
        obj._policy = policy
        obj._root, obj._binding, obj._settings = root, binding, settings
        obj._expected = admission_expectations(root, binding, settings)
        obj._core = Ed25519B0ApprovalVerifier(public_key=policy.public_key, key_id=policy.key_id,
            operator_id=policy.operator_id, ledger_id=policy.ledger_id, expected=obj._expected)
        return obj

    def assert_current(self) -> None:
        from .live_preflight import admission_expectations
        self._policy.revalidate()
        if admission_expectations(self._root, self._binding, self._settings) != self._expected:
            raise LiveAdmissionDenied('operator_admission_commit_or_binding_changed')

    def verify(self, envelope: ApprovalEnvelope) -> bool:
        self.assert_current()
        return self._core.verify(envelope)

    def open_ledger(self):
        self.assert_current()
        return self._policy.open_ledger()


def source_pilot_ceilings(binding) -> dict:
    from pathlib import Path
    state = json.loads((binding.checkpoint.checkpoint_path / 'manifest.json').read_text())['runtime_state']['budget_state']
    calls = state['max_model_calls'] - state['model_calls_used']
    tokens = state['max_tokens'] - state['prompt_tokens_used'] - state['completion_tokens_used']
    wall = state['max_latency_seconds'] - state['latency_seconds_used']
    return {'maximum_model_requests': 3*calls, 'maximum_prompt_tokens': 3*tokens,
            'maximum_completion_tokens': 3*calls*1024, 'maximum_total_tokens': 3*tokens,
            'maximum_wall_time': 3*wall, 'maximum_compute_or_cost_budget': 3*wall}


def signing_document_b1(authorization: LiveGateAuthorization, key_id: str, ledger_id: str,
                        prerequisites: dict) -> dict:
    result = signing_document(authorization, key_id, ledger_id)
    result['domain_separation'] = DOMAIN_B1
    result['b1_prerequisites'] = prerequisites
    return result


class Ed25519B1ApprovalVerifier(Ed25519B0ApprovalVerifier):
    """Same cryptographic verifier, separate domain and signed B1 prerequisites."""
    def __init__(self, *, prerequisites: dict, source_ceilings: dict, **kwargs) -> None:
        super().__init__(**kwargs)
        self.prerequisites = json.loads(canonical_bytes(prerequisites))
        self.source_ceilings = dict(source_ceilings)

    def validate_scope(self, a: LiveGateAuthorization) -> None:
        validate_b1_caps(a, self.source_ceilings, self.prerequisites)

    def document(self,a:LiveGateAuthorization)->dict:
        return signing_document_b1(a,self.key_id,self.ledger_id,self.prerequisites)


def validate_b1_caps(a: LiveGateAuthorization, source_ceilings: dict, prerequisites: dict) -> None:
    """Shared scope/budget validation, independent of how the user approves."""
    a.validate()
    if (a.approval_scope != 'GATE_B1_SINGLE_CHECKPOINT' or a.candidate_ids != ('pilot_day4_01',)
            or a.worker_id != 'worker-1' or a.endpoint != 'https://localhost:8001/v1'
            or a.permitted_actions != ('CONTINUE','REPLAN','RETRY') or a.maximum_branch_count != 3
            or (_date(a.expires_at)-_date(a.issued_at)).total_seconds() > 3600):
        raise LiveAdmissionDenied('B1_frozen_scope_or_validity_mismatch')
    for name, ceiling in source_ceilings.items():
        if name != 'maximum_total_tokens' and getattr(a,name) > ceiling:
            raise LiveAdmissionDenied('B1_budget_exceeds_Source:'+name)
    if set(prerequisites) != {'b0_receipt_sha256','server_attestation_sha256','maximum_total_tokens'}:
        raise LiveAdmissionDenied('B1_signed_prerequisites_incomplete')
    for name in ('b0_receipt_sha256','server_attestation_sha256'):
        value=prerequisites[name]
        if len(value)!=64 or any(c not in '0123456789abcdef' for c in value):
            raise LiveAdmissionDenied('B1_invalid_prerequisite_digest')
    maximum=prerequisites['maximum_total_tokens']
    if type(maximum) is not int or not 0 < maximum <= min(source_ceilings['maximum_total_tokens'],a.maximum_prompt_tokens+a.maximum_completion_tokens):
        raise LiveAdmissionDenied('B1_invalid_joint_token_budget')


class TrustedB1OperatorApprovalVerifier(TrustedOperatorApprovalVerifier):
    @classmethod
    def from_operator_config(cls, *, root, binding, settings, prerequisites: dict):
        obj=super().from_operator_config(root=root,binding=binding,settings=settings)
        policy=obj._policy
        obj._core=Ed25519B1ApprovalVerifier(public_key=policy.public_key,key_id=policy.key_id,
            operator_id=policy.operator_id,ledger_id=policy.ledger_id,expected=obj._expected,
            prerequisites=prerequisites,source_ceilings=source_pilot_ceilings(binding))
        return obj
