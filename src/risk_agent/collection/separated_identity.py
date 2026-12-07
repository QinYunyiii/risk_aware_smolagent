"""Finite two-phase D7 admission. Importing or planning performs no network I/O."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import traceback

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark.schema import validate_identifier
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied, _date
from risk_agent.intervention.live_preflight import git_head, require_clean_worktree
from risk_agent.intervention.model_backed_runner import publish_manifest, write_json
from risk_agent.intervention.standing_authorization import DurableQuota
from risk_agent.intervention.standing_preflight import SSH_SOURCE, StandingPreflight
from .separated_identity_remote import PROFILE, WEIGHT_BYTES, build_remote_program
from .separated_identity_evidence import deny, validate_packet

MANIFEST = 'docs/phase2/audits/p2_d7_separated_identity_manifest.json'
ACCEPTANCE = 'docs/phase2/audits/p2_d7_separated_identity_acceptance.json'
LIMITS = dict(prepare_seconds=14400, online_seconds=1050, whole_seconds=15450,
              ssh=2, authenticated_get=1, weight_bytes=WEIGHT_BYTES)
_FACTORY = object()


class SeparatedIdentityRun:
    def __init__(self, token, *, root, output, run_id, reference, ledger,
                 offline, clock=time.monotonic):
        if token is not _FACTORY:
            raise LiveAdmissionDenied('separated_factory_required')
        from .d7_admission import dependency_hashes, PRIMARY
        validate_identifier(run_id, 'run_id')
        self.root, self.output = root.resolve(), output.resolve()
        self.run_id, self.reference, self.ledger, self.offline, self.clock = run_id, reference, ledger, offline, clock
        self.commit = git_head(root); self.dependencies = dependency_hashes(root)
        self.started = clock(); self.online_started = None; self.phase = 'prepare'
        self._phase_anchor=('prepare',None)
        self.failed = self.closed = False; self.preparation = None; self.preparation_hash = None
        self.binding = dict(profile=PROFILE, repository_commit=self.commit,
            dependencies_sha256=canonical_hash(self.dependencies), run_id=run_id,
            approval_reference=reference, task_id=PRIMARY, worker_id='worker-0')
        self.digest = canonical_hash(self.binding)
        self.binding['preparation_id'] = self.digest
        self._seal = canonical_hash(self.binding)
        self._scope = (self.root,self.output,self.run_id,self.reference,self.offline,self.commit,self.started,self.clock)
        self.ledger.claim_record('p2d7:separated:approval:'+reference, self.digest)
        self.ledger.claim_record('p2d7:separated:run:'+run_id, self.digest)
        self.quota = DurableQuota(output/'paired_quota.json', limits={
            'ssh':2, 'get':1, 'weight_bytes':WEIGHT_BYTES}, scope=self.digest)

    def abort(self):
        self.failed = True
        self.quota.stop()

    def check(self):
        from .d7_admission import dependency_hashes
        self.ledger.validate_storage()
        elapsed = self.clock()-self.started
        valid = (not self.failed and not self.closed and 0 <= elapsed < 15450
            and self._scope == (self.root,self.output,self.run_id,self.reference,self.offline,self.commit,self.started,self.clock)
            and canonical_hash(self.binding) == self._seal
            and self._phase_anchor==(self.phase,self.online_started)
            and self.dependencies == dependency_hashes(self.root) and git_head(self.root) == self.commit)
        valid = valid and (elapsed < 14400 if self.phase == 'prepare' else
            self.phase == 'online' and self.online_started is not None and 0 <= self.clock()-self.online_started < 1050)
        if self.preparation is not None:
            valid = valid and canonical_hash(self.preparation) == self.preparation_hash
        if not valid:
            self.abort(); raise LiveAdmissionDenied('separated_scope_changed_expired_or_failed')
        if not self.offline:
            require_clean_worktree(self.root)

    def reserve(self, phase):
        try:
            self.check()
            deny(phase == self.phase and phase in ('prepare','online'), 'separated_phase_order')
            self.quota.reserve(phase, dict(ssh=1,get=0,weight_bytes=WEIGHT_BYTES if phase=='prepare' else 0))
        except BaseException:
            self.abort();raise

    def accept_preparation(self, packet):
        self.check()
        deny(self.phase == 'prepare' and self.preparation is None, 'separated_prepare_once')
        validate_packet(packet, phase='prepare', binding=self.binding, root=self.root)
        deny('prepare' in self.quota.receipt()['claims'], 'unreserved_preparation_receipt')
        self.preparation = json.loads(json.dumps(packet)); self.preparation_hash = canonical_hash(packet)
        write_json(self.output/'full_preparation_receipt.json', packet)

    def begin_online(self):
        self.check()
        deny(self.preparation is not None and self.phase=='prepare', 'separated_complete_preparation_required')
        observed=_date(self.preparation['document']['metadata']['observed_at'])
        age=(datetime.now(timezone.utc)-observed).total_seconds()
        deny(0 <= age <= 600,'separated_preparation_not_fresh_before_online')
        # Claim by preparation ID, not arbitrary output path. Failed admission
        # still consumes it, so a crash cannot resurrect a spent preparation.
        self.ledger.claim_record('p2d7:separated:consume:'+self.binding['preparation_id'], self.preparation_hash)
        self.online_started = self.clock(); self.phase = 'online'
        self._phase_anchor=(self.phase,self.online_started)

    def reserve_get(self):
        try:
            self.check(); deny(self.phase=='online','separated_GET_before_online')
            self.quota.reserve('get',dict(ssh=0,get=1,weight_bytes=0))
        except BaseException:
            self.abort();raise

    def close(self):
        self.check()
        deny(self.phase=='online' and set(self.quota.receipt()['claims'])=={'prepare','online','get'},
             'separated_incomplete_run')
        self.closed = True


def open_offline_run(*, root, output, run_id, ledger, clock=time.monotonic):
    return SeparatedIdentityRun(_FACTORY,root=root,output=output,run_id=run_id,
        reference='OFFLINE_SEPARATED:'+run_id,ledger=ledger,offline=True,clock=clock)


def open_live_run(*, root, output, run_id, reference, approved_commit, approved_manifest_sha256,
                  confirm_full_preparation_and_single_gate=False):
    from .d7_admission import dependency_hashes, PRIMARY
    deny(confirm_full_preparation_and_single_gate is True
         and reference.startswith('USER_CONFIRMED_P2_D7_SEPARATED_STAGE3_'),
         'NEW_EXPLICIT_SEPARATED_PREPARATION_AND_GATE_APPROVAL_REQUIRED')
    require_clean_worktree(root)
    deny(git_head(root)==approved_commit,'separated_approved_HEAD_mismatch')
    path = root/MANIFEST
    deny(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==approved_manifest_sha256,
         'separated_approved_manifest_mismatch')
    m = json.loads(path.read_text()); dependencies = dependency_hashes(root)
    deny(m['profile']==PROFILE and m['limits']==LIMITS and m['dependencies']==dependencies
         and m['task_id']==PRIMARY and m['worker_id']=='worker-0'
         and m['research_dataset_eligible'] is False,'separated_manifest_scope_changed')
    from .d7_budget import TOTAL,SOURCE_CAPS,CONTINUE_RESERVE
    from .d7_admission import settings_for_gate
    from .saved_expansion_cases import load_saved_cases
    from .answer_contracts import AnswerContracts,PublicAnswerTask
    from .final_answer_contract import wire_for_domain,prompt_templates
    from .separated_identity_remote import FILE_SIZES
    case=next(c for c in load_saved_cases(root) if c.task.task_id==PRIMARY)
    contract=AnswerContracts(root).bind(PublicAnswerTask.from_document(json.loads((root/case.source_path).read_text())))
    deny(m['file_sizes']==FILE_SIZES and m['source_attempts']==1 and m['maximum_checkpoints']==1
         and m['independent_continues']==1 and m['shared_task_budget']==TOTAL
         and m['source_caps']==SOURCE_CAPS and m['continue_minimum_reserve']==CONTINUE_RESERVE
         and m['answer_contract_hash']==contract.digest
         and m['expected_wire_hash']==canonical_hash(wire_for_domain(case.task.domain,contract))
         and m['prompt_template_hash']==canonical_hash(prompt_templates(contract))
         and m['model_id']==settings_for_gate(root).model_id and m['generation']==settings_for_gate(root).inference
         and m['original_task_prompt_sha256']==hashlib.sha256(case.task.prompt.encode()).hexdigest()
         and m['full_scan_freshness_seconds']==600 and m['identity_lifetime_seconds']==3600
         and m['automatic_retry'] is False and m['worker_failover'] is False,
         'separated_manifest_contract_budget_or_model_changed')
    receipt = json.loads((root/ACCEPTANCE).read_text())
    deny(receipt['status']=='PASS' and receipt['dependency_hash']==canonical_hash(dependencies),
         'separated_current_offline_acceptance_required')
    output=output.resolve()
    deny(output.is_relative_to((root/'runs').resolve()) and not output.exists(),'new_private_run_required')
    from risk_agent.intervention.user_confirmed_admission import _open_local_ledger
    return SeparatedIdentityRun(_FACTORY,root=root,output=output,run_id=run_id,reference=reference,
        ledger=_open_local_ledger(),offline=False)


def execute_identity_phase(run: SeparatedIdentityRun, *, phase: str) -> dict:
    """Exactly one owned SSH per phase, using the already reviewed command."""
    deny(type(run) is SeparatedIdentityRun and not run.offline, 'real_SSH_requires_live_separated_grant')
    deny(phase in ('prepare','refresh'),'separated_invalid_phase')
    run.reserve('prepare' if phase=='prepare' else 'online')
    out = run.output/('prepare' if phase=='prepare' else 'refresh')
    out.mkdir(mode=0o700,exist_ok=False)
    before = run.clock()
    program = build_remote_program(run.root, phase=phase, binding=run.binding,
        prepared_snapshot=run.preparation['document']['file_snapshot'] if phase=='refresh' else None)
    command = list(json.loads((run.root/SSH_SOURCE).read_text())['ssh_argv'])
    command[command.index('-E')+1] = str(out/'ssh_client.log')
    command[-1] = 'python3 -u -'
    deny(command[-2]=='risk-agent-remote' and not any(x in command for x in ('-L','-R','-D','-N'))
         and all(x in command for x in ('BatchMode=yes','StrictHostKeyChecking=yes',
             'ClearAllForwardings=yes','ConnectionAttempts=1','ConnectTimeout=15',
             'PasswordAuthentication=no','IdentitiesOnly=yes')), 'reviewed_separated_SSH_argv_changed')
    process=None;stdout=stderr=b'';error=None
    audit=dict(profile=PROFILE,phase=phase,binding=run.binding,ssh_attempts=1,remote_commands=1,
        tunnels_created=0,automatic_retries=0,batch_mode=True,strict_host_key_checking=True,
        clear_all_forwardings=True,collector_sha256=hashlib.sha256((run.root/'scripts/collect_worker1_identity.py').read_bytes()).hexdigest(),
        program_sha256=hashlib.sha256(program).hexdigest(),timeout_seconds=14375 if phase=='prepare' else 100)
    try:
        process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
        audit['local_ssh_pid']=process.pid
        try:
            stdout,stderr=process.communicate(input=program,timeout=audit['timeout_seconds'])
        except subprocess.TimeoutExpired:
            audit['local_timeout']=True;os.killpg(process.pid,signal.SIGTERM)
            try:stdout,stderr=process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid,signal.SIGKILL);stdout,stderr=process.communicate(timeout=5)
    except BaseException:
        error=traceback.format_exc()
    finally:
        if process is not None and process.poll() is None:
            os.killpg(process.pid,signal.SIGTERM)
            try:stdout,stderr=process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid,signal.SIGKILL);stdout,stderr=process.communicate(timeout=5)
        # Release even if disk/log writes fail. No failure to persist evidence
        # can authorize another attempt or leave our proxy cleanup unattempted.
        try:release=StandingPreflight._release_proxy(stderr)
        except BaseException as exc:release=dict(released=False,error_type=type(exc).__name__)
        log=(out/'ssh_client.log').read_text(errors='replace') if (out/'ssh_client.log').exists() else ''
        audit.update(ssh_exit_code=process.returncode if process else None,
            ssh_process_reaped=process is not None and process.poll() is not None,
            stdout_sha256=hashlib.sha256(stdout).hexdigest(),stderr_sha256=hashlib.sha256(stderr).hexdigest(),
            elapsed_seconds=run.clock()-before,publickey_authenticated='using "publickey"' in log,
            remote_exit_status_zero='Exit status 0' in log,release_confirmed=release.get('released') is True,
            exception_chain=error)
        try:
            (out/'stdout.raw').write_bytes(stdout);(out/'stderr.raw').write_bytes(stderr)
            write_json(out/'resource_release.json',release)
            write_json(out/'ssh_audit.json',audit);publish_manifest(out)
        except BaseException:
            run.abort();raise
    try:
        deny(error is None,'separated_SSH_exception')
        packet=dict(document=json.loads(stdout),raw_stdout_utf8=stdout.decode(),ssh_audit=audit)
        validate_packet(packet,phase=phase,binding=run.binding,root=run.root)
        run.check()
        return packet
    except BaseException:
        run.abort();raise
