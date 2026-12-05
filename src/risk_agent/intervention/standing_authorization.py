"""Finite, user-approved experiment orchestration; no implicit consent or renewal.

This extends the existing trusted-local-account mode, not operator signing. The
configuration records the user's standing scope; it cannot authorize another
cohort, retries, changed experimental budgets or remote service modifications.
"""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Iterator

import yaml

from .live_gate_authorization import LiveAdmissionDenied

REFERENCE = 'USER_STANDING_END_TO_END_20261205'
SOURCE_SHA = '886ecffe8b261af43279b687fc4e5c5d5cadcc7fd2e1ca335e3d2e6995501f5c'
CONFIG = 'configs/recovery_bench_autonomous_v1.yaml'
RETRY_REFERENCE = 'USER_CONFIRMED_B2_RETRY_20261205_01'
RETRY_CONFIG = 'configs/p2_d6_b2_retry_20261205_01.yaml'


def _retry_grant(root: Path) -> dict:
    """The explicit new user attempt, never renewal of the spent standing grant."""
    document = yaml.safe_load((root / RETRY_CONFIG).read_bytes())
    expected = {'schema_version':1, 'approval_reference':RETRY_REFERENCE,
        'approval_mode':'USER_CONFIRMED_LOCAL_NOT_INDEPENDENTLY_SIGNED',
        'scope':'B2_ONLY_ONE_NEW_COMPLETE_ATTEMPT',
        'execution_baseline':'41b646335cb02b7e6de64fa2e85bbd7cb5de0899',
        'pilot_manifest_sha256':'de5acfa60be5c660cf693b3aa1f047fc6bb3f26fd8d55858484fa720dd15cad5',
        'runtime_version_policy':'ALLOW_UNKNOWN_ENGINEERING_ONLY','research_dataset_eligible':False,
        'maximum_model_requests':243,'maximum_joint_tokens':1299770,'maximum_tool_calls':297,
        'maximum_provider_wall_seconds':24255.126684,'source_expansion_authorized':False,
        'preflight':dict(maximum_ssh_attempts=12,maximum_models_gets=12,ssh_timeout_seconds=120,
            ssh_connect_timeout_seconds=15,get_timeout_seconds=30,identity_freshness_seconds=600,
            receipt_validity_seconds=3600,automatic_retries=0,worker_failover=False)}
    if document != expected or document['research_dataset_eligible'] is not False or document['source_expansion_authorized'] is not False:
        raise LiveAdmissionDenied('explicit_new_B2_attempt_scope_or_budget_changed')
    return document


def load_standing_grant(root: Path, *, approval_reference: str) -> dict:
    if approval_reference == RETRY_REFERENCE:
        return _retry_grant(root)
    if approval_reference != REFERENCE:
        raise LiveAdmissionDenied('standing_user_approval_reference_required')
    document = yaml.safe_load((root / CONFIG).read_bytes())
    if (document['approval_reference'] != REFERENCE or document['approval_source_sha256'] != SOURCE_SHA
            or document['approval_mode'] != 'USER_CONFIRMED_LOCAL_NOT_INDEPENDENTLY_SIGNED'
            or document['runtime_version_policy'] != 'ALLOW_UNKNOWN_ENGINEERING_ONLY'
            or document['research_dataset_eligible'] is not False):
        raise LiveAdmissionDenied('standing_approval_scope_changed')
    expected = dict(maximum_ssh_attempts=62, maximum_models_gets=62, ssh_timeout_seconds=120,
        ssh_connect_timeout_seconds=15, get_timeout_seconds=30, identity_freshness_seconds=600,
        receipt_validity_seconds=3600, automatic_retries=0, worker_failover=False)
    if document['preflight'] != expected:
        raise LiveAdmissionDenied('standing_preflight_limits_changed')
    source = document['source']
    if (source != dict(cohort='formal_intervention_expansion_v1', attempts=48, templates=24, split='train',
            budget_shared_by_source_and_continue=True, maximum_model_requests_per_task=10,
            maximum_total_tokens_per_task=50000, maximum_completion_tokens_per_request=1024,
            maximum_tool_calls_per_task=12, maximum_wall_seconds_per_task=900,
            maximum_context_tokens=8192, maximum_request_seconds=120, automatic_retries=0, replacement_tasks=0)):
        raise LiveAdmissionDenied('standing_source_scope_or_budget_changed')
    return document


def approved_batch_ceilings(root: Path, approval_reference: str, frozen: dict) -> dict:
    """Apply the new user's slightly truncated provider cap, never round it up."""
    limits = dict(frozen)
    if approval_reference == RETRY_REFERENCE:
        grant = _retry_grant(root)
        limits['maximum_compute_or_cost_budget'] = min(
            limits['maximum_compute_or_cost_budget'], grant['maximum_provider_wall_seconds'])
    return limits


def cumulative_ceilings(root: Path, *, approval_reference: str) -> dict:
    grant = load_standing_grant(root, approval_reference=approval_reference)
    if approval_reference == RETRY_REFERENCE:
        raise LiveAdmissionDenied('B2_only_attempt_does_not_authorize_Source_expansion')
    from .frozen_batch_admission import PLAN_PATH, PLAN_SHA
    from .train_task_binding import checked
    b2 = yaml.safe_load(checked(root, PLAN_PATH, PLAN_SHA))['aggregate_source_ceilings']
    source = grant['source']
    n = source['attempts']
    return {'b2': b2, 'source_and_continue': {
        'maximum_model_requests': n * source['maximum_model_requests_per_task'],
        'maximum_joint_tokens': n * source['maximum_total_tokens_per_task'],
        'maximum_completion_tokens': n * source['maximum_model_requests_per_task'] * source['maximum_completion_tokens_per_request'],
        'maximum_tool_calls': n * source['maximum_tool_calls_per_task'],
        'maximum_wall_seconds': n * source['maximum_wall_seconds_per_task']},
        'components_not_additive': True}


class DurableQuota:
    """Exclusive durable reservations, with unknown work charged at its full cap.

    Claims are never deleted. A crash cannot turn an uncertain attempted request
    into another permission. The existing production nonce ledger separately
    authenticates the batch and each CP; this is the orchestration budget journal.
    """
    def __init__(self, path: Path, *, limits: dict[str, float], scope: str) -> None:
        self.path, self.limits, self.scope = path, dict(limits), scope
        if not limits or any(isinstance(v, bool) or not isinstance(v, (int, float))
                or not math.isfinite(v) or v <= 0 for v in limits.values()):
            raise LiveAdmissionDenied('invalid_quota_limits')
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self._locked() as data:
            if data['scope'] != scope or data['limits'] != limits:
                raise LiveAdmissionDenied('durable_quota_scope_changed')

    @contextmanager
    def _locked(self) -> Iterator[dict]:
        lock = self.path.with_suffix(self.path.suffix + '.lock')
        fd = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            data = json.loads(self.path.read_bytes()) if self.path.exists() else {
                'scope': self.scope, 'limits': self.limits, 'claims': {}, 'stopped': False}
            if data['scope'] != self.scope or data['limits'] != self.limits:
                raise LiveAdmissionDenied('durable_quota_scope_changed')
            before = json.dumps(data, sort_keys=True)
            yield data
            if before != json.dumps(data, sort_keys=True) or not self.path.exists():
                tmp_fd, tmp_name = tempfile.mkstemp(dir=self.path.parent, prefix='.quota-')
                try:
                    with os.fdopen(tmp_fd, 'w') as handle:
                        json.dump(data, handle, sort_keys=True, allow_nan=False)
                        handle.flush(); os.fsync(handle.fileno())
                    os.replace(tmp_name, self.path)
                    directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
                    try: os.fsync(directory)
                    finally: os.close(directory)
                finally:
                    if os.path.exists(tmp_name): os.unlink(tmp_name)
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN); os.close(fd)

    def reserve(self, identity: str, charge: dict[str, float]) -> None:
        if not identity or set(charge) != set(self.limits) or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0
                for v in charge.values()):
            raise LiveAdmissionDenied('invalid_quota_reservation')
        with self._locked() as data:
            if data['stopped'] or identity in data['claims']:
                raise LiveAdmissionDenied('quota_stopped_or_identity_replayed')
            for key, cap in self.limits.items():
                used = sum(c.get('actual', c['reserved'])[key] for c in data['claims'].values())
                if used + charge[key] > cap + 1e-8:
                    raise LiveAdmissionDenied('cumulative_quota_exhausted:' + key)
            data['claims'][identity] = {'reserved': dict(charge)}

    def settle(self, identity: str, actual: dict[str, float]) -> None:
        with self._locked() as data:
            claim = data['claims'].get(identity)
            if not claim or 'actual' in claim or set(actual) != set(self.limits):
                raise LiveAdmissionDenied('quota_settlement_missing_or_replayed')
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                    or v < 0 or v > claim['reserved'][key] + 1e-8 for key, v in actual.items()):
                raise LiveAdmissionDenied('actual_usage_exceeds_reservation')
            claim['actual'] = dict(actual)

    def stop(self) -> None:
        with self._locked() as data: data['stopped'] = True

    def receipt(self) -> dict:
        with self._locked() as data: return json.loads(json.dumps(data))
