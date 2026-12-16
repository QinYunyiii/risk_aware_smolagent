"""One C4 parent using the existing nonce, quota, clock and Session machinery."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

from smolagents.memory import ActionStep

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.collection.day5_gate import checkpoint_inventory
from risk_agent.intervention.live_gate_authorization import (
    AuthorizationSession, LiveGateAuthorization, ApprovalEnvelope, NonceLedger, origin, _date)
from risk_agent.intervention.live_preflight import git_head, require_clean_worktree, configuration_identity
from risk_agent.intervention.model_backed_runner import write_json
from risk_agent.intervention.operator_trust_store import strict_json
from risk_agent.intervention.standing_authorization import DurableQuota
from risk_agent.intervention.user_confirmed_admission import require_user_confirmation_witness, _open_local_ledger
from risk_agent_d91.time_evidence import TimeEvidenceSession
from risk_agent_d93.admission import ClockBridge
from risk_agent_epr.integration.proposal import prospective_task
from risk_agent_epr.integration.controller import frozen_binding
from risk_agent_epr.integration.budget import LIMITS, SOURCE_LIMITS
from .contracts import (BASE, MANIFEST, ACCEPTANCE, ROLE, D19, epr_phase, order_for,
    PREFLIGHT_LIMITS, require, sha, bindings, validate_grant, receipt_scope, checkpoint_slot,
    C4, C6, pilot_protocol, remote_protocol, c6_protocol, registered_protocol)

_FACTORY = object()




class D10CSessionVerifier:
    """Required by native AuthorizationSession; a JSON cannot supply this parent."""
    def __init__(self, parent, digest, phase, *, token=None):
        require(token is _FACTORY and type(parent) is SingleTaskParent, 'verifier_requires_trusted_parent_factory')
        self.parent, self.digest, self.phase = parent, digest, phase

    def assert_current(self):
        self.parent.check()
        if self.phase != 'parent':
            require(self.parent.active is not None and self.parent.active['name'] == self.phase,
                    'child_outside_active_parent_phase')

    def verify(self, envelope):
        self.assert_current()
        return envelope.authorization.digest == self.digest and envelope.proof == self.parent.digest.encode()


class SingleTaskParent:
    def __init__(self, token, *, root, directory, manifest, raw_manifest, grant,
                 witness, ledger, offline, clock=time.monotonic, sample=None, protocol=C4):
        require(token is _FACTORY, 'trusted_factory_required')
        self.root, self.output = root.resolve(), directory.resolve()
        self.protocol = registered_protocol(protocol)
        self.manifest, self.manifest_sha = json.loads(json.dumps(manifest)), hashlib.sha256(raw_manifest).hexdigest()
        self.grant, self.offline, self.witness = dict(grant), offline, witness
        self.ledger, self.clock, self.commit = ledger, clock, git_head(root)
        self.settings = RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
        self.reference, self.run_id = grant['reference'], manifest['run_id']
        self.digest = receipt_scope(grant)
        self.started = clock(); self.task_started = None
        self.failed = self.closed = False; self.active = None; self.source = None
        self.receipts = []; self._phase_names = []; self.checkpoint = None; self.pair = None
        self.preflight = None; self.proof = None; self.session = None
        self._settlement = None
        self.slot = checkpoint_slot(manifest,protocol=self.protocol)
        self.context_meter = None
        self.renderer_lease = None
        self.current_context_identity = None
        self.claim_progress = {}
        if pilot_protocol(protocol):
            from .pilot import instance
            task, self.contract, fault, _ = instance(root, manifest['slot'], protocol=protocol)
            require(canonical_hash(task_to_dict(task)) == manifest['task']['task_spec_hash'], 'pilot_task_binding')
        else:
            task, self.contract, fault, _ = prospective_task(root)
        self.task, self.fault = task, fault
        self._manifest_seal = canonical_hash(self.manifest)
        self._grant_seal = canonical_hash(self.grant)
        self._task_seal = canonical_hash(task_to_dict(task))
        self._scope = (self.root, self.output, self.offline, self.clock, self.ledger, self.witness, self.commit, self.protocol)
        self._dependencies = dict(manifest['dependencies'])
        self._private_dependencies = dict(manifest['private_evidence_dependencies'])
        # Every scope check precedes nonce claims and output creation.
        self.check(initial=True)
        try:
            self._initialize_storage(sample)
        except BaseException as exc:
            if self.protocol is C4:
                raise
            from risk_agent_epr.integration.recorder import CandidateAuditFailure
            failure = CandidateAuditFailure()
            failure.set_primary(exc,'admission.initialize')
            failure.attempt('admission.abort',self.abort)
            def persist():
                self.output.parent.mkdir(parents=True,exist_ok=True)
                write_json(self.output.parent/(self.run_id+'.admission_failure.json'),dict(
                    status='BLOCKED',run_id=self.run_id,grant_digest=self.digest,
                    claim_progress=self.claim_progress,authorization_reusable=False,
                    primary_exception=failure.primary,secondary_errors=failure.audit_errors))
            failure.attempt('admission.failure_receipt',persist)
            failure.raise_if_failed()
            raise

    def _initialize_storage(self, sample):
        approval = self.reference + ':' + self.run_id if pilot_protocol(self.protocol) else self.reference
        for kind,value in (('approval',approval),('nonce',self.grant['nonce']),('run',self.run_id)):
            self.claim_progress[kind] = 'attempting'
            self.ledger.claim_record(self.protocol.namespace+':'+kind+':'+value,self.digest)
            self.claim_progress[kind] = 'claimed'
        self.output.mkdir(parents=True, exist_ok=False, mode=0o700)
        self.quota = DurableQuota(self.output/'task_quota.json', limits=self.manifest['budget']['cohort_maximum'], scope=self.digest)
        self.preflight_quota = DurableQuota(self.output/'preflight_quota.json', limits=PREFLIGHT_LIMITS, scope=self.digest)
        if remote_protocol(self.protocol):
            self.renderer_quota = DurableQuota(self.output/'renderer_quota.json',limits=dict(ssh=1),scope=self.digest)
        self.time_context = TimeEvidenceSession(ledger=self.ledger, directory=self.output/'clock_domain', sample=sample)
        self.utc = ClockBridge(self.time_context, self.output/'shared_clock.jsonl', self.abort)
        self._clock_seal = (self.time_context, self.utc)
        parent_caps = self.manifest['budget']['cohort_maximum']
        self.session = self._session('parent',dict(model_requests=parent_caps['model_requests'],
            joint_tokens=parent_caps['joint_tokens'],wall_seconds=15450),'GATE_D10C_SINGLE_TASK',self.grant['actions'])
        self._root_snapshot = self._snapshot(self.session)
        self._root_identity = self.session
        write_json(self.output/'parent_receipt.json', dict(schema=self.protocol.grant_schema,
            grant=self.grant, grant_digest=self.digest, confirmation_sha256=None if self.offline else
            self.witness.record['delegation_event_sha256' if 'delegation_sha256' in self.grant else 'source_message_sha256'],
            evidence_role=ROLE if self.offline else self.grant['evidence_role'],
            research_dataset_eligible=False))

    @staticmethod
    def _snapshot(session):
        return (session.requests, session.model_requests, session.prompt_tokens, session.completion_tokens,
                session.compute_seconds, session.started, session.maximum_total_tokens)

    def check(self, initial=False):
        try:
            return self._check(initial=initial)
        except BaseException:
            self.abort()
            raise

    def _check(self, initial=False):
        require(not self.failed and not self.closed, 'parent_stopped')
        require(self._scope == (self.root, self.output, self.offline, self.clock, self.ledger, self.witness, self.commit, self.protocol)
            and canonical_hash(self.manifest) == self._manifest_seal
            and canonical_hash(self.grant) == self._grant_seal
            and canonical_hash(task_to_dict(self.task)) == self._task_seal, 'parent_scope_changed')
        require(git_head(self.root) == self.commit, 'HEAD_changed')
        require(self.slot == checkpoint_slot(self.manifest,protocol=self.protocol)
            and self.contract.digest == self.manifest['task']['answer_contract_hash']
            and canonical_hash(self.fault) == self.manifest['task']['fault_config_hash'], 'task_contract_or_fault_changed')
        if hasattr(self, 'bindings'):
            b = self.binding
            require(len(self.bindings) == 1 and b.case.task is self.task
                and b.case.fault_case is self.fault and b.case.worker_id == 'worker-0'
                and b.checkpoint_ids == (self.slot,) and b.cohort_manifest_sha256 == self.manifest_sha
                and b.case.slot['branch_order'] == list(order_for(self.protocol,self.manifest)), 'binding_scope_changed')
        require(self._dependencies == self.manifest['dependencies']
            and self._private_dependencies == self.manifest['private_evidence_dependencies'], 'dependency_allowlist_changed')
        for path, expected in {**self._dependencies, **self._private_dependencies}.items():
            require(sha(self.root/path) == expected, 'dependency_changed:'+path)
        now = self.utc() if hasattr(self, 'utc') else datetime.now(timezone.utc)
        validate_grant(self.grant, bindings(self.manifest, self.manifest_sha, self.commit, self.settings,protocol=self.protocol),
                       now=now, fixture=self.offline,protocol=self.protocol)
        if not self.offline:
            require_clean_worktree(self.root)
            require(sha(self.root/self.protocol.manifest) == self.manifest_sha, 'manifest_changed')
            record = require_user_confirmation_witness(self.witness, scope_hash=self.digest, now=now)
            require(record['approval_mode'] == self.grant['evidence_role']
                and record.get('delegation_sha256') == self.grant.get('delegation_sha256'), 'witness_mode')
            require(record['reference'] == self.reference and record['final_head'] == self.commit
                and record['manifest_sha256'] == self.manifest_sha
                and record['issued_at'] == self.grant['issued_at']
                and record['expires_at'] == self.grant['expires_at'], 'witness_binding')
            if c6_protocol(self.protocol):
                require(record.get('stage') == self.protocol.stage,'C6_witness_stage')
        if hasattr(self, '_clock_seal'):
            require(self._clock_seal == (self.time_context, self.utc), 'time_domain_changed')
        if self.session is not None:
            if hasattr(self, '_root_identity'):
                require(self.session is self._root_identity, 'parent_session_replaced')
            require(self._counter_ok(self.session, self._root_snapshot) and not self.session.failed,
                    'parent_counters_changed')
        if self.task_started is not None:
            require(0 <= self.clock()-self.task_started < 900, 'parent_task_wall_exhausted')
        if self.active and 'snapshot' in self.active:
            require(self.active['session'] is self.active['session_identity']
                and self.active['session'].authorization.digest == self.active['authorization_digest']
                and canonical_hash(self.active['caps']) == self.active['caps_hash'], 'child_scope_changed')
            require(self._counter_ok(self.active['session'], self.active['snapshot']), 'child_counter_reset')
        if self.source is not None:
            require(canonical_hash(self.source) == self._source_seal, 'source_floor_changed')
        if self.checkpoint is not None:
            require(canonical_hash(self.pair) == self._pair_seal
                and canonical_hash(checkpoint_inventory(self.checkpoint.checkpoint_path)) == self._checkpoint_seal,
                'sealed_checkpoint_changed')
        if hasattr(self, '_preflight_identity'):
            require(self.preflight is self._preflight_identity, 'preflight_producer_replaced')
        if self.proof is not None and hasattr(self, '_proof_seal'):
            require(self._seal_proof(self.proof) == self._proof_seal, 'identity_or_TLS_receipt_changed')
        if c6_protocol(self.protocol) and hasattr(self,'_context_seal'):
            require(self.context_meter is self._context_seal[0]
                and canonical_hash(self.current_context_identity) == self._context_seal[1],
                'C6_context_identity_or_meter_replaced')
            if remote_protocol(self.protocol):
                require(self.renderer_lease is self.renderer_seal and
                    self.context_meter.lease is self.renderer_lease,'remote_meter_lease_replaced')
                self.renderer_seal.check()
        if not initial:
            self.ledger.validate_storage()
        return True

    def _counter_ok(self, session, snapshot):
        if self._snapshot(session) == snapshot:
            return True
        return (self._settlement is not None and self._settlement[0] is session
                and self._snapshot(session) == self._settlement[1])

    def _settle(self, session, function, ticket, usage):
        before = self._snapshot(session)
        after = (*before[:2], before[2]-(ticket['prompt']-usage['prompt']),
            before[3]-(ticket['completion']-usage['completion']),
            before[4]-(ticket['timeout']-usage['elapsed']), *before[5:])
        require(self._settlement is None, 'nested_settlement')
        self._settlement = (session, after)
        try:
            function(ticket, **usage)
        finally:
            self._settlement = None

    def _session(self, name, caps, scope, actions):
        ident = configuration_identity(self.settings, 'worker-0')
        expected = dict(repository_commit=self.commit, pilot_manifest_sha256=self.manifest_sha,
            candidate_ids=(self.task.task_id,), checkpoint_ids=(self.slot,), binding_hash=self.digest,
            **{k: ident[k] for k in ('model_id','model_version','endpoint','endpoint_id','worker_id',
                'prompt_version','generation_config_hash','sdk_version','smolagents_version')})
        nonce = canonical_hash(dict(parent=self.digest, phase=name))
        auth = LiveGateAuthorization(**expected, approval_id=nonce, approval_scope=scope,
            approved_by=ROLE if self.offline else self.reference, issued_at=self.grant['issued_at'],
            expires_at=self.grant['expires_at'], permitted_actions=tuple(actions),
            maximum_branch_count=3 if name == 'parent' else 1,
            maximum_model_requests=caps['model_requests'],
            maximum_network_requests=caps['model_requests']+int(name == 'parent'),
            maximum_prompt_tokens=caps['joint_tokens'], maximum_completion_tokens=caps['model_requests']*1024,
            maximum_wall_time=caps['wall_seconds'], maximum_compute_or_cost_budget=caps['wall_seconds'],
            compute_budget_unit='provider_wall_seconds', allowed_network_destinations=(origin(ident['endpoint']),),
            authorization_nonce=nonce)
        return AuthorizationSession(ApprovalEnvelope(auth, self.digest.encode()),
            verifier=D10CSessionVerifier(self, auth.digest, name, token=_FACTORY), ledger=self.ledger,
            expected=expected, maximum_total_tokens=caps['joint_tokens'], utc_clock=self.utc, clock=self.clock)

    def accept_preflight(self, producer, proof):
        from .preflight import SinglePreflight
        self.check(); require(self.proof is None and producer is self.preflight, 'preflight_replay_or_owner')
        require(type(producer) is SinglePreflight, 'trusted_V2_preflight_producer_required')
        producer.verify(self.binding, proof)
        self.proof = proof
        self._proof_seal = self._seal_proof(proof)
        if c6_protocol(self.protocol):
            self.current_context_identity = producer.context_identity(proof)
            if remote_protocol(self.protocol):
                from .c6_remote_meter import RemoteContextMeter
                lease = proof['renderer_lease']
                require(lease is self.renderer_lease and lease.state == 'READY','remote_preflight_lease_required')
                self.context_meter = RemoteContextMeter(lease)
                if self.protocol is D19:
                    from .d19_roster import cap_meter
                    cap_meter(self.context_meter, self.manifest)
                self.renderer_seal = lease
            elif self.offline:
                from risk_agent_epr.integration.context_budget import fixture_meter
                self.context_meter = fixture_meter()
            else:
                from .c6_renderer import load_local_meter, RendererSeal
                self.context_meter = load_local_meter(self.root,self.manifest['context_identity'])
                self.renderer_seal = RendererSeal(self.root,self.manifest['context_identity'])
            self._context_seal = (self.context_meter,canonical_hash(self.current_context_identity))

    @staticmethod
    def _seal_proof(proof):
        base = (id(proof), id(proof['verifier']), canonical_hash(proof['b0']),
                hashlib.sha256(proof['evidence'].proof).hexdigest())
        if 'renderer_lease' in proof:
            return (*base,id(proof['renderer_lease']),canonical_hash(proof['renderer_lease'].hello))
        return base

    @property
    def binding(self):
        return self.bindings[0]

    def begin_phase(self, name):
        self.check(); require(self.active is None and self.proof is not None, 'preflight_and_single_phase_required')
        self.preflight.verify(self.binding, self.proof)
        expected = ('source', *order_for(self.protocol,self.manifest))
        require(len(self._phase_names) < len(expected) and expected[len(self._phase_names)] == name, 'phase_order_or_replay')
        if name == 'source':
            require(self.source is None, 'source_replay'); caps = dict(SOURCE_LIMITS)
            self.task_started = self.clock()
        else:
            require(self.source is not None and self.checkpoint is not None, 'verified_checkpoint_required')
            require(checkpoint_inventory(self.checkpoint.checkpoint_path) == self.cp_inventory, 'checkpoint_changed')
            caps = {k: LIMITS[k]-self.source[k] for k in LIMITS}
            if epr_phase(self.protocol,name):
                for k, v in dict(model_requests=2, joint_tokens=18432, tool_attempts=5, agent_steps=7).items():
                    caps[k] = min(caps[k], v)
        require(all(v > 0 for v in caps.values()), 'no_phase_budget')
        self.quota.reserve(name, caps)
        self.active = dict(name=name, caps=caps, session=None, adapter=None, pending={}, source_floor=self.source,
                           runtime=None, agent=None, context=None, dynamic_schema=None)
        session = self._session(name, caps, 'GATE_D10C_PHASE', ('CONTINUE' if name == 'source' else 'EPR' if epr_phase(self.protocol,name) else name,))
        self.active['session'] = session; self.active['snapshot'] = self._snapshot(session)
        self.active.update(session_identity=session, authorization_digest=session.authorization.digest,
                           caps_hash=canonical_hash(caps))
        reserve, settle = session.reserve_request, session.settle
        def reserved(**kwargs):
            self.check()
            parent_ticket = self.session.reserve_request(**kwargs)
            self._root_snapshot = self._snapshot(self.session)
            ticket = reserve(**kwargs)
            self.active['snapshot'] = self._snapshot(session)
            self.active['pending'][id(ticket)] = (ticket, parent_ticket)
            return ticket
        def settled(ticket, **kwargs):
            self.check(); pair = self.active['pending'].get(id(ticket))
            require(pair and pair[0] is ticket, 'request_ticket_replay')
            try:
                self._settle(session, settle, ticket, kwargs); self.active['snapshot'] = self._snapshot(session)
                self._settle(self.session, self.session.settle, pair[1], kwargs); self._root_snapshot = self._snapshot(self.session)
                del self.active['pending'][id(ticket)]
            except BaseException:
                self.abort(); raise
        session.reserve_request, session.settle = reserved, settled
        if name != 'source':
            session.begin_branch(self.task.task_id, self.slot, 'EPR' if epr_phase(self.protocol,name) else name)
        self._phase_names.append(name)
        return session

    def phase(self, name, checkpoint_path=None):
        if checkpoint_path is not None:
            require(self.checkpoint is not None and checkpoint_path == self.checkpoint.checkpoint_path, 'wrong_checkpoint')
        return self.begin_phase(name)

    def finish_phase(self, runtime=None, agent=None, *, source_floor=None, cleanup=None, tool_delta=None, wall=None, epr_budget=None):
        self.check(); p = self.active; s = p['session']
        runtime = runtime or p['runtime']; agent = agent or p['agent']
        cleanup = cleanup or p['adapter'].lease.receipt()
        require(cleanup and cleanup['closed'] and not cleanup['cleanup_errors'], 'resource_release_failed')
        require(not p['pending'] and not s.failed, 'usage_unknown_reservation_retained')
        floor = source_floor or dict(model_requests=0, joint_tokens=0, tool_attempts=0, agent_steps=0, wall_seconds=0)
        numbers = [step.step_number for step in agent.memory.steps if isinstance(step, ActionStep)
                   and step.step_number > floor['agent_steps']]
        steps = len(numbers)
        step_events = [dict(number=n, role="ordinary_action") for n in numbers]
        if epr_phase(self.protocol,p['name']):
            require(epr_budget is not None and epr_budget['steps_verified'], 'EPR_native_step_integrity')
            step_events = epr_budget['step_events']
            turns = [r for r in step_events if r['role'] in ('planning', 'final')]
            dispatched = [r for r in step_events if r['role'] == 'controlled']
            steps = len(step_events)
            require(len(turns) == s.model_requests and len(dispatched) == runtime.budget.tool_calls_used-floor['tool_attempts']
                and epr_budget['branch_cost']['agent_steps'] == steps, 'EPR_phase_step_mismatch')
            expected_roles = ["planning", "final"][:s.model_requests]
            require([r["role"] for r in turns] == expected_roles and
                    [r["reference"] for r in turns] == [str(floor["model_requests"]+i+1) for i in range(len(turns))],
                    "EPR_request_step_identity")
            allowed_memory = {r["number"] for r in step_events if r["role"] in ("controlled", "final")}
            require(len(set(numbers)) == len(numbers) and set(numbers) <= allowed_memory
                    and {r["number"] for r in dispatched} <= set(numbers), "EPR_memory_step_identity")
            if epr_budget.get("final_dispatch_completed"):
                final_rows = [r for r in turns if r["role"] == "final"]
                final_memory = [step for step in agent.memory.steps if isinstance(step, ActionStep)
                                and step.step_number > floor['agent_steps'] and step.is_final_answer]
                require(len(final_rows) == len(final_memory) == 1 and
                        final_rows[0]['number'] == final_memory[0].step_number and
                        [call.name for call in final_memory[0].tool_calls or []] == ['final_answer'],
                        'EPR_final_step_identity')
            numbers = [r['number'] for r in step_events]
        require(numbers == list(range(floor['agent_steps']+1, floor['agent_steps']+steps+1)), 'phase_step_sequence')
        cost = dict(model_requests=s.model_requests, joint_tokens=s.prompt_tokens+s.completion_tokens,
            tool_attempts=runtime.budget.tool_calls_used-floor['tool_attempts'], agent_steps=steps,
            wall_seconds=self.clock()-s.started)
        require(runtime.budget.tokens_used-floor['joint_tokens'] == cost['joint_tokens'], 'runtime_session_token_mismatch')
        self.quota.settle(p['name'], cost)
        s.close()
        self.receipts.append(dict(phase=p['name'], cost=cost, step_events=step_events, session=s.receipt(),
            dynamic_schema_hash=p['dynamic_schema'], evidence_role=ROLE if self.offline else 'live_engineering_not_formal'))
        if p['name'] == 'source':
            self.source = dict(cost)
            self._source_seal = canonical_hash(self.source)
        self.active = None
        write_json(self.output/(p['name']+'_receipt.json'), self.receipts[-1])
        return self.receipts[-1]

    def bind_checkpoint(self, checkpoint):
        if isinstance(checkpoint, Path):
            from risk_agent.intervention.model_backed_schema import CheckpointInput
            checkpoint = CheckpointInput(self.slot, checkpoint, self.task)
        self.check(); require(self.active is None and self.source is not None and self.checkpoint is None, 'source_not_settled')
        require(checkpoint.task.task_id == self.task.task_id and checkpoint.checkpoint_id == self.slot
            and canonical_hash(task_to_dict(checkpoint.task)) == self._task_seal, 'checkpoint_task_or_slot')
        self.checkpoint = checkpoint; self.cp_inventory = checkpoint_inventory(checkpoint.checkpoint_path)
        if self.protocol is D19:
            from risk_agent_epr.integration.d19_view import view
            from risk_agent_epr.integration.harness import scoped
            self.pair = scoped(frozen_binding,public_view=view)(checkpoint,self.contract)
        else:
            self.pair = frozen_binding(checkpoint, self.contract)
        require(self.pair['task_spec_hash'] == self.manifest['task']['task_spec_hash']
            and self.pair['answer_contract_hash'] == self.manifest['task']['answer_contract_hash']
            and self.pair['public_task_view_hash'] == self.manifest['task']['public_task_view_hash'], 'checkpoint_contract')
        b = self.pair['source_budget']
        tokens = b['prompt_tokens_used']+b['completion_tokens_used']
        require(b['model_calls_used'] == self.source['model_requests']
            and tokens == self.source['joint_tokens']
            and b['tool_calls_used'] == self.source['tool_attempts'], 'checkpoint_source_accounting')
        self.source_runtime = {**b, 'tokens_used':tokens}
        self._pair_seal = canonical_hash(self.pair)
        self._checkpoint_seal = canonical_hash(self.cp_inventory)
        write_json(self.output/'checkpoint_binding.json', self.pair)

    def abort(self):
        self.failed = True
        if hasattr(self, 'quota'): self.quota.stop()
        if self.session is not None: self.session.failed = True

    def close(self, no_checkpoint=False):
        self.check(); require(self.active is None and self._phase_names == (['source'] if no_checkpoint else ['source', *order_for(self.protocol,self.manifest)]), 'incomplete_pair')
        self.session.close(); self.closed = True


def _open(*, root, directory, manifest, raw_manifest, grant, witness, offline, ledger=None, clock=time.monotonic, sample=None, protocol=C4):
    registered_protocol(protocol)
    from .proposal import manifest_v2
    if protocol is C4:
        require(manifest == manifest_v2(root, code_freeze_commit=manifest['code_freeze_commit']), 'all_frozen_contracts_required')
    elif protocol is C6:
        from .c6_proposal import validate_manifest
        validate_manifest(root,manifest)
    else:
        from .c6_remote_proposal import validate_remote_manifest
        validate_remote_manifest(root,manifest,protocol=protocol)
    settings = RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
    expected = bindings(manifest, hashlib.sha256(raw_manifest).hexdigest(), git_head(root), settings,protocol=protocol)
    validate_grant(grant, expected, now=datetime.now(timezone.utc), fixture=offline,protocol=protocol)
    if not offline:
        require_clean_worktree(root)
        if pilot_protocol(protocol):
            from .pilot_host import require_active_member
            require_active_member(root, manifest, raw_manifest, grant, witness, protocol=protocol)
        require(directory == root.resolve()/manifest['private_output'] and not directory.exists(), 'new_exact_run')
        require_user_confirmation_witness(witness, scope_hash=receipt_scope(grant), now=datetime.now(timezone.utc))
        import subprocess
        subprocess.run(['git','merge-base','--is-ancestor',manifest['code_freeze_commit'],git_head(root)],
                       cwd=root, check=True, capture_output=True)
        for path, expected_sha in manifest['dependencies'].items():
            blob = subprocess.check_output(['git','show',manifest['code_freeze_commit']+':'+path],cwd=root)
            require(hashlib.sha256(blob).hexdigest() == expected_sha, 'code_freeze_blob_mismatch')
        acceptance = strict_json((root/protocol.acceptance).read_bytes())
        require(acceptance['status'] == protocol.acceptance_status
            and acceptance['manifest_sha256'] == hashlib.sha256(raw_manifest).hexdigest(), 'offline_acceptance_required')
        if c6_protocol(protocol):
            if remote_protocol(protocol):
                from .c6_remote_proposal import validate_remote_readiness
                validate_remote_readiness(root,manifest,acceptance,protocol=protocol)
            else:
                from .c6_validation import validate_readiness
                validate_readiness(root,manifest,acceptance)
        require(ledger is None, 'no_configurable_production_ledger')
        ledger = _open_local_ledger()
    else:
        require(grant['evidence_role'] == ROLE and witness is None and type(ledger) is NonceLedger
            and ledger.path.name.startswith('fixture_'), 'fixture_ledger_only')
    parent = SingleTaskParent(_FACTORY, root=root, directory=directory, manifest=manifest,
        raw_manifest=raw_manifest, grant=grant, witness=witness, ledger=ledger, offline=offline,
        clock=clock, sample=sample,protocol=protocol)
    from types import SimpleNamespace
    case = SimpleNamespace(task=parent.task, fault_case=parent.fault, worker_id='worker-0',
        hashes={'task_spec_hash':manifest['task']['task_spec_hash']}, slot={'branch_order':list(order_for(protocol,manifest))})
    parent.cases = [case]
    parent.bindings = [SimpleNamespace(case=case, checkpoint_ids=(parent.slot,), cohort_manifest_sha256=parent.manifest_sha,
                                     commitment=parent.digest, checkpoint=None)]
    parent.index=0; parent.prepared=parent.binding
    return parent


def open_live_parent(*, root: Path, grant_bytes: bytes, confirmation_witness):
    require(confirmation_witness is not None, 'trusted_confirmation_before_ledger_or_network')
    require_user_confirmation_witness(confirmation_witness, scope_hash=receipt_scope(strict_json(grant_bytes)),
                                      now=datetime.now(timezone.utc))
    manifest_bytes=(root/MANIFEST).read_bytes(); manifest=strict_json(manifest_bytes)
    return _open(root=root, directory=root.resolve()/manifest['private_output'], manifest=manifest,
        raw_manifest=manifest_bytes, grant=strict_json(grant_bytes), witness=confirmation_witness, offline=False)


def open_c6_parent(*, root: Path, grant_bytes: bytes, confirmation_witness):
    require(confirmation_witness is not None,'C6_actual_confirmation_required')
    grant = strict_json(grant_bytes)
    record = require_user_confirmation_witness(confirmation_witness,scope_hash=receipt_scope(grant),
                                              now=datetime.now(timezone.utc))
    require(record.get('stage') == C6.stage,'C6_actual_confirmation_stage')
    raw = (root/C6.manifest).read_bytes()
    from .c6_offline import read
    manifest = read(root/C6.manifest)
    return _open(root=root,directory=root.resolve()/manifest['private_output'],manifest=manifest,
                 raw_manifest=raw,grant=grant,witness=confirmation_witness,offline=False,protocol=C6)


def c6_grant_from_trusted_user_event(*, root: Path, user_message: str, user_event_id: str,
                                    approval_reference: str):
    """Only the controlling-terminal host may pass its newly received event."""
    from datetime import timedelta
    import secrets
    from risk_agent.intervention.user_confirmed_admission import witness_c6_user_message, MODE
    from risk_agent.intervention.trusted_operator_verifier import canonical_bytes
    from .c6_validation import validate_readiness
    require_clean_worktree(root)
    from .c6_offline import read
    raw = (root/C6.manifest).read_bytes();manifest = read(root/C6.manifest)
    validate_readiness(root,manifest,strict_json((root/C6.acceptance).read_bytes()))
    head = git_head(root);now = datetime.now(timezone.utc)
    settings = RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
    # Validate the exact event BEFORE minting the production nonce.
    require(user_event_id.startswith('user:tty:') and user_message ==
        f'批准执行 P2-D10-C6 {head} {sha(root/C6.manifest)} {approval_reference}', 'C6_exact_TTY_event')
    grant = dict(bindings(manifest,hashlib.sha256(raw).hexdigest(),head,settings,protocol=C6),
        reference=approval_reference,nonce=secrets.token_hex(32),issued_at=now.isoformat(),
        expires_at=(now+timedelta(seconds=18000)).isoformat(),evidence_role=MODE)
    witness = witness_c6_user_message(user_message=user_message,user_event_id=user_event_id,
        final_head=head,manifest_sha256=grant['manifest_sha256'],approval_reference=approval_reference,
        scope_hash=receipt_scope(grant),issued_at=grant['issued_at'],expires_at=grant['expires_at'])
    return canonical_bytes(grant),witness


def grant_from_trusted_user_event(*, root: Path, user_message: str, user_event_id: str,
                                  approval_reference: str):
    """Host-only convenience over existing user-confirmed mode; claims NOTHING.

    The host supplies the actual newly received user event, not an approval file.
    Merely importing this function, planning, or reading a proposal cannot call it.
    Production session/nonce creation remains exclusively in open_live_parent.
    """
    from datetime import timedelta
    import secrets
    from risk_agent.intervention.user_confirmed_admission import witness_user_message, MODE
    from risk_agent.intervention.trusted_operator_verifier import canonical_bytes
    require_clean_worktree(root)
    raw=(root/MANIFEST).read_bytes();m=strict_json(raw)
    settings=RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
    head=git_head(root);now=datetime.now(timezone.utc)
    grant=dict(bindings(m,hashlib.sha256(raw).hexdigest(),head,settings),reference=approval_reference,
        nonce=secrets.token_hex(32),issued_at=now.isoformat(),expires_at=(now+timedelta(seconds=18000)).isoformat(),
        evidence_role=MODE)
    witness=witness_user_message(user_message=user_message,user_event_id=user_event_id,final_head=head,
        manifest_sha256=grant['manifest_sha256'],approval_reference=approval_reference,scope_hash=receipt_scope(grant),
        issued_at=grant['issued_at'],expires_at=grant['expires_at'])
    return canonical_bytes(grant),witness
