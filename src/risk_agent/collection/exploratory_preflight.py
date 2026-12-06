"""New-cohort finite preflight reusing the reviewed read-only SSH collector."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
import hashlib
import json
import sys
import time

import httpx2
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.live_preflight import configuration_identity, tls_metadata, verify_server_identity
from risk_agent.intervention.standing_preflight import StandingPreflight
from risk_agent.intervention.standing_authorization import DurableQuota
from risk_agent.intervention.user_confirmed_admission import decode_user_server_evidence, UserReviewedSSHIdentityVerifier
from risk_agent.intervention.model_backed_runner import write_json, publish_manifest


class ExpansionPreflight(StandingPreflight):
    """No old Pilot/B2 grant or receipt can grant the new 48-task scope."""
    def __init__(self, *, batch, output):
        if batch.offline:
            raise LiveAdmissionDenied('fixture_cannot_use_live_preflight')
        batch.check()
        self.batch, self.root, self.output, self.settings = batch, batch.root, output, batch.settings
        self.reference, self.ledger = batch.reference, batch.ledger
        self.ledger.claim_record('expansion48:preflight:'+self.reference,batch.digest)
        output.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.quota = DurableQuota(output/'preflight_quota.json',limits={'ssh':50,'get':50},scope=batch.digest)
        self.bindings = {}
        for binding in batch.bindings:self.bindings.setdefault(binding.case.worker_id,binding)
        self.cache = {}
        self.last_receipts = {}
        self._receipt_hashes = {}
        if getattr(batch,'_preflight',None) is not None:
            raise LiveAdmissionDenied('one_preflight_producer_per_expansion_batch')
        batch._preflight = self

    def _next(self,kind,worker):
        self.batch.check()
        if self.batch.clock()-self.batch.started+(120 if kind == 'ssh' else 30) > 50700:
            self.batch.abort()
            raise LiveAdmissionDenied('expansion_batch_cannot_reserve_preflight_timeout')
        return super()._next(kind,worker)

    def _get(self, worker):
        out = self._next('get',worker)
        settings = self.settings
        w = next(w for w in settings.workers if w.worker_id == worker)
        tls, context = tls_metadata(settings)
        client = response = None
        started = time.monotonic()
        row = dict(worker_id=worker,batch_digest=self.batch.digest,cohort_manifest_sha256=self.batch.bindings[0].cohort_manifest_sha256,
            git_commit=self.batch.commit,method='GET',endpoint=w.base_url+'/models',maximum_requests=1,
            timeout_seconds=30,models_get_count=0,model_generations=0,
            started_at=datetime.now(timezone.utc).isoformat(),TLS_verified=False,client_closed=False)
        try:
            client = httpx2.Client(transport=httpx2.HTTPTransport(verify=context,trust_env=False,retries=0),
                trust_env=False,follow_redirects=False,timeout=30)
            row['models_get_count'] = 1
            response = client.get(w.base_url+'/models',headers={'Authorization':'Bearer '+settings.resolve_api_key()})
            stream = response.extensions.get('network_stream')
            ssl_object = stream.get_extra_info('ssl_object') if stream else None
            evidence = decode_user_server_evidence(self.cache[worker]['server_evidence'])
            if ssl_object is None or hashlib.sha256(ssl_object.getpeercert(True)).hexdigest() != evidence.peer_certificate_sha256:
                raise LiveAdmissionDenied('expansion_B0_peer_mismatch')
            row['http_status'] = response.status_code
            response.raise_for_status()
            ids = [r['id'] for r in response.json()['data']]
            if not all(type(i) is str for i in ids) or settings.resolve_api_key() in json.dumps(ids):
                raise LiveAdmissionDenied('expansion_B0_invalid_or_sensitive_model_list')
            if settings.model_id not in ids:raise LiveAdmissionDenied('expansion_B0_model_mismatch')
            row.update(model_ids=ids,TLS_verified=True,ca_sha256=tls['ca_sha256'])
        except BaseException as exc:
            row['error_type'] = type(exc).__name__
            raise
        finally:
            try:
                if response is not None:response.close()
                if client is not None:client.close()
                row['client_closed'] = client is not None and client.is_closed
                if not row['client_closed']:raise LiveAdmissionDenied('expansion_B0_cleanup_unconfirmed')
            finally:
                row.update(completed_at=datetime.now(timezone.utc).isoformat(),elapsed_seconds=time.monotonic()-started)
                write_json(out/'b0.json',row)
                publish_manifest(out)
        return {'b0':row,'b0_bytes':(out/'b0.json').read_bytes()}

    def __call__(self,binding,required_seconds):
        self.batch.check()
        raw = self.ensure(binding.case.worker_id,required_seconds=required_seconds)
        receipt = json.loads(raw['b0_receipt'])
        if (receipt['batch_digest'] != self.batch.digest or not receipt['TLS_verified']
                or receipt['models_get_count'] != 1 or not receipt['client_closed']):
            raise LiveAdmissionDenied('expansion_B0_receipt_not_bound_to_batch')
        receipt_proof = {'evidence':decode_user_server_evidence(raw['server_evidence']),
            'verifier':UserReviewedSSHIdentityVerifier(self.root,self.settings,binding.case.worker_id,
                allow_unknown_vllm_version=True),'b0':receipt}
        self.last_receipts[binding.case.task.task_id] = receipt_proof
        self._receipt_hashes[binding.case.task.task_id] = self._proof_hash(receipt_proof)
        self.verify_task_receipt(binding,receipt_proof)
        return receipt_proof

    @staticmethod
    def _proof_hash(proof):
        return canonical_hash({'b0':proof['b0'],'server_proof_sha256':hashlib.sha256(proof['evidence'].proof).hexdigest()})

    def verify_task_receipt(self,binding,proof):
        task_id = binding.case.task.task_id
        if (proof is not self.last_receipts.get(task_id) or type(proof) is not dict
                or self._proof_hash(proof) != self._receipt_hashes.get(task_id)
                or type(proof['verifier']) is not UserReviewedSSHIdentityVerifier):
            raise LiveAdmissionDenied('expansion_prerequisite_not_produced_or_modified')
        b0, evidence = proof['b0'],proof['evidence']
        now = datetime.now(timezone.utc)
        for key,value in {'batch_digest':self.batch.digest,'worker_id':binding.case.worker_id,
            'cohort_manifest_sha256':binding.cohort_manifest_sha256,'git_commit':self.batch.commit,
            'models_get_count':1,'model_generations':0,'http_status':200,'TLS_verified':True,'client_closed':True}.items():
            if b0.get(key) != value:raise LiveAdmissionDenied('expansion_B0_binding_changed:'+key)
        observed = datetime.fromisoformat(evidence.observed_at)
        expires = datetime.fromisoformat(evidence.expires_at)
        if not 0 <= (now-observed).total_seconds() <= 600 or (expires-now).total_seconds() < 900:
            raise LiveAdmissionDenied('expansion_fresh_identity_cannot_cover_task')
        if not 0 <= (now-datetime.fromisoformat(b0['completed_at'])).total_seconds() <= 3600:
            raise LiveAdmissionDenied('expansion_B0_receipt_stale')
        tls,_ = tls_metadata(self.settings)
        verify_server_identity(evidence,proof['verifier'],configuration_identity(self.settings,binding.case.worker_id),tls['ca_sha256'],now)
