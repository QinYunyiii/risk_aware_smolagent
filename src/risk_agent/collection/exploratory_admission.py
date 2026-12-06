"""Finite saved-Source batch admission, using the existing ledger and quota.

No live approval is distributed with this code. The only production constructor
requires an explicit batch confirmation and a clean, frozen commit. Fixtures use
an isolated ledger and cannot become production sessions.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.live_gate_authorization import (
    AuthorizationSession, ApprovalEnvelope, LiveGateAuthorization, LiveAdmissionDenied, NonceLedger, origin)
from risk_agent.intervention.live_preflight import configuration_identity, git_head, require_clean_worktree
from risk_agent.intervention.standing_authorization import DurableQuota
from .exploratory_contract import SourceCaseBinding, MANIFEST, load_contract, sha
from .exploratory_clock import AuthorizationClock

SCOPE = 'GATE_EXPANSION_TASK_SOURCE_CONTINUE'
_FACTORY = object()


def expectations(root: Path, binding: SourceCaseBinding, settings: Any, commit: str) -> dict:
    binding.validate(root)
    ident = configuration_identity(settings, binding.case.worker_id)
    return dict(repository_commit=commit, pilot_manifest_sha256=binding.cohort_manifest_sha256,
                candidate_ids=(binding.case.task.task_id,), checkpoint_ids=binding.checkpoint_ids,
                binding_hash=binding.commitment,
                **{k: ident[k] for k in ('model_id','model_version','endpoint','endpoint_id','worker_id',
                                       'prompt_version','generation_config_hash','sdk_version','smolagents_version')})


class ExpansionTaskVerifier:
    def __init__(self, batch: ExpansionBatchSession, index: int, envelope: ApprovalEnvelope) -> None:
        self.batch, self.index, self.digest = batch, index, envelope.authorization.digest

    def assert_current(self) -> None:
        self.batch.check()
        a = self.batch.active
        if not a or a['index'] != self.index or a['verifier'] is not self:
            raise LiveAdmissionDenied('expansion_task_not_active')
        session = a.get('session')
        if session and (session.authorization.digest != self.digest or session.maximum_total_tokens != 50000):
            self.batch.abort()
            raise LiveAdmissionDenied('expansion_task_budget_or_identity_changed')

    def verify(self, envelope: ApprovalEnvelope) -> bool:
        self.assert_current()
        return envelope.authorization.digest == self.digest


class ExpansionBatchSession:
    def __init__(self, token: object, *, root: Path, output: Path, run_id: str, settings: Any,
                 approval_reference: str, ledger: NonceLedger, offline: bool,
                 clock=time.monotonic) -> None:
        if token is not _FACTORY:
            raise LiveAdmissionDenied('expansion_production_factory_required')
        self.root, self.settings, self.run_id, self.ledger = root.resolve(), settings, run_id, ledger
        self.output = output
        self.offline, self.reference, self.clock = offline, approval_reference, clock
        self.config, self.manifest, cases = load_contract(self.root)
        self._contract_digest = canonical_hash(self.manifest)
        self.commit, self.started = git_head(self.root), clock()
        self.bindings = [SourceCaseBinding(c, run_id, sha(self.root/MANIFEST)) for c in cases]
        self._binding_commitments = tuple(b.commitment for b in self.bindings)
        self.digest = canonical_hash({'commit':self.commit,'manifest':sha(self.root/MANIFEST),
            'bindings':[b.commitment for b in self.bindings], 'reference':approval_reference,
            'run_id':run_id,'offline_fixture':offline})
        ledger.claim_record('expansion48:approval:'+approval_reference, self.digest)
        ledger.claim_record('expansion48:run:'+run_id, self.digest)
        self.quota = DurableQuota(output/'batch_quota.json', limits=self.manifest['budget']['total'], scope=self.digest)
        self.active: dict | None = None
        self.index = 0
        self.closed = self.failed = False

    def check(self) -> None:
        self.ledger.validate_storage()
        if self.closed or self.failed or self.clock()-self.started >= 50700:
            if not self.failed:self.abort()
            raise LiveAdmissionDenied('expansion_batch_closed_failed_or_expired')
        if tuple(b.commitment for b in self.bindings) != self._binding_commitments:
            self.abort()
            raise LiveAdmissionDenied('expansion_candidate_order_or_binding_changed')
        if (canonical_hash(self.manifest) != self._contract_digest or canonical_hash({
                'commit':self.commit,'manifest':self.bindings[0].cohort_manifest_sha256,
                'bindings':[b.commitment for b in self.bindings], 'reference':self.reference,
                'run_id':self.run_id,'offline_fixture':self.offline}) != self.digest):
            self.abort()
            raise LiveAdmissionDenied('expansion_parent_scope_modified')
        if not self.offline:
            require_clean_worktree(self.root)
        if git_head(self.root) != self.commit or sha(self.root/MANIFEST) != self.bindings[0].cohort_manifest_sha256:
            self.abort()
            raise LiveAdmissionDenied('expansion_commit_or_manifest_changed')

    def open_task(self, task_id: str, *, prerequisites: dict | None = None) -> tuple[SourceCaseBinding, AuthorizationSession]:
        try:
            self.check()
            if self.active or self.index >= 48 or self.bindings[self.index].case.task.task_id != task_id:
                raise LiveAdmissionDenied('expansion_task_out_of_order_or_replayed')
            binding = self.bindings[self.index]
            if not self.offline:
                from .exploratory_preflight import ExpansionPreflight
                preflight = getattr(self,'_preflight',None)
                if type(preflight) is not ExpansionPreflight or preflight.batch is not self:
                    raise LiveAdmissionDenied('expansion_live_preflight_producer_required')
                preflight.verify_task_receipt(binding,prerequisites)
            expected = expectations(self.root, binding, self.settings, self.commit)
            self.quota.reserve(task_id, self.manifest['budget']['per_task'])
            def clock_failure():
                self.abort()
                if self.active and self.active.get('session'):
                    self.active['session'].abort()
            task_clock = AuthorizationClock(self.output/'authorization_clocks'/f'{self.index:02d}.jsonl',
                monotonic=self.clock, utc=lambda: datetime.now(timezone.utc), on_failure=clock_failure)
            now = task_clock()
            nonce = hashlib.sha256((self.digest+':'+task_id).encode()).hexdigest()
            authorization = LiveGateAuthorization(**expected, approval_id=nonce, approval_scope=SCOPE,
                approved_by='offline_fixture' if self.offline else 'explicit_user_batch_confirmation',
                issued_at=now.isoformat(), expires_at=(now+timedelta(seconds=900)).isoformat(),
                permitted_actions=('CONTINUE',), maximum_branch_count=1, maximum_model_requests=10,
                maximum_network_requests=10, maximum_prompt_tokens=50000, maximum_completion_tokens=10240,
                maximum_wall_time=min(900,50700-(self.clock()-self.started)),
                maximum_compute_or_cost_budget=900, compute_budget_unit='provider_wall_seconds',
                allowed_network_destinations=(origin(expected['endpoint']),), authorization_nonce=nonce)
            envelope = ApprovalEnvelope(authorization, self.digest.encode())
            grant_path = self.output/'authorization_clocks'/f'{self.index:02d}.grant.json'
            with grant_path.open('x', encoding='utf-8') as stream:
                json.dump({'grant_digest':authorization.digest,'issued_at':authorization.issued_at,
                    'expires_at':authorization.expires_at,'maximum_wall_time':authorization.maximum_wall_time,
                    'clock_profile':'utc-monotonic-high-water-v1'}, stream, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            verifier = ExpansionTaskVerifier(self, self.index, envelope)
            self.active = {'index':self.index,'verifier':verifier,'binding':binding,'phase':'source',
                           'prerequisites':prerequisites}
            session = AuthorizationSession(envelope, verifier=verifier, ledger=self.ledger,
                expected=expected, maximum_total_tokens=50000, clock=self.clock, utc_clock=task_clock)
            self.active['session'] = session
            return binding, session
        except BaseException:
            self.abort()
            raise

    def assert_adapter(self, binding, session, phase: str) -> None:
        self.check()
        a = self.active
        if not a or a['binding'] is not binding or a['session'] is not session or a['phase'] != phase:
            raise LiveAdmissionDenied('expansion_adapter_not_sealed_to_task_phase')
        if not self.offline and self._preflight._proof_hash(a['prerequisites']) != self._preflight._receipt_hashes.get(binding.case.task.task_id):
            self.abort()
            raise LiveAdmissionDenied('expansion_sealed_prerequisite_changed')
        session.check()

    def enter_continue(self, binding, session, primary_id: str) -> None:
        self.assert_adapter(binding,session,'source')
        if primary_id != binding.checkpoint_ids[0]:
            self.abort()
            raise LiveAdmissionDenied('expansion_primary_id_changed')
        session.begin_branch(binding.case.task.task_id, primary_id, 'CONTINUE')
        self.active['phase'] = 'reference_continue'

    def finish_task(self, session: AuthorizationSession, *, tool_calls: int, wall: float) -> None:
        if not self.active or self.active['session'] is not session or session.failed:
            self.abort()
            raise LiveAdmissionDenied('expansion_failed_or_unregistered_task')
        # Deadline overshoot, including local capture and verification, is not free.
        actual = dict(model_requests=session.model_requests,prompt_tokens=session.prompt_tokens,
            completion_tokens=session.completion_tokens,joint_tokens=session.prompt_tokens+session.completion_tokens,
            tool_calls=tool_calls,task_wall_seconds=wall,provider_wall_seconds=session.compute_seconds)
        try:self.quota.settle(self.active['binding'].case.task.task_id, actual)
        except BaseException:
            self.abort()
            raise
        session.close()
        self.active = None
        self.index += 1

    def abort(self) -> None:
        self.failed = True
        self.quota.stop()

    def close(self) -> None:
        if self.active or self.index != 48:
            self.abort()
        self.closed = True


def open_expansion_batch(*, root: Path, output: Path, run_id: str, settings: Any,
                         approval_reference: str, confirm_live_batch: bool = False,
                         offline_ledger: NonceLedger | None = None, clock=time.monotonic) -> ExpansionBatchSession:
    offline = offline_ledger is not None
    if not offline:
        if confirm_live_batch is not True or not approval_reference.strip():
            raise LiveAdmissionDenied('new_explicit_48_task_batch_confirmation_required')
        require_clean_worktree(root)
        acceptance = json.loads((root/'docs/phase2/audits/exploratory_trajectory_offline_acceptance_v3.json').read_text())
        if acceptance.get('status') != 'PASS' or acceptance.get('manifest_sha256') != sha(root/MANIFEST):
            raise LiveAdmissionDenied('expansion_current_offline_acceptance_required')
        from risk_agent.intervention.user_confirmed_admission import _open_local_ledger
        ledger = _open_local_ledger()
    else:
        if confirm_live_batch:
            raise LiveAdmissionDenied('fixture_cannot_claim_live_authority')
        ledger = offline_ledger
    return ExpansionBatchSession(_FACTORY, root=root, output=output, run_id=run_id, settings=settings,
        approval_reference=approval_reference, ledger=ledger, offline=offline, clock=clock)
