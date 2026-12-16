"""Two read-only identity commands and one GET, using the reviewed V2 bodies."""
from risk_agent_d93.preflight import ContinuationEpoch, ContinuationPreflight, FixtureTransport
from risk_agent_epr.integration.harness import scoped
from risk_agent.agent.agent_state_adapter import canonical_hash
from .admission import SingleTaskParent
from .contracts import BASE, C6, D19, remote_protocol, c6_protocol, require


class SingleIdentityEpoch(ContinuationEpoch):
    def __init__(self, *args, **kwargs):
        scoped(ContinuationEpoch.__init__, ContinuationBatch=SingleTaskParent)(self, *args, **kwargs)
        self.binding['approved_proposal_base'] = BASE
        self.binding['protocol'] = 'p2_d10c_single_task_grant_v1'
        self.seal = canonical_hash(self.binding)

    def execute(self, phase, task=None):
        return scoped(ContinuationEpoch.execute, ContinuationEpoch=SingleIdentityEpoch)(self, phase, task)


class SinglePreflight(ContinuationPreflight):
    def __init__(self, parent, output, *, fixture=None,renderer_fixture=None):
        require(parent.preflight is None, 'one_preflight_producer')
        scoped(ContinuationPreflight.__init__, ContinuationBatch=SingleTaskParent)(self, parent, output, fixture=fixture)
        parent._preflight_identity = self
        self._get_ticket = None
        self._started = parent.clock()
        self._preflight_limit = 900 if parent.protocol is D19 else 14550
        self.renderer_fixture = renderer_fixture
        if remote_protocol(parent.protocol):
            from .c6_remote_meter import RemoteFixture
            require((parent.offline and type(renderer_fixture) is RemoteFixture) or
                (not parent.offline and renderer_fixture is None),'remote_fixture_live_separation')

    def _next(self, kind, worker):
        require(self.batch.clock()-self._started < self._preflight_limit, 'preflight_wall_budget')
        require(kind == 'get' and worker == 'worker-0' and self._get_ticket is None, 'one_GET_no_failover')
        self._get_ticket = self.batch.session.reserve_request(prompt=0, completion=0, timeout=30, model=False)
        self.batch._root_snapshot = self.batch._snapshot(self.batch.session)
        return super()._next(kind, worker)

    def _run(self, binding):
        require(self.batch.clock()-self._started < self._preflight_limit, 'preflight_wall_budget')
        changes = dict(ContinuationEpoch=SingleIdentityEpoch)
        if c6_protocol(self.batch.protocol):
            from .c6_preflight import C6IdentityEpoch, C6IdentityVerifier
            def verifier(**kwargs):
                return C6IdentityVerifier(requirements=self.batch.manifest['identity_requirements'],**kwargs)
            changes.update(ContinuationEpoch=C6IdentityEpoch,SeparatedIdentityVerifierV2=verifier)
        proof = scoped(ContinuationPreflight._run, **changes)(self, binding)
        require(self.batch.clock()-self._started < self._preflight_limit, 'preflight_wall_budget')
        require(self._get_ticket is not None, 'GET_ticket_missing')
        self.batch._settle(self.batch.session, self.batch.session.settle, self._get_ticket,
                          dict(prompt=0, completion=0, elapsed=proof['b0']['elapsed_seconds']))
        self.batch._root_snapshot = self.batch._snapshot(self.batch.session)
        if remote_protocol(self.batch.protocol):
            from .c6_remote_meter import RemoteMeterLease
            from .c6_remote_spec import calibration_jobs
            self.batch.renderer_quota.reserve('persistent_cpu',dict(ssh=1))
            lease = RemoteMeterLease(root=self.root,directory=self.batch.output/'renderer_channel',
                spec=self.batch.manifest['renderer_spec'],mode='GATE',abort=self.batch.abort,
                worker_expected_sha=proof['verifier'].second['packet']['document']['metadata']['worker_process_identity_sha256'],
                fixture=self.renderer_fixture,remaining=self.renderer_remaining)
            self.batch.renderer_lease = lease
            lease.start().calibrate(calibration_jobs(self.root))
            proof['renderer_lease'] = lease
            require(self.batch.clock()-self._started < self._preflight_limit,'remote_startup_exceeded_preflight_wall')
        return proof

    def renderer_remaining(self):
        parent = self.batch
        if parent.task_started is None:
            return self._preflight_limit-(parent.clock()-self._started)
        left = 900-(parent.clock()-parent.task_started)
        if parent.active and parent.active['session'] is not None:
            left = min(left,parent.active['caps']['wall_seconds']-(parent.clock()-parent.active['session'].started))
        return left

    def verify(self,binding,proof):
        if c6_protocol(self.batch.protocol):
            from .c6_preflight import C6IdentityVerifier
            return scoped(ContinuationPreflight.verify,SeparatedIdentityVerifierV2=C6IdentityVerifier)(self,binding,proof)
        return super().verify(binding,proof)

    def context_identity(self,proof):
        from .c6_preflight import validate_current_context
        require(c6_protocol(self.batch.protocol) and proof is self.receipts[self.batch.task.task_id][0],
                'C6_context_proof_owner')
        return validate_current_context(proof['verifier'].second['packet']['document'],
                                        self.batch.manifest['identity_requirements'])
