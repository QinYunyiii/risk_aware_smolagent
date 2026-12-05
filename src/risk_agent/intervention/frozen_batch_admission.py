"""Bounded user-confirmed batch admission around the existing per-CP Session.

No network or model calls, signing service, new ledger, or Agent executor here.
As with the approved user-confirmed mode, the local account is trusted; a chat
reference is an audit record, not independent cryptographic proof of consent.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import threading
import time

import yaml

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from .live_gate_authorization import (
    ApprovalEnvelope, AuthorizationSession, LiveAdmissionDenied, LiveGateAuthorization, NonceLedger, _date, origin,
)
from .live_preflight import (ServerIdentityEvidence, admission_expectations, configuration_identity,
                            require_clean_worktree, tls_metadata, verify_server_identity)
from .operator_trust_store import strict_json
from .server_identity_attestation import validate_b0_receipt
from .train_task_binding import PILOT_PATH, PILOT_SHA, BoundTask, checked
from .trusted_operator_verifier import canonical_bytes
from . import user_confirmed_admission as user

PLAN_PATH = 'configs/p2_d6_b2_execution_plan_v1.yaml'
PLAN_SHA = '0f4c1d78df818fa4ce5ba67996cfc5123093b33d4e37956786db2987ea98e30f'
BATCH_SCOPE = 'GATE_B2_FROZEN_PILOT_BATCH'
CP_SCOPE = 'GATE_B2_FROZEN_CHECKPOINT'
_FACTORY = object()
_INTEGER_LIMITS = {'maximum_branch_count', 'maximum_model_requests', 'maximum_network_requests',
                   'maximum_prompt_tokens', 'maximum_completion_tokens', 'maximum_total_tokens', 'maximum_tool_calls'}


def _limits(source: dict, branches: int) -> dict:
    return {'maximum_branch_count': branches, 'maximum_model_requests': source['maximum_model_requests'],
        'maximum_network_requests': source['maximum_model_requests'],
        'maximum_prompt_tokens': source['maximum_prompt_tokens'],
        'maximum_completion_tokens': source['maximum_completion_tokens'],
        'maximum_total_tokens': source['maximum_joint_tokens'], 'maximum_tool_calls': source['maximum_tool_calls'],
        'maximum_wall_time': source['maximum_wall_seconds'],
        'maximum_compute_or_cost_budget': source['maximum_provider_wall_seconds']}


def frozen_batch_contracts(root: Path, bindings: list[BoundTask], settings: RemoteModelSettings) -> tuple[list[dict], dict]:
    """Read only the frozen 12 bindings/budgets; no Restore or label audit."""
    plan = yaml.safe_load(checked(root, PLAN_PATH, PLAN_SHA))
    pilot = strict_json(checked(root, PILOT_PATH, PILOT_SHA))
    if len(bindings) != 12 or len(pilot['records']) != 12:
        raise LiveAdmissionDenied('B2_requires_all_frozen_candidates')
    contracts = []
    for binding, frozen, planned in zip(bindings, pilot['records'], plan['candidates']):
        expected = admission_expectations(root, binding, settings)
        if (type(binding) is not BoundTask or expected['candidate_ids'] != (frozen['pilot_candidate_id'],)
                or binding.checkpoint.checkpoint_id != frozen['checkpoint_id']
                or binding.record['source_checkpoint_hash'] != frozen['source_checkpoint_hash']
                or binding.commitment != planned['task_binding_hash']
                or expected['worker_id'] != planned['source_worker_id'] or expected['endpoint'] != planned['endpoint']):
            raise LiveAdmissionDenied('B2_frozen_candidate_binding_or_worker_mismatch')
        state = strict_json((binding.checkpoint.checkpoint_path / 'manifest.json').read_bytes())['runtime_state']['budget_state']
        calls = state['max_model_calls'] - state['model_calls_used']
        tokens = state['max_tokens'] - state['prompt_tokens_used'] - state['completion_tokens_used']
        wall = state['max_latency_seconds'] - state['latency_seconds_used']
        per = {'maximum_model_requests': calls, 'maximum_prompt_tokens': min(tokens, calls * 8192),
            'maximum_completion_tokens': min(tokens, calls * 1024), 'maximum_joint_tokens': tokens,
            'maximum_tool_calls': state['max_tool_calls'] - state['tool_calls_used'],
            'maximum_wall_seconds': wall, 'maximum_provider_wall_seconds': wall}
        actions = tuple(a for a in ('CONTINUE', 'REPLAN', 'RETRY') if frozen['action_applicability'][a]['status'] == 'APPLICABLE')
        if per != planned['per_branch_upper_bounds'] or actions != tuple(planned['action_order']):
            raise LiveAdmissionDenied('B2_frozen_source_budget_or_action_mismatch')
        group = {k: v * len(actions) for k, v in per.items()}
        contracts.append({'expected': expected, 'actions': actions, 'limits': _limits(group, len(actions)),
            'source_checkpoint_hash': frozen['source_checkpoint_hash'],
            'taskspec_hash': binding.record['taskspec_hash'], 'verifier_hash': binding.record['verifier_content_hash']})
    return contracts, _limits(plan['aggregate_source_ceilings'], 27)


def _validate_limits(limits: dict, ceilings: dict) -> None:
    if set(limits) != set(ceilings):
        raise LiveAdmissionDenied('B2_explicit_complete_budget_required')
    for key, cap in ceilings.items():
        value = limits[key]
        if (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
                or value <= 0 or value > cap or (key in _INTEGER_LIMITS and type(value) is not int)):
            raise LiveAdmissionDenied('B2_budget_exceeds_source_or_invalid:' + key)
    if limits['maximum_branch_count'] != 27 or limits['maximum_network_requests'] != limits['maximum_model_requests']:
        raise LiveAdmissionDenied('B2_frozen_branch_or_network_count_mismatch')
    if limits['maximum_total_tokens'] > limits['maximum_prompt_tokens']+limits['maximum_completion_tokens']:
        raise LiveAdmissionDenied('B2_joint_component_budget_inconsistent')


@dataclass(frozen=True)
class BatchApproval:
    proof: bytes

    @property
    def digest(self) -> str:
        return canonical_hash(strict_json(self.proof))


def make_batch_approval(*, root: Path, bindings: list[BoundTask], settings: RemoteModelSettings, approval_reference: str,
                        run_id: str, limits: dict, confirm_b2: bool = False,
                        allow_unknown_engineering: bool = False) -> BatchApproval:
    """Called only for a separately approved B2. Part A never confirms live B2."""
    if confirm_b2 is not True or not approval_reference.strip() or not run_id.strip():
        raise LiveAdmissionDenied('separate_explicit_B2_user_confirmation_required')
    contracts, ceilings = frozen_batch_contracts(root, bindings, settings)
    from .standing_authorization import approved_batch_ceilings
    ceilings = approved_batch_ceilings(root, approval_reference, ceilings)
    _validate_limits(limits, ceilings)
    now = datetime.now(timezone.utc)
    document = {'schema_version': 1, 'scope': BATCH_SCOPE, 'approval_mode': user.MODE,
        'approval_reference': approval_reference, 'run_id': run_id,
        'authorization_nonce': hashlib.sha256((BATCH_SCOPE + '\0' + approval_reference).encode()).hexdigest(),
        'issued_at': now.isoformat(), 'expires_at': (now + timedelta(seconds=limits['maximum_wall_time'])).isoformat(),
        'contracts': contracts, 'limits': limits, 'repository_commit': contracts[0]['expected']['repository_commit'],
        'pilot_manifest_sha256': PILOT_SHA, 'plan_sha256': PLAN_SHA,
        'formal_experiment': False, 'research_dataset_eligible': False}
    if allow_unknown_engineering:
        # This is a sealed, batch-specific policy extension. The legacy default
        # and independently signed production path remain strict.
        from .standing_authorization import load_standing_grant
        grant = load_standing_grant(root, approval_reference=approval_reference)
        document['runtime_version_policy'] = grant['runtime_version_policy']
    return BatchApproval(canonical_bytes(document))


def open_batch_user_session(*, root: Path, bindings: list[BoundTask], settings: RemoteModelSettings, approval: BatchApproval,
                            approval_reference: str, run_id: str) -> FrozenBatchSession:
    """Production factory: no injectable ledger/verifier, no default approval."""
    require_clean_worktree(root)
    if type(approval) is not BatchApproval or not approval_reference.strip():
        raise LiveAdmissionDenied('explicit_B2_approval_required')
    d = strict_json(approval.proof)
    contracts, ceilings = frozen_batch_contracts(root, bindings, settings)
    from .standing_authorization import approved_batch_ceilings
    ceilings = approved_batch_ceilings(root, approval_reference, ceilings)
    _validate_limits(d['limits'], ceilings)
    policy_fields = set()
    if 'runtime_version_policy' in d:
        from .standing_authorization import load_standing_grant
        grant = load_standing_grant(root, approval_reference=approval_reference)
        if d['runtime_version_policy'] != grant['runtime_version_policy']:
            raise LiveAdmissionDenied('B2_runtime_policy_not_approved')
        policy_fields.add('runtime_version_policy')
    if (set(d) != {'schema_version','scope','approval_mode','approval_reference','run_id','authorization_nonce',
            'issued_at','expires_at','contracts','limits','repository_commit','pilot_manifest_sha256','plan_sha256',
            'formal_experiment','research_dataset_eligible'} | policy_fields
            or type(d['schema_version']) is not int or d['schema_version'] != 1 or d['scope'] != BATCH_SCOPE
            or d['approval_mode'] != user.MODE or d['approval_reference'] != approval_reference or d['run_id'] != run_id
            or d['contracts'] != json.loads(canonical_bytes(contracts))
            or d['repository_commit'] != contracts[0]['expected']['repository_commit']
            or d['pilot_manifest_sha256'] != PILOT_SHA or d['plan_sha256'] != PLAN_SHA
            or d['formal_experiment'] is not False or d['research_dataset_eligible'] is not False
            or d['authorization_nonce'] != hashlib.sha256((BATCH_SCOPE+'\0'+approval_reference).encode()).hexdigest()
            or not 0 < (_date(d['expires_at'])-_date(d['issued_at'])).total_seconds() <= d['limits']['maximum_wall_time'] + 1e-6
            or not _date(d['issued_at']) <= datetime.now(timezone.utc) < _date(d['expires_at'])):
        raise LiveAdmissionDenied('B2_confirmation_commit_scope_or_validity_mismatch')
    ledger = user._open_local_ledger()
    ledger.claim_record(d['authorization_nonce'], approval.digest)
    # A different approval reference cannot quietly reuse the same Run identity.
    ledger.claim_record(BATCH_SCOPE+'\0run\0'+run_id, approval.digest)
    return FrozenBatchSession(_FACTORY, root, bindings, settings, approval, ledger)


class BatchCheckpointVerifier:
    """Child receipt derives authority only from one already consumed parent."""
    def __init__(self, batch: FrozenBatchSession, index: int, envelope: ApprovalEnvelope) -> None:
        self.batch, self.index, self.digest = batch, index, envelope.authorization.digest

    def assert_current(self) -> None:
        self.batch.check()
        active = self.batch.active
        if active is None or active['index'] != self.index or active.get('verifier') is not self:
            raise LiveAdmissionDenied('B2_child_not_registered_or_already_finished')
        if active.get('session') is not None and (
                active['session'].maximum_total_tokens != self.batch.document['contracts'][self.index]['limits']['maximum_total_tokens']
                or active['session'].authorization.digest != self.digest):
            raise LiveAdmissionDenied('B2_child_budget_or_authorization_modified')
        expected = admission_expectations(self.batch.root, self.batch.bindings[self.index], self.batch.settings)
        if strict_json(canonical_bytes(expected)) != self.batch.document['contracts'][self.index]['expected']:
            raise LiveAdmissionDenied('B2_child_commit_binding_changed')

    def verify(self, envelope: ApprovalEnvelope) -> bool:
        self.assert_current()
        if envelope.authorization.digest != self.digest:
            raise LiveAdmissionDenied('B2_child_approval_changed')
        return True


class FrozenBatchSession:
    """Sequential CP admission with whole-CP reservations and a durable parent.

    Unknown/failed CPs retain their full reservation. Restart is deliberately
    fail-closed: no implicit batch resume, nonce renewal or repeat of a branch.
    """
    def __init__(self, token: object, root: Path, bindings: list[BoundTask], settings: RemoteModelSettings,
                 approval: BatchApproval, ledger: NonceLedger) -> None:
        if token is not _FACTORY:
            raise LiveAdmissionDenied('B2_production_factory_required')
        self.root, self.bindings, self.settings, self.approval, self.ledger = root, bindings, settings, approval, ledger
        self.document = strict_json(approval.proof)
        self.digest = approval.digest
        self.started = time.monotonic()
        self.used = {k: 0 for k in self.document['limits']}
        self.reserved = {k: 0 for k in self.used}
        self.index = 0
        self.active: dict | None = None
        self.finished: list[dict] = []
        self.closed = self.failed = False
        self.lock = threading.RLock()

    def check(self) -> None:
        require_clean_worktree(self.root)
        self.ledger.validate_storage()
        user._check_store()
        if self.closed or self.failed or canonical_hash(self.document) != self.digest or self.approval.digest != self.digest:
            raise LiveAdmissionDenied('B2_batch_closed_failed_or_modified')
        if (not _date(self.document['issued_at']) <= datetime.now(timezone.utc) < _date(self.document['expires_at'])
                or time.monotonic()-self.started >= self.document['limits']['maximum_wall_time']):
            self.abort()
            raise LiveAdmissionDenied('B2_batch_expired_or_wall_exhausted')
        checked(self.root, PLAN_PATH, PLAN_SHA)
        checked(self.root, PILOT_PATH, PILOT_SHA)

    def open_checkpoint(self, candidate_id: str, *, b0_receipt: bytes, server_evidence: bytes
                        ) -> tuple[AuthorizationSession, ServerIdentityEvidence, user.UserReviewedSSHIdentityVerifier]:
        with self.lock:
            try:
                self.check()
                if self.active is not None or self.index >= 12:
                    raise LiveAdmissionDenied('B2_CP_replay_or_concurrent_admission')
                contract = self.document['contracts'][self.index]
                if contract['expected']['candidate_ids'] != [candidate_id]:
                    raise LiveAdmissionDenied('B2_candidate_outside_scope_or_order')
                binding = self.bindings[self.index]
                expected = admission_expectations(self.root, binding, self.settings)
                if strict_json(canonical_bytes(expected)) != contract['expected']:
                    raise LiveAdmissionDenied('B2_current_child_binding_changed')
                receipt = strict_json(b0_receipt)
                validate_b0_receipt(receipt, expected)
                now = datetime.now(timezone.utc)
                if not 0 <= (now-_date(receipt['completed_at'])).total_seconds() <= 3600:
                    raise LiveAdmissionDenied('B2_B0_receipt_stale')
                evidence = user.decode_user_server_evidence(server_evidence)
                server = user.UserReviewedSSHIdentityVerifier(self.root, self.settings, expected['worker_id'],
                    allow_unknown_vllm_version=self.allows_unknown_engineering)
                tls, _ = tls_metadata(self.settings)
                verify_server_identity(evidence, server, configuration_identity(self.settings, expected['worker_id']), tls['ca_sha256'], now)
                if not 0 <= (now-_date(evidence.observed_at)).total_seconds() <= 600:
                    raise LiveAdmissionDenied('B2_requires_fresh_CP_server_identity')
                reserve = contract['limits']
                for key in reserve:
                    if self.used[key]+reserve[key] > self.document['limits'][key]+1e-8:
                        raise LiveAdmissionDenied('B2_cumulative_budget_cannot_reserve_CP:'+key)
                self.reserved = dict(reserve)
                wall = min(reserve['maximum_wall_time'], self.document['limits']['maximum_wall_time']-(time.monotonic()-self.started))
                limit_names = ('maximum_branch_count','maximum_model_requests','maximum_network_requests',
                    'maximum_prompt_tokens','maximum_completion_tokens','maximum_compute_or_cost_budget')
                nonce = hashlib.sha256((self.document['authorization_nonce']+'\0'+candidate_id).encode()).hexdigest()
                auth = LiveGateAuthorization(**expected, approval_id=nonce, approval_scope=CP_SCOPE,
                    approved_by='explicit_user_chat_confirmation', issued_at=now.isoformat(),
                    expires_at=min(_date(self.document['expires_at']),now+timedelta(seconds=3600)).isoformat(),
                    permitted_actions=tuple(contract['actions']), maximum_wall_time=wall,
                    **{k:reserve[k] for k in limit_names}, compute_budget_unit='provider_wall_seconds',
                    allowed_network_destinations=(origin(expected['endpoint']),), authorization_nonce=nonce)
                proof = canonical_bytes({'parent_digest':self.digest,'candidate_index':self.index,
                    'authorization_payload':asdict(auth),'b0_sha256':hashlib.sha256(b0_receipt).hexdigest(),
                    'server_sha256':hashlib.sha256(server_evidence).hexdigest()})
                envelope = ApprovalEnvelope(auth,proof)
                verifier = BatchCheckpointVerifier(self,self.index,envelope)
                self.active = {'index':self.index,'verifier':verifier}
                session = AuthorizationSession(envelope,verifier=verifier,ledger=self.ledger,expected=expected,
                    maximum_total_tokens=reserve['maximum_total_tokens'],utc_clock=lambda:datetime.now(timezone.utc))
                self.active['session'] = session
                from .live_pilot_admission import _register_frozen_batch_session
                _register_frozen_batch_session(session,verifier,self.ledger,evidence,tuple(contract['actions']))
                return session,evidence,server
            except BaseException:
                self.abort()
                raise

    def finish_checkpoint(self, session: AuthorizationSession, rows: list[dict]) -> None:
        with self.lock:
            try:
                self.check()
                contract = self.document['contracts'][self.index]
                if (self.active is None or self.active.get('session') is not session or session.failed or session.closed
                        or [r['action'] for r in rows] != contract['actions']
                        or set(contract['actions']) != session.branches):
                    raise LiveAdmissionDenied('B2_incomplete_or_failed_CP')
                session.check()
                for row in rows:
                    if (row['candidate_id'] != contract['expected']['candidate_ids'][0]
                            or row['checkpoint_id'] != contract['expected']['checkpoint_ids'][0]
                            or row['worker_id'] != contract['expected']['worker_id']
                            or row['status'] in ('INFRASTRUCTURE_CENSORING','UNVERIFIABLE')
                            or row.get('source_unchanged') is not True or row.get('client_closed') is not True
                            or row.get('six_hashes_match') is not True or row.get('cleanup_errors')
                            or row.get('usage_complete') is not True):
                        raise LiveAdmissionDenied('B2_CP_identity_integrity_audit_or_cleanup_failure')
                actual = {'maximum_branch_count':len(rows),'maximum_model_requests':session.model_requests,
                    'maximum_network_requests':session.requests,'maximum_prompt_tokens':session.prompt_tokens,
                    'maximum_completion_tokens':session.completion_tokens,
                    'maximum_total_tokens':session.prompt_tokens+session.completion_tokens,
                    'maximum_tool_calls':sum(r['tool_calls'] for r in rows),
                    'maximum_wall_time':session.clock()-session.started,
                    'maximum_compute_or_cost_budget':session.compute_seconds}
                for key,value in actual.items():
                    if (isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value)
                            or value<0 or value>self.reserved[key]+1e-8):
                        raise LiveAdmissionDenied('B2_CP_usage_exceeds_reservation:'+key)
                if (sum(r['model_requests'] for r in rows) != session.model_requests
                        or sum(r['prompt_tokens'] for r in rows) != session.prompt_tokens
                        or sum(r['completion_tokens'] for r in rows) != session.completion_tokens):
                    raise LiveAdmissionDenied('B2_CP_provider_usage_lineage_mismatch')
                for key,value in actual.items():self.used[key]+=value
                session.close()
                self.finished.append({'candidate_id':contract['expected']['candidate_ids'][0],
                    'session':session.receipt(),'actual':actual})
                self.index+=1
                self.active=None
                self.reserved={k:0 for k in self.reserved}
            except BaseException:
                self.abort()
                raise

    def abort(self) -> None:
        was_failed=self.failed
        self.failed=True
        if not was_failed and self.active and self.active.get('session') is not None:self.active['session'].abort()

    def close(self) -> None:
        if self.index != 12:self.abort()
        if self.active and self.active.get('session') is not None:self.active['session'].close()
        self.closed=True

    def receipt(self) -> dict:
        return {'parent_digest':self.digest,'run_id':self.document['run_id'],'completed_CP_count':self.index,
            'used':dict(self.used),'reserved_unknown_or_active_CP':dict(self.reserved),
            'finished':list(self.finished),'closed':self.closed,'failed':self.failed,
            'active_session':self.active['session'].receipt() if self.active and self.active.get('session') else None,
            'automatic_resume_or_retry':False,'formal_experiment':False,'research_dataset_eligible':False}

    @property
    def allows_unknown_engineering(self) -> bool:
        # check() verifies the full parent digest before this policy is consumed.
        return self.document.get('runtime_version_policy') == 'ALLOW_UNKNOWN_ENGINEERING_ONLY'
