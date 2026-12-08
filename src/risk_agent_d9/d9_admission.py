"""One explicitly approved D9 Pilot, durable task/phase claims and physical caps."""
from dataclasses import dataclass, replace
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import time

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.intervention.live_gate_authorization import (LiveAdmissionDenied, AuthorizationSession,
    LiveGateAuthorization, ApprovalEnvelope, origin)
from risk_agent.intervention.live_preflight import configuration_identity, git_head, require_clean_worktree
from risk_agent.intervention.standing_authorization import DurableQuota
from risk_agent.collection.exploratory_clock import AuthorizationClock
from .d9_cases import APPROVAL, APPROVAL_SOURCE_SHA, PILOT, render_pilot, case_record, contract_for
from risk_agent.benchmark.schema import validate_identifier

PROMPT = 'p2-d9-typed-paired-v1'
LIMITS = dict(model_requests=630,joint_tokens=1630120,tool_calls=531,wall_seconds=129600)
PHYSICAL_TASK = dict(model_requests=28,joint_tokens=150000,tool_calls=34,wall_seconds=2700)
SOURCE = dict(model_requests=3,joint_tokens=27648,tool_calls=6,wall_seconds=180)
TOKEN = object()


class CohortBudgetStop(RuntimeError):
    """Cannot reserve another complete pairing; not a failed Agent outcome."""


class TransientServiceFailure(RuntimeError):
    """One censored attempt; never permission to resend the same request."""


def dependency_hashes(root):
    paths = {p.relative_to(root).as_posix() for p in (root/'src/risk_agent').rglob('*.py')}
    paths.update(p.relative_to(root).as_posix() for p in (root/'src/risk_agent_d9').rglob('*.py'))
    paths.update(['configs/answer_contracts_v1.json','configs/remote_model_continue_v2_2.yaml',
        'configs/p2_d9_budget_plan_v1.yaml','configs/p2_d9_checkpoint_sampling_plan_v1.yaml',
        'docs/phase2/audits/p2_d8_task_cohort_manifest_v1.json',
        'docs/phase2/p2_d9_protocol.md','scripts/collect_worker1_identity.py','scripts/run_p2_d9_expansion.py',
        'scripts/prepare_p2_d9_expansion.py','scripts/export_p2_d9_results.py',
        'scripts/export_p2_d8_results.py','pyproject.toml','requirements.lock'])
    return {p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in sorted(paths)}


def settings_for_pilot(root):
    settings=RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
    return replace(settings,prompt_version=PROMPT)


@dataclass(frozen=True)
class D9Binding:
    case: object
    run_id: str
    cohort_manifest_sha256: str

    @property
    def checkpoint_ids(self):
        return ('cp_'+hashlib.sha256((self.run_id+':'+self.case.task.task_id+':d9').encode()).hexdigest()[:40],)

    @property
    def commitment(self):
        return canonical_hash(dict(run=self.run_id,case=self.case.hashes,worker=self.case.worker_id,
            task=self.case.task.task_id,manifest=self.cohort_manifest_sha256))


class _PhaseVerifier:
    def __init__(self,parent,digest):self.parent,self.digest=parent,digest
    def verify(self,envelope):
        self.parent.check()
        return envelope.authorization.digest==self.digest


class D9Batch:
    def __init__(self,token,*,root,output,run_id,ledger,offline,reference,clock=time.monotonic,
                 approved_commit=None,approved_manifest=None):
        if token is not TOKEN:raise LiveAdmissionDenied('D9_production_factory_required')
        validate_identifier(run_id,'run_id')
        self.root,self.output,self.run_id=root.resolve(),output.resolve(),run_id
        self.offline,self.reference,self.ledger,self.clock=offline,reference,ledger,clock
        self.commit=git_head(root);self.dependencies=dependency_hashes(root)
        self.settings=settings_for_pilot(root)
        self.cases=render_pilot(root)
        self.manifest=json.loads((root/PILOT).read_text())
        manifest_sha=hashlib.sha256((root/PILOT).read_bytes()).hexdigest()
        self.manifest_sha=manifest_sha
        if self.manifest['dependencies']!=self.dependencies or self.manifest['cases']!=[case_record(root,c) for c in self.cases]:
            raise LiveAdmissionDenied('D9_manifest_or_instances_changed')
        if not offline:
            require_clean_worktree(root)
            if not self.output.is_relative_to(self.root/'runs') or self.output.exists():
                raise LiveAdmissionDenied('D9_new_private_run_required')
            receipt=json.loads((root/'docs/phase2/audits/p2_d9_engineering_acceptance.json').read_text())
            if (reference!=APPROVAL or self.commit!=approved_commit or manifest_sha!=approved_manifest
                    or self.manifest['approval_source_sha256']!=APPROVAL_SOURCE_SHA
                    or receipt['status']!='PASS' or receipt['manifest_sha256']!=manifest_sha
                    or not receipt['critical_gates_passed']):
                raise LiveAdmissionDenied('D9_explicit_approved_scope_and_offline_acceptance_required')
        self.bindings=[D9Binding(c,run_id,manifest_sha) for c in self.cases]
        self.started=clock();self.index=0;self.active=None;self.failed=self.closed=False
        self.digest=canonical_hash(dict(reference=reference,run_id=run_id,commit=self.commit,
            manifest=manifest_sha,offline=offline))
        self._scope=(self.root,self.output,self.run_id,self.reference,self.offline,self.settings,self.commit,self.started,self.clock)
        self._binding_seals=[b.commitment for b in self.bindings]
        self._case_seal=canonical_hash([dict(task=task_to_dict(c.task),fault=c.fault_case,slot=c.slot,hashes=c.hashes) for c in self.cases])
        ledger.claim_record('d9:approval:'+reference,self.digest)
        ledger.claim_record('d9:run:'+run_id,self.digest)
        self.output.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.quota=DurableQuota(self.output/'cohort_quota.json',limits=LIMITS,scope=self.digest)
        self.preflight_quota=DurableQuota(self.output/'preflight_quota.json',limits={
            'ssh':57,'get':48,'weight_bytes':131052403056},scope=self.digest)
        self.receipts=[];self.prepared=None;self.warnings=[];self.stop_reason=None

    def check(self):
        self.ledger.validate_storage()
        if (self.failed or self.closed or self.clock()-self.started>=259200
                or self._scope!=(self.root,self.output,self.run_id,self.reference,self.offline,self.settings,self.commit,self.started,self.clock)
                or [b.commitment for b in self.bindings]!=self._binding_seals
                or canonical_hash([dict(task=task_to_dict(c.task),fault=c.fault_case,slot=c.slot,hashes=c.hashes) for c in self.cases])!=self._case_seal
                or hashlib.sha256((self.root/PILOT).read_bytes()).hexdigest()!=self.manifest_sha
                or dependency_hashes(self.root)!=self.dependencies or git_head(self.root)!=self.commit):
            self.abort();raise LiveAdmissionDenied('D9_closed_or_frozen_scope_changed')
        if not self.offline:require_clean_worktree(self.root)
        if self.active:
            state=self.active
            if state['contract'].digest!=self.manifest['cases'][self.index]['answer_contract_hash']:
                self.abort();raise LiveAdmissionDenied('D9_public_answer_contract_changed')
            if self.clock()-state['started']>=3000:
                self.abort();raise LiveAdmissionDenied('D9_checkpoint_control_wall_limit')
            phase=state.get('phase')
            if phase:
                s=phase['session']
                if (phase['snapshot']!=(s.requests,s.model_requests,s.prompt_tokens,s.completion_tokens,s.compute_seconds,s.started)
                        or s.maximum_total_tokens!=phase['caps']['joint_tokens']):
                    self.abort();raise LiveAdmissionDenied('D9_child_counters_changed_or_reset')
        return True

    def prepare_task(self,binding) -> None:
        self.check()
        if self.active or self.prepared or self.index>=48 or binding is not self.bindings[self.index]:
            raise LiveAdmissionDenied('D9_task_reservation_order_or_replay')
        self.quota.reserve(binding.case.task.task_id,PHYSICAL_TASK)
        self.ledger.claim_record('d9:task:'+self.run_id+':'+binding.case.task.task_id,binding.commitment)
        self.prepared=binding

    def can_start_next(self) -> tuple[bool,str|None]:
        self.check();q=self.quota.receipt()
        for key,limit in q['limits'].items():
            used=sum(c.get('actual',c['reserved'])[key] for c in q['claims'].values())
            if used>=.8*limit and key not in self.warnings:
                self.warnings.append(key)
                path=self.output/('warning_80_'+key+'.json')
                path.write_text(json.dumps(dict(axis=key,charged=used,limit=limit,threshold=.8))+'\n')
            if used+PHYSICAL_TASK[key]>limit:
                return False,'INSUFFICIENT_NEXT_PAIR_RESERVATION:'+key
        return True,None

    def open_task(self,binding,proof):
        self.check()
        if self.active or self.index>=48 or binding is not self.bindings[self.index]:
            raise LiveAdmissionDenied('D9_task_out_of_order_or_replay')
        if not self.offline:self.preflight.verify(binding,proof)
        if self.prepared is not binding:raise LiveAdmissionDenied('D9_preflight_requires_prior_pair_reservation')
        self.prepared=None
        self.active=dict(binding=binding,proof=proof,started=self.clock(),source=None,
            phase=None,phases=[],next_action=0,contract=contract_for(self.root,binding.case))
        self.active['quota']=DurableQuota(self.output/binding.case.task.task_id/'physical_quota.json',
            limits=PHYSICAL_TASK,scope=binding.commitment)

    def phase(self,name,checkpoint_path=None):
        self.check();state=self.active
        if not state or state['phase']:raise LiveAdmissionDenied('D9_phase_overlap')
        binding=state['binding']
        if name=='source':
            if state['phases']:raise LiveAdmissionDenied('D9_source_replay')
            caps=SOURCE;action='CONTINUE'
        else:
            if name not in ('CONTINUE','RETRY','REPLAN') or not state['source']:
                raise LiveAdmissionDenied('D9_action_or_checkpoint_missing')
            order=binding.case.slot['branch_order']
            if state['next_action']>=3 or name!=order[state['next_action']]:
                raise LiveAdmissionDenied('D9_action_order_or_replay')
            state['next_action']+=1
            source=state['source']
            caps={k:v-source[k] for k,v in dict(model_requests=10,joint_tokens=50000,tool_calls=12,wall_seconds=900).items()}
            if min(caps.values())<=0:raise LiveAdmissionDenied('D9_no_remaining_budget')
            if checkpoint_path!=state['checkpoint_path']:raise LiveAdmissionDenied('D9_wrong_checkpoint')
            action=name
        state['quota'].reserve(name,caps)
        ident=configuration_identity(self.settings,'worker-0')
        expected=dict(repository_commit=self.commit,pilot_manifest_sha256=binding.cohort_manifest_sha256,
            candidate_ids=(binding.case.task.task_id,),checkpoint_ids=binding.checkpoint_ids,binding_hash=binding.commitment,
            **{k:ident[k] for k in ('model_id','model_version','endpoint','endpoint_id','worker_id','prompt_version',
                'generation_config_hash','sdk_version','smolagents_version')})
        utc=AuthorizationClock(self.output/binding.case.task.task_id/(name+'_clock.jsonl'),monotonic=self.clock,on_failure=self.abort)
        now=utc();nonce=canonical_hash(dict(batch=self.digest,task=binding.commitment,phase=name))
        auth=LiveGateAuthorization(**expected,approval_id=nonce,approval_scope='GATE_B1_SINGLE_CHECKPOINT',
            approved_by='D9_fixture' if self.offline else APPROVAL,issued_at=now.isoformat(),
            expires_at=(now+timedelta(seconds=caps['wall_seconds'])).isoformat(),permitted_actions=(action,),
            maximum_branch_count=1,maximum_model_requests=caps['model_requests'],maximum_network_requests=caps['model_requests'],
            maximum_prompt_tokens=caps['joint_tokens'],maximum_completion_tokens=caps['model_requests']*1024,
            maximum_wall_time=caps['wall_seconds'],maximum_compute_or_cost_budget=caps['wall_seconds'],
            compute_budget_unit='provider_wall_seconds',allowed_network_destinations=(origin(ident['endpoint']),),authorization_nonce=nonce)
        session=AuthorizationSession(ApprovalEnvelope(auth,self.digest.encode()),verifier=_PhaseVerifier(self,auth.digest),
            ledger=self.ledger,expected=expected,maximum_total_tokens=caps['joint_tokens'],clock=self.clock,utc_clock=utc)
        phase=dict(name=name,session=session,caps=caps,pending={},adapter=None,checkpoint_path=checkpoint_path)
        state['phase']=phase
        def snapshot():phase['snapshot']=(session.requests,session.model_requests,session.prompt_tokens,session.completion_tokens,session.compute_seconds,session.started)
        snapshot();reserve,settle=session.reserve_request,session.settle
        def guarded_reserve(**kwargs):
            self.check();ticket=reserve(**kwargs);phase['pending'][id(ticket)]=ticket;snapshot();return ticket
        def guarded_settle(ticket,**kwargs):
            self.check()
            if phase['pending'].get(id(ticket)) is not ticket:self.abort();raise LiveAdmissionDenied('D9_ticket_replay')
            settle(ticket,**kwargs);del phase['pending'][id(ticket)];snapshot()
        session.reserve_request,session.settle=guarded_reserve,guarded_settle
        if name!='source':session.begin_branch(binding.case.task.task_id,binding.checkpoint_ids[0],name)
        return session

    def finish_phase(self,*,tool_delta,wall,censored=False):
        self.check();state=self.active;p=state['phase'];s=p['session']
        if (s.failed or p['pending']) and not censored:
            self.abort();raise LiveAdmissionDenied('D9_uncertain_phase_usage')
        actual=dict(model_requests=s.model_requests,joint_tokens=s.prompt_tokens+s.completion_tokens,
            tool_calls=tool_delta,wall_seconds=wall)
        state['quota'].settle(p['name'],actual)
        s.close();receipt=dict(phase=p['name'],cost=actual,prompt_tokens=s.prompt_tokens,
            completion_tokens=s.completion_tokens,session=s.receipt(),
            infrastructure_censored=censored,usage_may_be_conservative=bool(p['pending']),
            retained_unknown_reservations=list(p['pending'].values()))
        state['phases'].append(receipt);state['phase']=None
        return receipt

    def bind_checkpoint(self,path):
        self.check();state=self.active
        if state['phase'] or state['source'] or len(state['phases'])!=1:raise LiveAdmissionDenied('D9_source_not_closed')
        m=json.loads((path/'manifest.json').read_text())
        b=m['runtime_state']['budget_state'];s=state['phases'][0]['cost']
        if (m['identity']['task_id']!=state['binding'].case.task.task_id
                or m['identity']['checkpoint_id']!=state['binding'].checkpoint_ids[0]
                or b['model_calls_used']!=s['model_requests'] or b['tool_calls_used']!=s['tool_calls']
                or b['prompt_tokens_used']+b['completion_tokens_used']!=s['joint_tokens']):
            self.abort();raise LiveAdmissionDenied('D9_source_ledger_checkpoint_mismatch')
        state['source']=dict(s);state['checkpoint_path']=path
        state['source_runtime_budget']=b

    def finish_task(self,censored=False):
        self.check();state=self.active
        if state['phase'] or (not censored and state['source'] and state['next_action']!=3):
            self.abort();raise LiveAdmissionDenied('D9_incomplete_task')
        actual={k:sum(p['cost'][k] for p in state['phases']) for k in PHYSICAL_TASK}
        self.quota.settle(state['binding'].case.task.task_id,actual)
        self.receipts.append(dict(task_id=state['binding'].case.task.task_id,phases=state['phases'],cost=actual,
            infrastructure_censored=censored))
        self.active=None;self.index+=1

    def abort(self):
        self.failed=True
        if hasattr(self,'quota'):self.quota.stop()

    def close(self,allow_partial=False):
        self.check()
        if self.active or self.prepared or (not allow_partial and self.index!=48):raise LiveAdmissionDenied('D9_batch_incomplete')
        self.closed=True

    def censor_task(self) -> None:
        state=self.active
        if not state:raise LiveAdmissionDenied('D9_no_active_censored_task')
        p=state['phase'];s=p['session']
        self.finish_phase(tool_delta=state.get('observed_tool_delta',0),wall=self.clock()-s.started,censored=True)
        self.finish_task(censored=True)


def open_batch(*,root,output,run_id,ledger,offline=False,approved_commit=None,approved_manifest=None,clock=time.monotonic):
    return D9Batch(TOKEN,root=root,output=output,run_id=run_id,ledger=ledger,offline=offline,
        reference=('offline:'+run_id) if offline else APPROVAL,clock=clock,
        approved_commit=approved_commit,approved_manifest=approved_manifest)
