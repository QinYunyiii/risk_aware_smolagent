"""Single-task parent admission over the existing one-CP authorization primitive."""
from dataclasses import dataclass,replace
from datetime import datetime,timedelta,timezone
import hashlib,json,time
from pathlib import Path
from typing import Any,Callable
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import AuthorizationSession,ApprovalEnvelope,LiveGateAuthorization,LiveAdmissionDenied,NonceLedger,origin
from risk_agent.intervention.live_preflight import configuration_identity,git_head,require_clean_worktree
from risk_agent.intervention.standing_authorization import DurableQuota
from .answer_contracts import AnswerContracts,PublicAnswerTask,REGISTRY
from .saved_expansion_cases import load_saved_cases
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.benchmark.schema import validate_identifier
from .exploratory_clock import AuthorizationClock
from .d7_budget import PhaseBudget

PRIMARY='iexp_data_crossledger_balance_001'
BACKUP='iexp_file_manifest_report_crosscheck_001'
COHORT='p2_d7_answer_contract_v1'
PROMPT_VERSION='p2-d7-answer-contract-v1'
_FACTORY=object()


def settings_for_gate(root: Path) -> RemoteModelSettings:
    return replace(RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml'),prompt_version=PROMPT_VERSION)


def dependency_hashes(root: Path) -> dict[str,str]:
    old=json.loads((root/'docs/phase2/audits/exploratory_trajectory_manifest_v3.json').read_text())['files']
    names=set(old)|{p.relative_to(root).as_posix() for p in (root/'src/risk_agent').rglob('*.py')}|{'scripts/prepare_p2_d7_stage3.py','pyproject.toml','requirements.lock','scripts/run_p2_d7_single_positive.py','scripts/build_p2_d7_public_contracts.py','scripts/audit_p2_d7_answers.py',REGISTRY,'src/risk_agent/collection/answer_contracts.py','src/risk_agent/collection/final_answer_contract.py'}
    names.update(p.relative_to(root).as_posix() for p in (root/'src/risk_agent/collection').glob('d7_*.py'))
    names.update({'scripts/run_p2_d7_separated.py','scripts/prepare_p2_d7_separated.py'})
    return {n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in sorted(names)}


@dataclass(frozen=True)
class D7Binding:
    case: Any
    run_id: str
    cohort_manifest_sha256: str
    answer_contract_hash: str

    @property
    def checkpoint_ids(self):
        return ('cp_'+hashlib.sha256((self.run_id+':'+self.case.task.task_id+':d7:'+self.answer_contract_hash).encode()).hexdigest()[:40],)
    @property
    def record(self):
        return {'task_id':self.case.task.task_id,'worker_id':self.case.worker_id,'run_id':self.run_id,
                'hashes':self.case.hashes,'answer_contract_hash':self.answer_contract_hash,
                'cohort_manifest_sha256':self.cohort_manifest_sha256}
    @property
    def commitment(self):return canonical_hash(self.record)


class _ChildVerifier:
    def __init__(self,parent,digest):self.parent,self.digest=parent,digest
    def verify(self,envelope):
        self.parent.check()
        return envelope.authorization.digest==self.digest


class D7Session:
    def __init__(self,token: object,*,root: Path,output: Path,run_id: str,task_id: str,settings: RemoteModelSettings,reference: str,ledger: NonceLedger,offline: bool,clock: Callable[[],float]=time.monotonic,identity_run=None) -> None:
        if token is not _FACTORY:raise LiveAdmissionDenied('d7_factory_required')
        validate_identifier(run_id,'run_id')
        self.root,self.output,self.run_id=root.resolve(),output,run_id
        self.settings,self.reference,self.ledger,self.offline,self.clock=settings,reference,ledger,offline,clock
        if identity_run is not None:
            from .separated_identity import SeparatedIdentityRun
            if (type(identity_run) is not SeparatedIdentityRun or identity_run.offline!=offline
                or identity_run.root!=self.root or identity_run.run_id!=run_id
                or identity_run.phase!='online' or identity_run.reference!=reference
                or task_id!=PRIMARY or identity_run.clock is not clock):
                raise LiveAdmissionDenied('separated_parent_scope_mismatch')
            identity_run.check()
        self.identity_run=identity_run
        self.started=clock();self.commit=git_head(self.root)
        self.registry=AnswerContracts(self.root);self.dependencies=dependency_hashes(self.root)
        self.cases=load_saved_cases(self.root)
        case=next(c for c in self.cases if c.task.task_id==task_id)
        public=PublicAnswerTask.from_document(json.loads((self.root/case.source_path).read_text()))
        self.contract=self.registry.bind(public)
        from .final_answer_contract import wire_for_domain
        self.expected_wire_schema_hash=canonical_hash(wire_for_domain(case.task.domain,self.contract))
        self.digest=canonical_hash({'run':run_id,'reference':reference,'commit':self.commit,'task':task_id,
             'contract':self.contract.digest,'dependencies':self.dependencies,'offline':offline,'worker':case.worker_id,
             'separated_preparation':identity_run.preparation_hash if identity_run is not None else None})
        self.bindings=[D7Binding(case,run_id,canonical_hash(self.dependencies),self.contract.digest)]
        self._binding=self.bindings[0].commitment
        self._identity_digest=canonical_hash(configuration_identity(self.settings,case.worker_id))
        self._scope=(self.root,self.output,self.run_id,self.commit,self.settings,self.reference,self.offline,self.digest,self.identity_run)
        self.quota=DurableQuota(output/'single_task_quota.json',limits={'model_requests':10,'joint_tokens':50000,'tool_calls':12,'wall_seconds':900},scope=self.digest)
        ledger.claim_record('p2d7:approval:'+reference,self.digest);ledger.claim_record('p2d7:run:'+run_id,self.digest)
        self.active=None;self.index=0;self.failed=self.closed=False;self.last_phase_budget_failure=None

    def check(self) -> None:
        self.ledger.validate_storage()
        if (self.closed or self.failed or self.clock()-self.started>=1050 or
            self._scope!=(self.root,self.output,self.run_id,self.commit,self.settings,self.reference,self.offline,self.digest,self.identity_run)
            or len(self.bindings)!=1 or self.bindings[0].commitment!=self._binding):
            self.abort();raise LiveAdmissionDenied('d7_scope_closed_failed_expired_or_changed')
        if self.identity_run is not None:self.identity_run.check()
        case=self.bindings[0].case
        if (self.contract.digest!=self.bindings[0].answer_contract_hash or canonical_hash(self.dependencies)!=self.bindings[0].cohort_manifest_sha256
            or canonical_hash(task_to_dict(case.task))!=case.hashes['task_spec_hash']
            or canonical_hash(case.fault_case)!=case.hashes['fault_config_hash']
            or self.settings.prompt_version!=PROMPT_VERSION
            or canonical_hash(configuration_identity(self.settings,case.worker_id))!=self._identity_digest):
            self.abort();raise LiveAdmissionDenied('d7_case_contract_or_configuration_changed')
        if self.active and 'counter_snapshot' in self.active:
            s=self.active['session']
            current=(s.model_requests,s.prompt_tokens,s.completion_tokens,s.compute_seconds,s.started)
            if current!=self.active['counter_snapshot'] or s.clock is not self.clock:
                self.abort();raise LiveAdmissionDenied('d7_cumulative_ledger_reset_or_changed')
        if dependency_hashes(self.root)!=self.dependencies or git_head(self.root)!=self.commit:
            self.abort();raise LiveAdmissionDenied('d7_frozen_files_changed')
        if not self.offline:require_clean_worktree(self.root)

    def expected(self,binding: D7Binding) -> dict[str,Any]:
        ident=configuration_identity(self.settings,binding.case.worker_id)
        return dict(repository_commit=self.commit,pilot_manifest_sha256=binding.cohort_manifest_sha256,
            candidate_ids=(binding.case.task.task_id,),checkpoint_ids=binding.checkpoint_ids,binding_hash=binding.commitment,
            **{k:ident[k] for k in ('model_id','model_version','endpoint','endpoint_id','worker_id','prompt_version','generation_config_hash','sdk_version','smolagents_version')})

    def open_task(self,task_id: str,*,prerequisites: dict|None=None) -> tuple[D7Binding,AuthorizationSession]:
        self.check()
        if self.active or self.index or task_id!=self.bindings[0].case.task.task_id:
            self.abort();raise LiveAdmissionDenied('d7_one_task_once_only')
        binding=self.bindings[0]
        if not self.offline:
            from .d7_preflight import D7Preflight
            from .separated_identity_preflight import SeparatedD7Preflight
            expected=SeparatedD7Preflight if self.identity_run is not None else D7Preflight
            if type(getattr(self,'_preflight',None)) is not expected:raise LiveAdmissionDenied('d7_sealed_preflight_required')
            self._preflight.verify_task_receipt(binding,prerequisites)
        self.quota.reserve('task',{'model_requests':10,'joint_tokens':50000,'tool_calls':12,'wall_seconds':900})
        effective=AuthorizationClock(self.output/'task_clock.jsonl',monotonic=self.clock,on_failure=self.abort)
        now=effective();nonce=canonical_hash({'scope':self.digest,'kind':'source-and-continue'})
        expected=self.expected(binding)
        a=LiveGateAuthorization(**expected,approval_id=nonce,approval_scope='GATE_B1_SINGLE_CHECKPOINT',
            approved_by='d7_offline_fixture' if self.offline else 'explicit_d7_single_task_approval',
            issued_at=now.isoformat(),expires_at=(now+timedelta(seconds=900)).isoformat(),
            permitted_actions=('CONTINUE',),maximum_branch_count=1,maximum_model_requests=10,maximum_network_requests=10,
            maximum_prompt_tokens=50000,maximum_completion_tokens=10240,maximum_wall_time=900,
            maximum_compute_or_cost_budget=900,compute_budget_unit='provider_wall_seconds',
            allowed_network_destinations=(origin(expected['endpoint']),),authorization_nonce=nonce)
        session=AuthorizationSession(ApprovalEnvelope(a,self.digest.encode()),verifier=_ChildVerifier(self,a.digest),
            ledger=self.ledger,expected=expected,maximum_total_tokens=50000,clock=self.clock,utc_clock=effective)
        session._d7_pending={}
        reserve=session.reserve_request;settle=session.settle
        def reserve_once(**kwargs):
            self.check()
            ticket=reserve(**kwargs);session._d7_pending[id(ticket)]=ticket
            self.active['counter_snapshot']=(session.model_requests,session.prompt_tokens,session.completion_tokens,session.compute_seconds,session.started)
            return ticket
        def settle_once(ticket,**kwargs):
            if session._d7_pending.get(id(ticket)) is not ticket:
                self.abort();raise LiveAdmissionDenied('d7_reservation_identity_changed')
            self.check()
            try:settle(ticket,**kwargs)
            except BaseException:
                self.abort();raise
            del session._d7_pending[id(ticket)]
            self.active['counter_snapshot']=(session.model_requests,session.prompt_tokens,session.completion_tokens,session.compute_seconds,session.started)
        session.reserve_request=reserve_once;session.settle=settle_once
        self.active={'binding':binding,'session':session,'phase':'source','prerequisites':prerequisites,'budget':PhaseBudget(session),'adapters':set(),
                     'counter_snapshot':(session.model_requests,session.prompt_tokens,session.completion_tokens,session.compute_seconds,session.started)}
        return binding,session

    def assert_adapter(self,binding: D7Binding,session: AuthorizationSession,phase: str) -> None:
        self.check();a=self.active
        if not a or a['binding'] is not binding or a['session'] is not session or a['phase']!=phase or a['budget'].phase!=phase:
            self.abort();raise LiveAdmissionDenied('d7_adapter_scope_or_phase_changed')
        if any(getattr(session.authorization,k)!=v for k,v in self.expected(binding).items()) or session.maximum_total_tokens!=50000:
            self.abort();raise LiveAdmissionDenied('d7_child_binding_changed')
        if not self.offline:
            proof=a['prerequisites']
            if self._preflight._proof_hash(proof)!=self._preflight._receipt_hashes.get(binding.case.task.task_id):
                self.abort();raise LiveAdmissionDenied('d7_sealed_preflight_receipt_changed')
        session.check()

    def enter_continue(self,binding: D7Binding,session: AuthorizationSession,primary_id: str) -> None:
        self.assert_adapter(binding,session,'source')
        if primary_id!=binding.checkpoint_ids[0]:self.abort();raise LiveAdmissionDenied('d7_checkpoint_out_of_scope')
        if session.model_requests!=1:
            self.abort();raise LiveAdmissionDenied('d7_source_prefix_must_use_one_model_request')
        receipt=self.active['budget'].enter_continue()
        (self.output/'budget_handoff.json').write_text(json.dumps(receipt,indent=2)+'\n')
        session.begin_branch(binding.case.task.task_id,primary_id,'CONTINUE')
        self.active['phase']='reference_continue'

    def finish_task(self,session: AuthorizationSession,*,tool_calls: int,wall: float) -> None:
        self.check()
        if self.active['session'] is not session or session.failed or session._d7_pending:raise LiveAdmissionDenied('d7_failed_session')
        if tool_calls!=self.active['budget'].total_tools:
            self.abort();raise LiveAdmissionDenied('d7_tool_ledger_mismatch')
        self.quota.settle('task',{'model_requests':session.model_requests,'joint_tokens':session.prompt_tokens+session.completion_tokens,'tool_calls':tool_calls,'wall_seconds':wall})
        session.close();self.last_phase_budget_failure=self.active.get('phase_budget_failure');self.active=None;self.index=1

    def abort(self) -> None:
        self.failed=True
        if hasattr(self,'quota'):self.quota.stop()
    def close(self) -> None:
        if self.active or self.index!=1:self.abort()
        self.closed=True


def open_offline_session(*,root,output,run_id,task_id,ledger,settings=None,clock=time.monotonic):
    return D7Session(_FACTORY,root=root,output=output,run_id=run_id,task_id=task_id,
        settings=settings or settings_for_gate(root),reference='offline:'+run_id,ledger=ledger,offline=True,clock=clock)


def open_live_session(*,root,output,run_id,approval_reference,approved_repository_commit,
                      approved_manifest_sha256,confirm_live_single_task=False,task_id=PRIMARY,
                      worker_id='worker-0'):
    """No network or ledger mutation before all explicit future grant checks."""
    if (confirm_live_single_task is not True or not approval_reference.startswith('USER_CONFIRMED_P2_D7_STAGE3_')
            or task_id!=PRIMARY or worker_id!='worker-0'):
        raise LiveAdmissionDenied('NEW_EXPLICIT_D7_STAGE3_SINGLE_TASK_APPROVAL_REQUIRED')
    require_clean_worktree(root)
    if git_head(root)!=approved_repository_commit:raise LiveAdmissionDenied('d7_approved_commit_mismatch')
    path=root/'docs/phase2/audits/p2_d7_single_positive_manifest.json'
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=approved_manifest_sha256:
        raise LiveAdmissionDenied('d7_approved_manifest_mismatch')
    manifest=json.loads(path.read_text())
    from .d7_budget import TOTAL,SOURCE_CAPS,CONTINUE_RESERVE
    expected_scope={'primary_task':PRIMARY,'worker_id':'worker-0','source_attempts':1,'independent_continues':1,'maximum_checkpoints':1,
        'shared_total':TOTAL,'source_caps':SOURCE_CAPS,'continue_minimum_reserve':CONTINUE_RESERVE,
        'research_dataset_eligible':False,'automatic_retry':False,'worker_failover':False}
    if any(manifest.get(k)!=v for k,v in expected_scope.items()):raise LiveAdmissionDenied('d7_manifest_scope_mismatch')
    if manifest['dependencies']!=dependency_hashes(root) or manifest['primary_task']!=PRIMARY:
        raise LiveAdmissionDenied('d7_frozen_dependency_mismatch')
    acceptance=json.loads((root/'docs/phase2/audits/p2_d7_stage2_acceptance.json').read_text())
    if acceptance['status']!='PASS' or acceptance['dependency_hash']!=canonical_hash(dependency_hashes(root)):
        raise LiveAdmissionDenied('d7_current_offline_acceptance_required')
    from .final_answer_contract import wire_for_domain,prompt_templates
    case=next(c for c in load_saved_cases(root) if c.task.task_id==PRIMARY)
    contract=AnswerContracts(root).bind(PublicAnswerTask.from_document(json.loads((root/case.source_path).read_text())))
    if (manifest['answer_contract_hash']!=contract.digest or manifest['expected_sdk_wire_schema_hash']!=canonical_hash(wire_for_domain(case.task.domain,contract))
        or manifest['controller_prompt_template_hash']!=canonical_hash(prompt_templates(contract))):
        raise LiveAdmissionDenied('d7_manifest_contract_or_prompt_mismatch')
    from risk_agent.intervention.user_confirmed_admission import _open_local_ledger
    return D7Session(_FACTORY,root=root,output=output,run_id=run_id,task_id=PRIMARY,
        settings=settings_for_gate(root),reference=approval_reference,ledger=_open_local_ledger(),offline=False)
