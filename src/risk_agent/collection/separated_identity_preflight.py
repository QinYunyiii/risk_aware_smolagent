"""D7 composite preflight; the original Provider and B0 transport remain in use."""
from datetime import datetime, timezone
import json
import types

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied, _date
from risk_agent.intervention.live_preflight import configuration_identity, tls_metadata, verify_server_identity
from risk_agent.intervention.model_backed_runner import write_json
from .d7_preflight import D7Preflight
from .exploratory_preflight import ExpansionPreflight
from .separated_identity import execute_identity_phase
from .separated_identity_evidence import SeparatedIdentityVerifier, validate_pair, deny


class SeparatedD7Preflight(D7Preflight):
    def __init__(self,*,batch,output):
        deny(batch.identity_run is not None and not batch.offline, 'live_separated_parent_required')
        super().__init__(batch=batch,output=output)
        self.identity_run=batch.identity_run
        self.verifier=None;self._called=False

    def _next(self,kind,worker):
        if kind=='get':self.identity_run.reserve_get()
        return super()._next(kind,worker)

    def __call__(self,binding,required_seconds):
        self.batch.check()
        deny(not self._called and binding is self.batch.bindings[0] and required_seconds==900,
             'separated_preflight_once_exact_task_only')
        self._called=True
        try:
            quick=execute_identity_phase(self.identity_run,phase='refresh')
            now=datetime.now(timezone.utc)
            self.verifier=SeparatedIdentityVerifier(root=self.root,settings=self.settings,
                binding=self.identity_run.binding,preparation=self.identity_run.preparation,
                refresh=quick,now=now)
            self.cache['worker-0']={'server_evidence':self.verifier.evidence.proof}
            b0=self._get('worker-0')['b0']
            proof=dict(evidence=self.verifier.evidence,verifier=self.verifier,b0=b0)
            self.last_receipts[binding.case.task.task_id]=proof
            self._receipt_hashes[binding.case.task.task_id]=self._proof_hash(proof)
            self.verify_task_receipt(binding,proof)
            write_json(self.output/'composite_identity_receipt.json',
                dict(profile='d7-separated-identity-v1',evidence=json.loads(proof['evidence'].proof),
                     full_scan_observed_at=proof['evidence'].observed_at,
                     refresh_hash=canonical_hash(quick),research_dataset_eligible=False))
            return proof
        except BaseException:
            self.identity_run.abort();self.batch.abort();raise

    def _get(self,worker):
        # Reuse the exact existing one-GET/TLS/Usage/release body, with a scoped
        # decoder for the NEW proof type. No old receipt or old SSH audit is
        # fabricated, and no global production decoder is patched.
        def decode(raw):
            deny(raw==self.verifier.evidence.proof,'separated_GET_peer_evidence_changed')
            self.verifier.verify(self.verifier.evidence)
            return self.verifier.evidence
        method=ExpansionPreflight._get
        scoped=types.FunctionType(method.__code__,
            {**method.__globals__,'decode_user_server_evidence':decode},method.__name__,
            method.__defaults__,method.__closure__)
        return scoped(self,worker)

    def verify_task_receipt(self,binding,proof):
        self.identity_run.check()
        task=binding.case.task.task_id
        deny(type(proof) is dict and proof is self.last_receipts.get(task)
             and self._proof_hash(proof)==self._receipt_hashes.get(task)
             and type(proof['verifier']) is SeparatedIdentityVerifier
             and proof['verifier'] is self.verifier,'separated_prerequisite_unsealed')
        now=datetime.now(timezone.utc)
        validate_pair(self.identity_run.preparation,self.verifier._payload['refresh'],
            binding=self.identity_run.binding,root=self.root,now=now)
        b0=proof['b0']
        expected=dict(batch_digest=self.batch.digest,worker_id='worker-0',
            cohort_manifest_sha256=binding.cohort_manifest_sha256,git_commit=self.batch.commit,
            models_get_count=1,model_generations=0,http_status=200,TLS_verified=True,client_closed=True)
        deny(all(b0.get(k)==v for k,v in expected.items()),'separated_B0_binding_or_TLS_failed')
        deny(0 <= (now-_date(b0['completed_at'])).total_seconds() <= 3600,'separated_B0_stale')
        tls,_=tls_metadata(self.settings)
        verify_server_identity(proof['evidence'],self.verifier,
            configuration_identity(self.settings,'worker-0'),tls['ca_sha256'],now)
