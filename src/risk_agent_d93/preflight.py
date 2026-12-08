"""V2 wire producer on the reviewed SSH and strict-TLS one-GET bodies."""
from __future__ import annotations

from datetime import timezone
import hashlib
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.collection.separated_identity import execute_identity_phase
from risk_agent.collection.exploratory_preflight import ExpansionPreflight
from risk_agent.collection.separated_identity_remote import WEIGHT_BYTES
from risk_agent.intervention.live_preflight import configuration_identity, tls_metadata, verify_server_identity
from risk_agent.intervention.model_backed_runner import write_json
from risk_agent_d9.d9_runner import scoped
from risk_agent_d91.preflight_time import PROFILE, build_remote_program_v2, accept_packet_v2, SeparatedIdentityVerifierV2
from risk_agent_d91.time_evidence import require
from .admission import ContinuationBatch


class FixtureTransport:
    """Explicit Mock seam; never selected for a live parent or by the live CLI."""
    def __init__(self,*,popen,httpx,release_proxy):
        self.popen,self.httpx,self.release_proxy=popen,httpx,release_proxy


class ContinuationEpoch:
    def __init__(self,batch,output,bindings,*,fixture=None):
        require(type(batch) is ContinuationBatch,'D93_exact_parent_required')
        require((batch.offline and type(fixture) is FixtureTransport) or (not batch.offline and fixture is None),
                'D93_fixture_live_transport_separation')
        self.batch,self.root,self.output=batch,batch.root,output
        self.base=output;output.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.run_id,self.reference,self.clock=batch.run_id,batch.reference,batch.clock
        # Legacy transport-body eligibility is separate from batch provenance.
        # An offline parent MUST supply a Fake Popen, never the real fallback.
        self.offline=False;self.fixture=fixture
        self.binding=dict(profile=PROFILE,repository_commit=batch.commit,run_id=batch.run_id,
            approval_reference=batch.reference,worker_id='worker-0',epoch=output.name,
            task_allowlist=[b.case.task.task_id for b in bindings],cohort_manifest_sha256=batch.manifest_sha,
            approved_proposal_base='8153fbe24af2d44630ad041bb1ef4afaf79b47bb')
        self.seal=canonical_hash(self.binding);self.preparation=None;self.prepare_envelope=None
        self.calls=[];self.phase_started=None;self.envelope=None;self.challenge=None;self.receive_sample=None

    def check(self):
        self.batch.check()
        require(canonical_hash(self.binding)==self.seal,'D93_epoch_binding_changed')
        if self.phase_started is not None:
            require(self.clock()-self.phase_started<14400,'D93_identity_phase_deadline')

    def abort(self):self.batch.abort()

    def reserve(self,phase):
        self.check()
        if phase=='prepare':require(not self.calls,'D93_preparation_replay')
        else:require(phase=='online' and self.preparation is not None and len(self.calls)<=6,'D93_refresh_order_or_scope')
        self.batch.preflight_quota.reserve(self.base.name+':'+str(len(self.calls))+':'+phase,
            dict(ssh=1,get=0,weight_bytes=WEIGHT_BYTES if phase=='prepare' else 0,
                 full_preparations=1 if phase=='prepare' else 0))
        self.calls.append(phase)

    def execute(self,phase,task=None):
        self.check();self.phase_started=self.clock();self.receive_sample=None;self.envelope=None
        if phase=='refresh':
            require(task in self.binding['task_allowlist'],'D93_task_outside_epoch')
            self.output=self.base/task;self.output.mkdir(mode=0o700,exist_ok=False)
        else:self.output=self.base
        def build(root,*,phase,binding,prepared_snapshot=None):
            self.challenge=self.batch.time_context.issue(phase=phase,binding=binding,
                expected_remote=dict(remote_hostname='36f825bcc5da'))
            return build_remote_program_v2(root,phase=phase,binding=binding,challenge=self.challenge,
                                            prepared_snapshot=prepared_snapshot)
        outer=self
        process_factory=self.fixture.popen if self.fixture else subprocess.Popen
        class OwnedProcess:
            def __init__(self,*args,**kwargs):self.process=process_factory(*args,**kwargs)
            def __getattr__(self,name):return getattr(self.process,name)
            def communicate(self,*args,**kwargs):
                value=self.process.communicate(*args,**kwargs)
                # The actual complete response boundary precedes proxy cleanup
                # and file persistence. Neither file mtime nor post-write UTC
                # is substituted for this observation.
                if outer.receive_sample is None:outer.receive_sample=outer.batch.time_context.now()
                return value
        def validate(packet,*,phase,binding,root):
            require(self.receive_sample is not None,'D93_missing_transport_receive_clock')
            self.envelope=accept_packet_v2(self.batch.time_context,packet,root=root,binding=binding,
                challenge=self.challenge,received=self.receive_sample)
            return packet['document']
        changes=dict(SeparatedIdentityRun=ContinuationEpoch,PROFILE=PROFILE,
            build_remote_program=build,validate_packet=validate,
            subprocess=SimpleNamespace(Popen=OwnedProcess,PIPE=subprocess.PIPE,TimeoutExpired=subprocess.TimeoutExpired))
        if self.fixture:changes['StandingPreflight']=SimpleNamespace(_release_proxy=self.fixture.release_proxy)
        body=scoped(execute_identity_phase,**changes)
        try:
            packet=body(self,phase=phase)
            require(self.envelope is not None,'D93_time_envelope_not_persisted')
            if phase=='prepare':self.preparation=packet;self.prepare_envelope=self.envelope
            write_json(self.output/('prepare' if phase=='prepare' else 'refresh')/'time_envelope_ref.json',
                dict(evidence_id=self.envelope['time']['evidence_id'],schema='separated_identity_time_evidence_v2',
                     fixture_only=self.batch.offline,actual_network_source='FakeSSH' if self.fixture else 'OpenSSH'))
            return self.envelope
        finally:self.phase_started=None


class ContinuationPreflight:
    def __init__(self,batch,output,*,fixture=None):
        require(type(batch) is ContinuationBatch,'D93_exact_parent_required')
        require((batch.offline and type(fixture) is FixtureTransport) or (not batch.offline and fixture is None),
                'D93_fixture_live_transport_separation')
        self.batch,self.root,self.settings,self.output=batch,batch.root,batch.settings,output
        self.fixture=fixture;output.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.cache={};self.epoch=None;self.receipts={};batch.preflight=self

    def _next(self,kind,worker):
        self.batch.check();require(kind=='get' and worker=='worker-0','D93_worker_or_probe_scope')
        binding=self.batch.bindings[self.batch.index]
        self.batch.preflight_quota.reserve('get:'+binding.case.task.task_id,
            dict(get=1,ssh=0,weight_bytes=0,full_preparations=0))
        out=self.output/('get_'+binding.case.task.task_id);out.mkdir(mode=0o700,exist_ok=False)
        return out

    def __call__(self,binding):
        try:return self._run(binding)
        except BaseException:
            self.batch.abort();raise

    def _run(self,binding):
        self.batch.check()
        require(self.batch.prepared is binding and binding is self.batch.bindings[self.batch.index]
                and binding.case.task.task_id not in self.receipts,'D93_preflight_unreserved_or_replayed')
        index=self.batch.index
        if index%6==0:
            self.epoch=ContinuationEpoch(self.batch,self.output/f'epoch_{index//6+1:02}',
                self.batch.bindings[index:index+6],fixture=self.fixture)
            self.epoch.execute('prepare')
        envelope=self.epoch.execute('refresh',binding.case.task.task_id)
        verifier=SeparatedIdentityVerifierV2(root=self.root,settings=self.settings,binding=self.epoch.binding,
            session=self.batch.time_context,preparation=self.epoch.prepare_envelope,refresh=envelope)
        self.cache['worker-0']={'server_evidence':verifier.evidence.proof}
        def decode(raw):
            require(raw==verifier.evidence.proof,'D93_B0_time_peer_proof_changed')
            verifier.verify(verifier.evidence);return verifier.evidence
        class SharedDateTime:
            @staticmethod
            def now(tz=None):return self.batch.utc()
        changes=dict(decode_user_server_evidence=decode,datetime=SharedDateTime)
        if self.fixture:changes['httpx2']=self.fixture.httpx
        b0=scoped(ExpansionPreflight._get,**changes)(self,'worker-0')['b0']
        proof=dict(evidence=verifier.evidence,verifier=verifier,b0=b0)
        self.receipts[binding.case.task.task_id]=(proof,canonical_hash(dict(b0=b0,proof_sha=hashlib.sha256(verifier.evidence.proof).hexdigest())))
        self.verify(binding,proof)
        return proof

    def verify(self,binding,proof):
        self.batch.check();saved=self.receipts.get(binding.case.task.task_id)
        require(saved and saved[0] is proof and saved[1]==canonical_hash(dict(b0=proof['b0'],
            proof_sha=hashlib.sha256(proof['evidence'].proof).hexdigest())),'D93_preflight_proof_unsealed')
        require(type(proof['verifier']) is SeparatedIdentityVerifierV2,'D93_only_V2_verifier')
        now=self.batch.utc();proof['verifier']._validate()
        b0=proof['b0']
        for key,value in dict(worker_id='worker-0',batch_digest=self.batch.digest,git_commit=self.batch.commit,
            cohort_manifest_sha256=self.batch.manifest_sha,models_get_count=1,model_generations=0,
            http_status=200,TLS_verified=True,client_closed=True).items():
            require(b0.get(key)==value,'D93_B0_binding_failed:'+key)
        tls,_=tls_metadata(self.settings)
        verify_server_identity(proof['evidence'],proof['verifier'],configuration_identity(self.settings,'worker-0'),tls['ca_sha256'],now)
