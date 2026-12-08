"""Exact residual scope admission, retained parent charges and shared V2 clock."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import time

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.benchmark.schema import validate_identifier
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.live_preflight import git_head, require_clean_worktree
from risk_agent.intervention.model_backed_runner import write_json
from risk_agent.intervention.standing_authorization import DurableQuota
from risk_agent_d9.d9_admission import D9Batch, D9Binding, PHYSICAL_TASK, settings_for_pilot
from risk_agent_d9.d9_cases import render_pilot, case_record, contract_for
from risk_agent_d9.d9_runner import scoped
from risk_agent_d91.time_evidence import TimeEvidenceSession, require, iso
from risk_agent_d92.budget_revision import MANIFEST_PATH, parent_documents, revised_budget, validate_spec

APPROVED_BASE = '8153fbe24af2d44630ad041bb1ef4afaf79b47bb'
APPROVED_MANIFEST = 'b15f8c87ecd3283db83ad4cb1a91085c14f46cff463468dcdac3c80959e83bec'
APPROVAL = 'USER_CONFIRMED_P2_D9_CONTINUATION28_V2_20261209_01'
ACCEPTANCE = 'docs/phase2/audits/p2_d93_production_acceptance.json'
TOKEN = object()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dependencies(root: Path) -> dict:
    m=json.loads((root/MANIFEST_PATH).read_text())
    paths=set(m['parent_dependencies']) | set(m['dependencies'])
    paths.update(p.relative_to(root).as_posix() for p in (root/'src/risk_agent_d93').glob('*.py'))
    paths.add('scripts/run_p2_d9_continuation_v2.py')
    paths.update(['docs/phase2/audits/p2_d7_single_positive_manifest.json',
                  'runs/connection_repairs/communication_repair_20261206_001/tunnel_ready.json'])
    return {p:sha(root/p) for p in sorted(paths)}


class ClockBridge:
    """Use the SAME V2 clock for B0, identity and every Source/action session."""
    def __init__(self, context: TimeEvidenceSession, path: Path, on_failure):
        self.context,self.path,self.on_failure=context,path,on_failure
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('x'):pass
        self.size=0;self.sequence=0

    def __call__(self):
        try:
            sample=self.context.now()
            now=datetime.fromisoformat(iso(self.context._effective_utc_ns))
            row=dict(sequence=self.sequence,raw_local_wall_utc=sample.wall_utc,
                local_monotonic_ns=sample.monotonic_ns,local_boot_id=sample.boot_id,
                local_clock_domain_id=sample.domain_id,effective_utc=now.isoformat(),
                basis='shared_V2_monotonic_high_water_not_remote_raw_UTC')
            with self.path.open('r+') as f:
                require(os.fstat(f.fileno()).st_size==self.size,'D93_clock_journal_changed')
                f.seek(0,os.SEEK_END);f.write(json.dumps(row,sort_keys=True)+'\n');f.flush();os.fsync(f.fileno())
                self.size=os.fstat(f.fileno()).st_size
            self.sequence+=1
            return now
        except BaseException:
            self.on_failure();raise


class ContinuationBatch(D9Batch):
    """Original task/phase safety state machine, finite 28-task parent boundary."""
    def __init__(self,token,*,root,output,run_id,ledger,offline,clock=time.monotonic,sample=None,
                 approved_execution_commit=None,confirm_new_code_binding=False):
        require(token is TOKEN,'D93_factory_required')
        validate_identifier(run_id,'run_id')
        self.root,self.output,self.run_id=root.resolve(),output.resolve(),run_id
        self.offline,self.ledger,self.clock=offline,ledger,clock
        self.reference='offline:'+run_id if offline else APPROVAL
        self.commit=git_head(root);self.manifest_sha=sha(root/MANIFEST_PATH)
        require(self.manifest_sha==APPROVED_MANIFEST,'D93_approved_manifest_changed')
        raw,parent=parent_documents(root)
        self.proposal=json.loads((root/MANIFEST_PATH).read_text());self.budget=revised_budget(raw)
        validate_spec(self.proposal,self.budget,parent=parent,raw=raw)
        for p,h in {**self.proposal['parent_dependencies'],**self.proposal['dependencies']}.items():
            require(sha(root/p)==h,'D93_frozen_dependency_changed:'+p)
        self.dependencies=dependencies(root)
        if not offline:
            require_clean_worktree(root)
            require(confirm_new_code_binding and self.commit==approved_execution_commit,
                    'D93_EXPLICIT_PRODUCTION_CODE_HEAD_APPROVAL_REQUIRED')
            require(run_id==self.proposal['new_run_id'] and
                self.output==root.resolve()/self.proposal['output_directory']/'authorization'
                and not self.output.parent.exists(),'D93_exact_new_output_and_run_required')
            receipt=json.loads((root/ACCEPTANCE).read_text())
            require(receipt['status']=='PASS' and receipt['manifest_sha256']==self.manifest_sha
                and receipt['dependencies_sha256']==canonical_hash(self.dependencies), 'D93_current_offline_acceptance_required')
        self.settings=settings_for_pilot(root)
        by={c.task.task_id:c for c in render_pilot(root)}
        self.cases=[by[c['task_id']] for c in self.proposal['remaining_tasks']]
        require([case_record(root,c) for c in self.cases]==self.proposal['remaining_tasks'],'D93_original_case_changed')
        self.count=28
        self.manifest={**self.proposal,'cases':self.proposal['remaining_tasks']}
        self._manifest_seal=canonical_hash(self.manifest)
        self._proposal_seal=canonical_hash(self.proposal);self._budget_seal=canonical_hash(self.budget)
        self.bindings=[D9Binding(c,run_id,self.manifest_sha) for c in self.cases]
        self.started=clock();self.index=0;self.active=None;self.failed=self.closed=False
        self.digest=canonical_hash(dict(reference=self.reference,run_id=run_id,commit=self.commit,
            manifest=self.manifest_sha,approved_base=APPROVED_BASE,offline=offline))
        self._scope=(self.root,self.output,self.run_id,self.reference,self.offline,self.settings,self.commit,self.started,self.clock)
        self._binding_seals=[b.commitment for b in self.bindings]
        self._case_seal=canonical_hash([dict(task=task_to_dict(c.task),fault=c.fault_case,slot=c.slot,hashes=c.hashes) for c in self.cases])
        # ALL validation precedes production nonce claims or output creation.
        nonce='offline:'+run_id if offline else self.proposal['proposed_authorization_nonce']
        ledger.claim_record('d93:approval:'+self.reference,self.digest)
        ledger.claim_record('d93:proposal_nonce:'+nonce,self.digest)
        ledger.claim_record('d93:run:'+run_id,self.digest)
        self.output.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.quota=DurableQuota(self.output/'cohort_quota.json',limits=self.budget['continuation_limit'],scope=self.digest)
        self.preflight_quota=DurableQuota(self.output/'preflight_quota.json',limits=self.budget['new_preflight_allowance'],scope=self.digest)
        self.receipts=[];self.prepared=None;self.warnings=[];self.stop_reason=None
        self.time_context=TimeEvidenceSession(ledger=ledger,directory=self.output/'clock_domain',sample=sample)
        self.utc=ClockBridge(self.time_context,self.output/'shared_clock.jsonl',self.abort)
        self._clock_identity=(self.time_context,self.utc)

    def check(self):
        if (canonical_hash(self.manifest)!=self._manifest_seal or canonical_hash(self.proposal)!=self._proposal_seal
                or canonical_hash(self.budget)!=self._budget_seal
                or (self.time_context,self.utc)!=self._clock_identity
                or self.clock()-self.started>=self.budget['continuation_cohort_wall_seconds']):
            self.abort();raise LiveAdmissionDenied('D93_scope_or_remaining_wall_changed')
        return scoped(D9Batch.check,PILOT=MANIFEST_PATH,dependency_hashes=dependencies)(self)

    def prepare_task(self,binding):
        self.check()
        require(not self.active and not self.prepared and self.index<self.count
                and binding is self.bindings[self.index],'D93_task_order_or_replay')
        self.quota.reserve(binding.case.task.task_id,PHYSICAL_TASK)
        self.ledger.claim_record('d93:task:'+self.run_id+':'+binding.case.task.task_id,binding.commitment)
        self.prepared=binding

    def open_task(self,binding,proof):
        self.check()
        require(not self.active and self.index<self.count and binding is self.bindings[self.index]
                and self.prepared is binding,'D93_task_scope_or_reservation_missing')
        if not self.offline:self.preflight.verify(binding,proof)
        self.prepared=None
        self.active=dict(binding=binding,proof=proof,started=self.clock(),source=None,phase=None,phases=[],
                         next_action=0,contract=contract_for(self.root,binding.case))
        self.active['quota']=DurableQuota(self.output/binding.case.task.task_id/'physical_quota.json',
                                         limits=PHYSICAL_TASK,scope=binding.commitment)

    def phase(self,name,checkpoint_path=None):
        def shared_clock(path,**kwargs):return ClockBridge(self.time_context,path,self.abort)
        return scoped(D9Batch.phase,AuthorizationClock=shared_clock,APPROVAL=self.reference)(self,name,checkpoint_path)

    def finish_task(self,censored=False):
        result=super().finish_task(censored=censored)
        self.can_start_next()  # also emit a last-task 80% warning when applicable
        return result

    def close(self,allow_partial=False):
        self.check()
        require(not self.active and not self.prepared and (allow_partial or self.index==self.count),'D93_incomplete_batch')
        self.closed=True


def open_batch(**kwargs):
    return ContinuationBatch(TOKEN,**kwargs)
