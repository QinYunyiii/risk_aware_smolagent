"""Future-approved single Worker preflight; this module does nothing on import."""
from risk_agent.collection.exploratory_preflight import ExpansionPreflight
from risk_agent.intervention.standing_preflight import StandingPreflight
from risk_agent.intervention.standing_authorization import DurableQuota
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied


class D7Preflight(ExpansionPreflight):
    def __init__(self,*,batch,output):
        if batch.offline:raise LiveAdmissionDenied('d7_fixture_cannot_use_live_preflight')
        batch.check()
        from .d7_connection import check_existing_connection
        self.connection_receipt=check_existing_connection(batch.root)
        self.batch,self.root,self.output,self.settings=batch,batch.root,output,batch.settings
        self.reference,self.ledger=batch.reference,batch.ledger
        self.ledger.claim_record('p2d7:preflight:'+self.reference,batch.digest)
        output.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.quota=DurableQuota(output/'preflight_quota.json',limits={'ssh':1,'get':1},scope=batch.digest)
        self.bindings={batch.bindings[0].case.worker_id:batch.bindings[0]}
        self.cache={};self.last_receipts={};self._receipt_hashes={}
        self.started=batch.clock()
        if getattr(batch,'_preflight',None) is not None:raise LiveAdmissionDenied('d7_preflight_once_only')
        batch._preflight=self

    def _next(self,kind,worker):
        self.batch.check()
        required=120 if kind=='ssh' else 30
        if worker not in self.bindings or self.batch.clock()-self.started+required>150:
            self.batch.abort();raise LiveAdmissionDenied('d7_single_worker_preflight_budget')
        return StandingPreflight._next(self,kind,worker)
