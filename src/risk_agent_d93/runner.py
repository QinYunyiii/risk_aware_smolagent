"""Reuse D9's actual Agent/Restore/Safety/Replay/Verifier with a new finite parent."""
from risk_agent_d9.d9_provider import D9Provider
from risk_agent_d9.d9_runner import D9Runner, scoped
from risk_agent_d91.preflight_time import SeparatedIdentityVerifierV2
from risk_agent_d91.time_evidence import require
from .admission import ContinuationBatch,ClockBridge


class ContinuationProvider(D9Provider):
    def __init__(self,**kwargs):
        scoped(D9Provider.__init__,D9Batch=ContinuationBatch)(self,**kwargs)

    def _validate(self):
        try:
            require(type(self.session._utc_clock) is ClockBridge
                    and self.session._utc_clock.context is self.batch.time_context,
                    'D93_provider_requires_shared_time_domain')
            if not self.batch.offline:
                proof=self.batch.active['proof']
                require(type(self.server_verifier) is SeparatedIdentityVerifierV2
                    and self.server_verifier is proof['verifier'] and self.server_evidence is proof['evidence'],
                    'D93_live_provider_V2_proof_required')
                self.batch.preflight.verify(self.binding,proof)
            return super()._validate()
        except BaseException:
            self.batch.abort();raise


class ContinuationRunner(D9Runner):
    def __init__(self,**kwargs):
        scoped(D9Runner.__init__,D9Batch=ContinuationBatch)(self,**kwargs)

    def adapter(self,binding,phase):
        return scoped(D9Runner.adapter,D9Provider=ContinuationProvider)(self,binding,phase)
