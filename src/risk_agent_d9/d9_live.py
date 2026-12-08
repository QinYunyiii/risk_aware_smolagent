"""Explicitly approved D9 preflight and single-use batch orchestration."""
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied,_date
from risk_agent.intervention.live_preflight import configuration_identity,tls_metadata,verify_server_identity
from risk_agent.intervention.standing_preflight import SSH_SOURCE,StandingPreflight
from risk_agent.intervention.user_confirmed_admission import _open_local_ledger
from risk_agent.intervention.model_backed_runner import write_json,publish_manifest,exception_chain
from .d9_admission import open_batch,D9Batch,TransientServiceFailure
from .d9_runner import D9Runner,scoped
from risk_agent.collection.d7_connection import check_existing_connection
from risk_agent.collection.separated_identity import execute_identity_phase
from risk_agent.collection.separated_identity_remote import PROFILE,WEIGHT_BYTES
from risk_agent.collection.separated_identity_evidence import SeparatedIdentityVerifier,validate_pair
from risk_agent.collection.exploratory_preflight import ExpansionPreflight


class D9IdentityEpoch:
    """New D9 producer gate reuses the strict SSH body, never old D7 approval."""
    def __init__(self,batch,output,bindings):
        if type(batch) is not D9Batch or batch.offline:
            raise LiveAdmissionDenied('D9_real_epoch_requires_live_parent')
        self.batch,self.root,self.output=batch,batch.root,output
        self.run_id,self.reference,self.offline,self.clock=batch.run_id,batch.reference,False,batch.clock
        self.base=output;output.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.binding=dict(profile=PROFILE,repository_commit=batch.commit,run_id=batch.run_id,
            approval_reference=batch.reference,worker_id='worker-0',
            task_allowlist=[b.case.task.task_id for b in bindings],epoch=output.name,
            cohort_manifest_sha256=bindings[0].cohort_manifest_sha256)
        self.seal=canonical_hash(self.binding);self.preparation=None;self.calls=[];self.phase_started=None

    def check(self):
        self.batch.check()
        if canonical_hash(self.binding)!=self.seal:raise LiveAdmissionDenied('D9_epoch_scope_changed')
        if self.phase_started is not None and self.clock()-self.phase_started>=14400:
            self.abort();raise LiveAdmissionDenied('D9_identity_phase_deadline')

    def abort(self):self.batch.abort()

    def reserve(self,phase):
        self.check()
        if phase=='prepare':
            if self.calls:raise LiveAdmissionDenied('D9_identity_preparation_replay')
        elif phase=='online':
            if self.preparation is None or len(self.calls)>6:raise LiveAdmissionDenied('D9_epoch_without_preparation_or_exhausted')
        else:raise LiveAdmissionDenied('D9_identity_invalid_phase')
        key=self.base.name+':'+str(len(self.calls))+':'+phase
        self.batch.preflight_quota.reserve(key,dict(ssh=1,get=0,weight_bytes=WEIGHT_BYTES if phase=='prepare' else 0))
        self.calls.append(phase)

    def execute(self,phase,task=None):
        self.output=self.base if phase=='prepare' else self.base/task
        if phase!='prepare':self.output.mkdir(mode=0o700,exist_ok=False)
        self.phase_started=self.clock()
        method=scoped(execute_identity_phase,SeparatedIdentityRun=D9IdentityEpoch)
        packet=method(self,phase=phase)
        self.phase_started=None
        if phase=='prepare':self.preparation=packet
        return packet


class D9Preflight:
    def __init__(self,batch,output):
        if type(batch) is not D9Batch or batch.offline:
            raise LiveAdmissionDenied('D9_real_preflight_requires_live_parent')
        self.batch,self.root,self.settings,self.output=batch,batch.root,batch.settings,output
        output.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.cache={};self.epoch=None;self.receipts={};self._verifier=None
        batch.preflight=self

    def _next(self,kind,worker):
        self.batch.check()
        if kind!='get' or worker!='worker-0':raise LiveAdmissionDenied('D9_only_worker0_models_GET')
        binding=self.batch.bindings[self.batch.index]
        self.batch.preflight_quota.reserve('get:'+binding.case.task.task_id,dict(ssh=0,get=1,weight_bytes=0))
        out=self.output/('get_'+binding.case.task.task_id);out.mkdir(mode=0o700,exist_ok=False)
        return out

    def __call__(self,binding):
        self.batch.check()
        if binding is not self.batch.bindings[self.batch.index] or binding.case.task.task_id in self.receipts:
            raise LiveAdmissionDenied('D9_preflight_out_of_order_or_replay')
        if self.batch.index%6==0:
            self.epoch=D9IdentityEpoch(self.batch,self.output/f'epoch_{self.batch.index//6+1:02}',
                self.batch.bindings[self.batch.index:self.batch.index+6])
            self.epoch.execute('prepare')
        epoch=self.epoch
        if binding.case.task.task_id not in epoch.binding['task_allowlist']:
            raise LiveAdmissionDenied('D9_task_outside_identity_epoch')
        refresh=epoch.execute('refresh',binding.case.task.task_id)
        now=datetime.now(timezone.utc)
        verifier=SeparatedIdentityVerifier(root=self.root,settings=self.settings,binding=epoch.binding,
            preparation=epoch.preparation,refresh=refresh,now=now)
        if (_date(verifier.evidence.expires_at)-now).total_seconds()<3000:
            raise LiveAdmissionDenied('D9_epoch_cannot_cover_full_checkpoint_control_budget')
        self._verifier=verifier;self.cache['worker-0']={'server_evidence':verifier.evidence.proof}
        def decode(raw):
            if raw!=verifier.evidence.proof:raise LiveAdmissionDenied('D9_B0_identity_changed')
            verifier.verify(verifier.evidence);return verifier.evidence
        get=scoped(ExpansionPreflight._get,decode_user_server_evidence=decode)
        b0=get(self,'worker-0')['b0']
        proof=dict(evidence=verifier.evidence,verifier=verifier,b0=b0,epoch=epoch)
        self.receipts[binding.case.task.task_id]=(proof,canonical_hash(dict(b0=b0,evidence=hashlib.sha256(verifier.evidence.proof).hexdigest())))
        self.verify(binding,proof)
        return proof

    def verify(self,binding,proof):
        saved=self.receipts.get(binding.case.task.task_id)
        if not saved or proof is not saved[0] or saved[1]!=canonical_hash(dict(b0=proof['b0'],
                evidence=hashlib.sha256(proof['evidence'].proof).hexdigest())):
            raise LiveAdmissionDenied('D9_preflight_receipt_unsealed')
        epoch=proof['epoch'];now=datetime.now(timezone.utc)
        validate_pair(epoch.preparation,proof['verifier']._payload['refresh'],binding=epoch.binding,root=self.root,now=now)
        if (_date(proof['evidence'].expires_at)-now).total_seconds()<3000:
            raise LiveAdmissionDenied('D9_identity_validity_cannot_cover_CP')
        b0=proof['b0']
        for key,value in dict(worker_id='worker-0',batch_digest=self.batch.digest,git_commit=self.batch.commit,
                cohort_manifest_sha256=binding.cohort_manifest_sha256,models_get_count=1,model_generations=0,
                http_status=200,TLS_verified=True,client_closed=True).items():
            if b0.get(key)!=value:raise LiveAdmissionDenied('D9_B0_binding_failed:'+key)
        tls,_=tls_metadata(self.settings)
        verify_server_identity(proof['evidence'],proof['verifier'],configuration_identity(self.settings,'worker-0'),tls['ca_sha256'],now)


def metadata_program():
    """Bounded metadata reads only; do not import a fresh vLLM as running proof."""
    return r'''
import pathlib,json,os,hashlib,socket,signal,subprocess
signal.signal(signal.SIGALRM,lambda *a:(_ for _ in ()).throw(TimeoutError('metadata_deadline')))
signal.alarm(17)
if socket.gethostname()!='36f825bcc5da' or os.getuid()!=0:raise RuntimeError('identity_mismatch')
state=json.loads(pathlib.Path('/mnt/risk-aware-smolagents/logs/vllm/qwen_gpu0_gpu2_20261202_371c187e/worker-0.json').read_text())
p=pathlib.Path('/proc')/str(state['pid']);ticks=p.joinpath('stat').read_text().split(') ',1)[1].split()[19]
if ticks!=state['proc_start_ticks']:raise RuntimeError('process_start_mismatch')
args=p.joinpath('cmdline').read_bytes().decode().strip('\0').split('\0')
if any(a=='--api-key' or a.startswith('--api-key=') for a in args):raise RuntimeError('credential_in_argv_refuse_capture')
executable=str(p.joinpath('exe').resolve());env=pathlib.Path(args[0]).parent.parent
records=[]
for f in sorted(env.glob('lib/python*/site-packages/vllm-*.dist-info/METADATA')):
 s=f.stat();fields={k:v for line in f.read_text().splitlines() if ': ' in line for k,v in [line.split(': ',1)] if k in ('Name','Version')}
 records.append(dict(path=str(f),**fields,sha256=hashlib.sha256(f.read_bytes()).hexdigest(),mtime=s.st_mtime,ctime=s.st_ctime))
maps=[x for x in p.joinpath('maps').read_text().splitlines() if 'vllm' in x.lower() or 'libcuda' in x.lower() or 'libcudart' in x.lower()]
model=pathlib.Path(state['model_path']);small={}
for name in ('config.json','tokenizer_config.json','generation_config.json'):
 f=model/name
 if f.exists():
  d=f.read_bytes()
  if len(d)>2000000:raise RuntimeError('metadata_size_limit')
  small[name]=dict(sha256=hashlib.sha256(d).hexdigest(),size_bytes=len(d))
gpu=subprocess.run(['nvidia-smi','--id='+str(state['physical_gpu_id']),'--query-gpu=driver_version','--format=csv,noheader'],capture_output=True,text=True,timeout=3,check=True).stdout.strip()
if p.joinpath('stat').read_text().split(') ',1)[1].split()[19]!=ticks:raise RuntimeError('process_changed')
print(json.dumps(dict(worker_id='worker-0',hostname=socket.gethostname(),pid=state['pid'],start_ticks=ticks,
 executable=executable,launch_argv=args,metadata_candidates=records,loaded_library_maps=maps,
 python_import_path='UNKNOWN_NOT_PROVEN_BY_NEW_INTERPRETER',runtime_vllm_version='UNKNOWN',
 driver_version=gpu,cuda_version='UNKNOWN_ONLY_LIBRARY_MAPS_RECORDED',model_tokenizer_metadata=small,
 weight_bytes_read=0,research_dataset_eligible=False),sort_keys=True))
'''.encode()


def collect_software_metadata(batch,output):
    if type(batch) is not D9Batch or batch.offline:
        raise LiveAdmissionDenied('D9_real_metadata_requires_live_parent')
    batch.check();output.mkdir(parents=True,exist_ok=False,mode=0o700)
    batch.preflight_quota.reserve('software_metadata_probe',dict(ssh=1,get=0,weight_bytes=0))
    command=list(json.loads((batch.root/SSH_SOURCE).read_text())['ssh_argv'])
    command[command.index('-E')+1]=str(output/'ssh_client.log');command[-1]='python3 -u -'
    if (command[-2]!='risk-agent-remote' or any(x in command for x in ('-L','-R','-D','-N'))
            or not all(x in command for x in ('BatchMode=yes','StrictHostKeyChecking=yes','ClearAllForwardings=yes',
                'ConnectionAttempts=1','PasswordAuthentication=no','IdentitiesOnly=yes'))):
        raise LiveAdmissionDenied('D9_metadata_strict_SSH_required')
    started=time.monotonic();process=None;stdout=stderr=b'';timed_out=False
    try:
        process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
        try:stdout,stderr=process.communicate(metadata_program(),timeout=20)
        except subprocess.TimeoutExpired:
            timed_out=True;os.killpg(process.pid,signal.SIGTERM)
            try:stdout,stderr=process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid,signal.SIGKILL);stdout,stderr=process.communicate(timeout=5)
    finally:
        if process is not None and process.poll() is None:
            os.killpg(process.pid,signal.SIGKILL);stdout,stderr=process.communicate(timeout=5)
        release=StandingPreflight._release_proxy(stderr)
        (output/'stdout.raw').write_bytes(stdout);(output/'stderr.raw').write_bytes(stderr)
        log=(output/'ssh_client.log').read_text() if (output/'ssh_client.log').exists() else ''
        audit=dict(ssh_attempts=1,timeout_seconds=20,local_timeout=timed_out,ssh_exit_code=process.returncode if process else None,
            publickey_authenticated='using "publickey"' in log,remote_exit_status_zero='Exit status 0' in log,
            elapsed_seconds=time.monotonic()-started,release=release,weight_reads=0,
            stdout_sha256=hashlib.sha256(stdout).hexdigest(),research_dataset_eligible=False)
        write_json(output/'audit.json',audit);publish_manifest(output)
    if (timed_out or audit['ssh_exit_code']!=0 or not audit['publickey_authenticated'] or
            not audit['remote_exit_status_zero'] or release.get('released') is not True):
        raise LiveAdmissionDenied('D9_metadata_SSH_or_release_failed')
    return json.loads(stdout)


def execute_live(*,root,output,run_id,approved_commit,approved_manifest):
    """All real network work follows exact admission and persistent batch claim."""
    batch=open_batch(root=root,output=output/'authorization',run_id=run_id,ledger=_open_local_ledger(),
        approved_commit=approved_commit,approved_manifest=approved_manifest)
    runner=D9Runner(batch=batch,directory=output/'collection')
    status='BLOCKED';failure=None
    try:
        write_json(output/'authorization_record.json',dict(reference=batch.reference,run_id=run_id,commit=batch.commit,
            manifest_sha256=approved_manifest,digest=batch.digest,worker_id='worker-0',research_dataset_eligible=False))
        connection=check_existing_connection(root);write_json(output/'existing_connection.json',connection)
        collect_software_metadata(batch,output/'software_metadata')
        preflight=D9Preflight(batch,output/'preflight')
        for binding in batch.bindings:
            allowed,reason=batch.can_start_next()
            if not allowed:
                batch.stop_reason=reason;batch.close(allow_partial=True);break
            batch.prepare_task(binding)
            proof=preflight(binding)
            try:runner.run_task(binding,proof)
            except TransientServiceFailure:
                batch.censor_task()  # next task gets its own scheduled identity/GET; no resend
                for row in runner.sources:
                    directory=Path(row['directory'])
                    if not (directory/'artifact_manifest.json').exists():publish_manifest(directory)
                for row in runner.results:
                    directory=Path(row['directory'])
                    if not (directory/'d9_result.json').exists():write_json(directory/'d9_result.json',row)
                    if not (directory/'d9_artifact_manifest.json').exists():
                        from risk_agent.collection.day5_gate import checkpoint_inventory
                        write_json(directory/'d9_artifact_manifest.json',checkpoint_inventory(directory))
            if batch.index%12==0:
                write_json(output/f'batch_{batch.index//12:02}_audit.json',audit_completed(batch,runner))
        if not batch.closed:batch.close()
        status='CONDITIONAL PASS'  # runtime code identity is still not proven
    except BaseException as exc:
        failure=exception_chain(exc);batch.abort()
    finally:
        from .d9_results import summarize
        results=summarize(batch,runner,status=status,failure=failure)
        write_json(output/'results.json',results);publish_manifest(output)
    print(json.dumps(dict(status=status,source_attempts=len(runner.sources),branches=len(runner.results),run_id=run_id)))
    return results


def audit_completed(batch,runner) -> dict:
    """Read-only checks at registered batch boundaries; no model/restore calls."""
    from risk_agent.collection.day5_gate import checkpoint_inventory
    def manifest_ok(directory,name):
        path=directory/name
        expected=json.loads(path.read_text());actual=checkpoint_inventory(directory)
        return all(actual.get(k)==v for k,v in expected.items())
    sources=runner.sources
    for source in sources:
        if not manifest_ok(Path(source['directory']),'artifact_manifest.json'):
            raise LiveAdmissionDenied('D9_source_artifact_changed_at_batch_boundary')
    for branch in runner.results:
        if branch['status']=='INFRASTRUCTURE_CENSORING':continue
        if (not branch['source_unchanged'] or not branch['six_hashes_match'] or not branch['client_closed']
                or not manifest_ok(Path(branch['directory']),'d9_artifact_manifest.json')):
            raise LiveAdmissionDenied('D9_branch_hash_or_release_failed_at_batch_boundary')
    receipt=batch.quota.receipt()
    charged={k:sum(c.get('actual',c['reserved'])[k] for c in receipt['claims'].values()) for k in receipt['limits']}
    if any(charged[k]>receipt['limits'][k] for k in charged):raise LiveAdmissionDenied('D9_batch_quota_integrity')
    return dict(completed_task_sessions=batch.index,source_attempts=sum(s.get('source_attempted',False) for s in sources),
        CP=sum(bool(s.get('checkpoint_id')) for s in sources),branches_checked=len(runner.results),
        artifact_hashes_match=True,charged=charged,quota_within_limits=True,research_dataset_eligible=False)
