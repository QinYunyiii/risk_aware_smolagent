"""Synthetic RPC transports and local CPU protocol fixtures; never real SSH or Qwen."""
from __future__ import annotations
import ast
import copy
from datetime import datetime,timedelta,timezone
import hashlib
import io
import json
import os
from pathlib import Path
import queue
import shlex
import socket
import subprocess
import sys
import threading
import time
import uuid

import certifi
import httpx2
import pytest
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import NonceLedger,LiveAdmissionDenied
from risk_agent.intervention.live_preflight import git_head
from risk_agent_epr.live.contracts import C6_REMOTE,ROLE,bindings
from risk_agent_epr.live.admission import _open
from risk_agent_epr.live.c6_remote_protocol import (PROTOCOL,RENDERER_VERSION,digest,wire_hash,encode_frame,decode_frame,
    validate_measurement,identity_projection)
from risk_agent_epr.live.c6_remote_meter import RemoteMeterLease,RemoteFixture,RemoteMeterFailure,RemoteContextMeter,program_source
from risk_agent_epr.live.c6_remote_spec import remote_spec,calibration_jobs
from risk_agent_epr.live.c6_remote_proposal import manifest_remote,verify_c6_history
from risk_agent_epr.integration.context_budget import fixture_meter,ContextBlocked,render_hash
from test_p2_d10c4_admission import SDKFixture
from test_p2_d10c6 import context_document
from test_p2_d93_production import FakeIdentity
import test_p2_d93_production as identity_fixture

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.timeout(240)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*a,**k):raise AssertionError('R1_OFFLINE_NO_REAL_SSH_HTTP_QWEN')
    monkeypatch.setattr(socket.socket,'connect',deny);monkeypatch.setattr(socket.socket,'connect_ex',deny)
    monkeypatch.setattr(socket,'getaddrinfo',deny)
    monkeypatch.setenv('RISK_AGENT_API_KEY','remote-r1-synthetic-not-a-key')
    monkeypatch.setenv('RISK_AGENT_CA_BUNDLE',certifi.where())


@pytest.fixture(scope='module')
def spec():return remote_spec(ROOT)


@pytest.fixture(scope='module')
def jobs():return calibration_jobs(ROOT)


class QueueOutput:
    def __init__(self):self.queue = queue.Queue();self.closed = False
    def put(self,raw):self.queue.put(raw)
    def readline(self,limit):
        raw = self.queue.get()
        return raw if len(raw) <= limit else raw[:limit]
    def close(self):
        self.closed = True;self.put(b'')


class FakeCPU:
    def __init__(self,jobs,*,mutate=None,count=None,close_bad=False):
        self.jobs = jobs;self.mutate = mutate;self.count = count or fixture_meter().count
        self.lookup = {j['wire_hash']:j['expected'] for j in jobs if j['expected'] is not None}
        self.processes = [];self.requests = [];self.close_bad = close_bad

    def fixture(self):return RemoteFixture(self.popen,lambda raw:dict(released=True,synthetic_fixture=True))

    def popen(self,argv,**kwargs):
        source = shlex.split(argv[-1])[-1];settings = ast.literal_eval(ast.parse(source).body[-1].value.args[0])
        backend = self
        class Process:
            def __init__(this):
                this.stdout = QueueOutput();this.returncode = None;this.pid = 987654321
                this.settings = settings;this.sequence = 0
                spec = settings['spec'];session = settings['session_id']
                this.identity = dict(tokenizer_identity_hash=digest(identity_projection(spec)),
                    worker_process_identity_sha256=settings.get('worker_expected_sha') or 'f'*64,
                    chat_template_sha256=spec['chat_template_sha256'],content_format='string',context_window=8192,
                    versions=spec['versions'],python_version=spec['python_version'],renderer_version=RENDERER_VERSION,
                    renderer_program_sha256=settings['program_sha256'],meter_process_identity_sha256=digest({'fixture':session}))
                hello = dict(protocol=PROTOCOL,type='hello',session_id=session,identity=this.identity,
                    loaded=dict(files=spec['files'],tokenizer_class='Qwen2Tokenizer',CUDA_initialized=False,
                        model_calls=0,http_requests=0,model_weights_read=0),meter_pid=this.pid,meter_start_ticks='1',
                    supervisor_pid=this.pid-1,mode=settings['mode'],spec_sha256=digest(spec),independent_server_attestation=False)
                this.stdout.put(encode_frame(hello))
                class Input:
                    closed = False
                    def write(stream,raw):
                        request = decode_frame(raw,2*1024*1024);backend.requests.append(request)
                        if request['type'] == 'close':
                            response = dict(protocol=PROTOCOL,type='closed',session_id=session,measurements=this.sequence,
                                child_reaped=True,temporary_directory_removed=True,clean=not backend.close_bad,
                                primary_exception=None,secondary_errors=[])
                            this.stdout.put(encode_frame(response));this.returncode = 0;this.stdout.put(b'');return len(raw)
                        this.sequence += 1
                        n = backend.lookup.get(request['wire_hash'],backend.count(request['wire']))
                        response = dict(protocol=PROTOCOL,type='measurement',session_id=session,
                            sequence=request['sequence'],request_id=request['request_id'],wire_hash=request['wire_hash'],
                            measurement_status='PASS',prompt_tokens=n,cpu_ns=10,token_ids_sha256='a'*64,
                            rendered_utf8_sha256='b'*64,**this.identity)
                        if backend.mutate and request['purpose'] == 'live':
                            altered = backend.mutate(copy.deepcopy(response))
                            if altered is None:return len(raw)
                            if isinstance(altered,bytes):this.stdout.put(altered);return len(raw)
                            response = altered
                        this.stdout.put(encode_frame(response));return len(raw)
                    def flush(stream):pass
                    def close(stream):
                        stream.closed = True;this.stdout.put(b'')
                this.stdin = Input()
            def poll(this):return this.returncode
            def wait(this,timeout=None):
                if this.returncode is None:raise subprocess.TimeoutExpired('synthetic',timeout)
                return this.returncode
            def terminate(this):this.returncode = -15;this.stdout.put(b'')
            def kill(this):this.returncode = -9;this.stdout.put(b'')
        process = Process();self.processes.append(process);return process


def ready_meter(tmp_path,spec,jobs,**kwargs):
    backend = FakeCPU(jobs,**kwargs)
    aborted = []
    lease = RemoteMeterLease(root=ROOT,directory=tmp_path/'channel',spec=spec,mode='GATE',
        worker_expected_sha='f'*64,fixture=backend.fixture(),abort=lambda:aborted.append(True))
    lease.start().calibrate(jobs)
    return lease,backend,aborted


def cleanup_failure(lease):
    from risk_agent_epr.integration.recorder import CandidateAuditFailure
    with pytest.raises(CandidateAuditFailure):lease.close()
    assert all(p.poll() is not None for p in [lease.process])


def test_history_preserved_and_server_interpreter_is_real_historical_version(spec):
    assert verify_c6_history(ROOT)['c5']['protected_files'] == 16
    assert spec['python_version'] == '3.12.16' and spec['versions']['transformers'] == '5.22.2'
    assert spec['tokenizer_class'] == 'Qwen2Tokenizer' and len(spec['files']) == 4


def test_seventeen_jobs_are_frozen_full_wires(jobs):
    assert len(jobs) == 17 and len({j['name'] for j in jobs}) == 17
    assert all(wire_hash(j['wire']) == render_hash(j['wire']) == j['wire_hash'] for j in jobs)
    assert jobs[-2]['expected'] == 6656 and jobs[-1]['expected'] == 6657
    assert jobs[12]['wire_hash'] not in {j['wire_hash'] for j in jobs[:12]}
    assert jobs[13]['wire_hash'] != jobs[12]['wire_hash'] != jobs[14]['wire_hash']


def test_persistent_channel_calibrates_then_reuses_once_and_cleans(tmp_path,spec,jobs):
    lease,backend,aborted = ready_meter(tmp_path,spec,jobs)
    meter = RemoteContextMeter(lease)
    wire = copy.deepcopy(jobs[12]['wire']);wire['messages'].append({'role':'user','content':'new unseen wire'})
    receipt = meter.inspect(wire)
    assert receipt['wire_hash'] == wire_hash(wire) and receipt['prompt_tokens'] == backend.count(wire)
    assert len(backend.processes) == 1 and lease.sequence == 18 and not aborted
    lease.close();lease.close()
    assert lease.receipt()['closed'] and lease.receipt()['cleanup_errors'] == []
    assert lease.calibration_count == 17 and lease.live_count == 1


@pytest.mark.parametrize('field',['request_id','sequence','session_id','wire_hash','tokenizer_identity_hash',
    'worker_process_identity_sha256','chat_template_sha256','content_format','context_window','versions',
    'python_version','renderer_version','renderer_program_sha256','meter_process_identity_sha256','measurement_status'])
def test_rpc_identity_or_correlation_mismatch_aborts_parent(tmp_path,spec,jobs,field):
    def mutate(row):row[field] = 'MISMATCH';return row
    lease,backend,aborted = ready_meter(tmp_path,spec,jobs,mutate=mutate)
    with pytest.raises(RemoteMeterFailure):RemoteContextMeter(lease).inspect(jobs[12]['wire'])
    assert aborted and len(backend.processes) == 1 and lease.state == 'FAILED'
    cleanup_failure(lease)


@pytest.mark.parametrize('count',[True,-1,None,1.5,'12'])
def test_illegal_token_count_is_infrastructure_not_context_abstention(tmp_path,spec,jobs,count):
    def mutate(row):row['prompt_tokens'] = count;return row
    lease,_,aborted = ready_meter(tmp_path,spec,jobs,mutate=mutate)
    with pytest.raises(RemoteMeterFailure):RemoteContextMeter(lease).inspect(jobs[12]['wire'])
    assert aborted;cleanup_failure(lease)


@pytest.mark.parametrize('raw',[b'broken\n',b'{}',b'[]\n',b'{"x":1,"x":2}\n',b'{"x":NaN}\n',b'x'*65537+b'\n'])
def test_corrupt_JSONL_fails_closed_without_reconnect(tmp_path,spec,jobs,raw):
    lease,backend,aborted = ready_meter(tmp_path,spec,jobs,mutate=lambda row:raw)
    with pytest.raises(RemoteMeterFailure):lease.measure(jobs[12]['wire'])
    assert aborted and len(backend.processes) == 1;cleanup_failure(lease)


@pytest.mark.parametrize('kind',['disconnect','exit','missing_response','duplicate','unexpected_hello'])
def test_channel_faults_preserve_consumed_request_and_never_reconnect(tmp_path,spec,jobs,kind,monkeypatch):
    lease,backend,aborted = ready_meter(tmp_path,spec,jobs)
    if kind in ('disconnect','exit'):
        backend.processes[0].terminate()
    elif kind == 'missing_response':
        backend.mutate = lambda row:None
        monkeypatch.setattr('risk_agent_epr.live.c6_remote_meter.RPC_SECONDS',.05)
    elif kind == 'unexpected_hello':
        backend.processes[0].stdout.put(encode_frame(lease.hello))
    else:
        def duplicate(row):
            backend.processes[0].stdout.put(encode_frame(row));return row
        backend.mutate = duplicate
    with pytest.raises(RemoteMeterFailure):
        lease.measure(jobs[12]['wire'])
        time.sleep(.02);lease.check()
    assert aborted and len(backend.processes) == 1
    cleanup_failure(lease)


@pytest.mark.parametrize('tokens',[6656,6657])
def test_remote_valid_count_uses_existing_window_boundary(tmp_path,spec,jobs,tokens):
    lease,_,aborted = ready_meter(tmp_path,spec,jobs,count=lambda wire:tokens)
    wire = copy.deepcopy(jobs[12]['wire']);wire['messages'].append({'role':'user','content':'boundary live'})
    meter = RemoteContextMeter(lease)
    if tokens == 6656:assert meter.inspect(wire)['prompt_tokens'] == tokens
    else:
        with pytest.raises(ContextBlocked) as caught:meter.inspect(wire)
        assert caught.value.receipt['prompt_tokens'] == 6657 and lease.state == 'READY'
    assert not aborted;lease.close()


def test_two_parallel_callers_are_serialized_with_distinct_response_ids(tmp_path,spec,jobs):
    lease,_,aborted = ready_meter(tmp_path,spec,jobs)
    results = [];errors = []
    def run(index):
        try:
            wire = copy.deepcopy(jobs[12]['wire']);wire['messages'].append({'role':'user','content':'parallel '+str(index)})
            results.append((wire_hash(wire),lease.measure(wire)))
        except BaseException as exc:errors.append(exc)
    threads = [threading.Thread(target=run,args=(i,)) for i in range(2)]
    for t in threads:t.start()
    for t in threads:t.join()
    assert not errors and not aborted and len({r['request_id'] for _,r in results}) == 2
    assert all(h == r['wire_hash'] for h,r in results);lease.close()


def test_live_RPC_quota_is_independent_of_model_quota(tmp_path,spec,jobs):
    lease,backend,aborted = ready_meter(tmp_path,spec,jobs)
    for _ in range(21):lease.measure(jobs[12]['wire'])
    assert lease.sequence == 38 and len(backend.processes) == 1
    with pytest.raises(RemoteMeterFailure):lease.measure(jobs[12]['wire'])
    assert aborted and lease.sequence == 38;cleanup_failure(lease)


def test_cleanup_failure_cannot_publish_closed_receipt(tmp_path,spec,jobs):
    lease,_,aborted = ready_meter(tmp_path,spec,jobs,close_bad=True)
    cleanup_failure(lease)
    assert not lease.receipt()['closed'] and aborted


@pytest.mark.parametrize('reserve',[0,512,2048])
def test_wrong_output_reserve_blocks_before_RPC_without_parent_abort(tmp_path,spec,jobs,reserve):
    lease,_,aborted = ready_meter(tmp_path,spec,jobs)
    wire = copy.deepcopy(jobs[12]['wire']);wire['max_tokens'] = reserve
    with pytest.raises(ContextBlocked):RemoteContextMeter(lease).inspect(wire)
    assert lease.sequence == 17 and not aborted;lease.close()


@pytest.mark.parametrize('field',['messages','tools','tool_choice','chat_template_kwargs'])
def test_complete_wire_mutations_change_hash_and_preserve_tool_key_order(jobs,field):
    original = jobs[12]['wire'];changed = copy.deepcopy(original)
    if field == 'messages':changed[field][0]['content'] = 'different system'
    elif field == 'tools':changed[field][0]['function']['description'] += ' different'
    elif field == 'tool_choice':changed[field] = 'none'
    else:changed[field]['enable_thinking'] = True
    assert wire_hash(original) != wire_hash(changed)
    transported = decode_frame(encode_frame({'wire':original}),2*1024*1024)['wire']
    assert wire_hash(transported) == wire_hash(original)


def native_parent(tmp_path,monkeypatch,jobs,*,protocol=C6_REMOTE):
    manifest = manifest_remote(ROOT,code_freeze_commit='f'*40,protocol=protocol,
        run_id='p2_'+protocol.namespace+'_20261212T000000Z_'+uuid.uuid4().hex[:8])
    raw = json.dumps(manifest).encode();now = datetime.now(timezone.utc)
    grant = dict(bindings(manifest,hashlib.sha256(raw).hexdigest(),git_head(ROOT),
        RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml'),protocol=protocol),
        reference='fixture:'+uuid.uuid4().hex,nonce='fixture:'+uuid.uuid4().hex,
        # Model an already active fixture under local UTC steps. Keep its 14,402 s lifetime.
        issued_at=(now-timedelta(seconds=8)).isoformat(),
        expires_at=(now+timedelta(hours=4, seconds=-6)).isoformat(),evidence_role=ROLE)
    parent = _open(root=ROOT,directory=tmp_path/'parent',manifest=manifest,raw_manifest=raw,grant=grant,
        witness=None,offline=True,ledger=NonceLedger(tmp_path/'fixture_remote.sqlite3'),protocol=protocol)
    original = identity_fixture.packet
    def packet(*args,**kwargs):
        value = original(*args,**kwargs);doc = value['document']
        doc['context_identity'] = context_document(doc,parent.manifest['identity_requirements']['context_profile'])
        return value
    monkeypatch.setattr(identity_fixture,'packet',packet)
    from risk_agent_epr.live.preflight import SinglePreflight
    identity = FakeIdentity(parent);cpu = FakeCPU(jobs)
    preflight = SinglePreflight(parent,tmp_path/'preflight',fixture=identity.fixture(),renderer_fixture=cpu.fixture())
    proof = preflight(parent.binding);parent.accept_preflight(preflight,proof)
    return parent,identity,cpu


class NativeSDK(SDKFixture):
    def __init__(self,parent,cpu,**kwargs):super().__init__(parent,**kwargs);self.cpu = cpu
    def __call__(self,phase):
        old = super().__call__(phase)
        def response(request):
            wire = json.loads(request.content);original = old.handle_request(request);data = original.json();original.close()
            n = self.cpu.lookup.get(wire_hash(wire),self.cpu.count(wire))
            data['usage'] = dict(prompt_tokens=n,completion_tokens=12,total_tokens=n+12)
            return httpx2.Response(200,json=data)
        return httpx2.MockTransport(response)


def test_full_native_R1_pipeline_three_SSH_and_original_nine_checks(tmp_path,monkeypatch,jobs):
    from risk_agent_epr.live.runner import SingleTaskRunner
    from risk_agent_epr.live.c6_audit import accounting_receipt,audit_run
    from risk_agent.intervention.model_backed_runner import write_json,publish_manifest
    parent,identity,cpu = native_parent(tmp_path,monkeypatch,jobs)
    sdk = NativeSDK(parent,cpu);runner = SingleTaskRunner(parent,fixture_provider=sdk)
    result = runner.run();parent.renderer_lease.close()
    assert parent.closed and not parent.failed and len(identity.ssh) == 2 and len(cpu.processes) == 1 and len(identity.gets) == 1
    assert [r['action'] for r in result['branches']] == ['CONTINUE','EPR','REPLAN'] and all(r['y'] == 1 for r in result['branches'])
    epr = result['branches'][1]
    assert epr['status'] == 'VERIFIED' and len(epr['verifier']['checks']) == 9 and all(epr['verifier']['checks'].values())
    assert parent.renderer_lease.live_count == len(sdk.calls)+2
    assert parent.session.model_requests == len(sdk.calls) and parent.renderer_quota.receipt()['claims']['persistent_cpu']['reserved'] == {'ssh':1}
    accounting = accounting_receipt(parent,runner)
    assert accounting['valid'] and accounting['cleanup_valid'] and accounting['remote_renderer']['valid']
    write_json(parent.output/'final_result.json',result);write_json(parent.output/'accounting.json',accounting)
    write_json(parent.output/'renderer_release.json',parent.renderer_lease.receipt());publish_manifest(parent.output)
    audited = audit_run(parent.output)
    assert audited['verdict']['status'] == 'PASS' and audited['real_gate_pass'] is False


def test_R1_meter_failure_before_Source_never_sends_model_or_starts_branch(tmp_path,monkeypatch,jobs):
    from risk_agent_epr.live.runner import SingleTaskRunner
    parent,_,cpu = native_parent(tmp_path,monkeypatch,jobs)
    cpu.mutate = lambda row:{**row,'worker_process_identity_sha256':'WRONG'}
    sdk = NativeSDK(parent,cpu);runner = SingleTaskRunner(parent,fixture_provider=sdk)
    with pytest.raises(BaseException):runner.run()
    assert parent.failed and not sdk.calls and not runner.results and parent.session.model_requests == 0
    cleanup_failure(parent.renderer_lease)


@pytest.mark.parametrize('field',['connection_limits','renderer_limits','renderer_program_sha256','renderer_spec_sha256','renderer_audit_hash'])
def test_R1_grant_cannot_expand_renderer_or_SSH_scope(tmp_path,field):
    from risk_agent_epr.live.contracts import validate_grant
    manifest = manifest_remote(ROOT,code_freeze_commit='f'*40,run_id='p2_d10c6_remote_r1_20261212T000000Z_abcdef12')
    settings = RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')
    expected = bindings(manifest,'a'*64,git_head(ROOT),settings,protocol=C6_REMOTE);now = datetime.now(timezone.utc)
    grant = dict(expected,reference='fixture:remote',nonce='fixture:'+'x'*32,evidence_role=ROLE,
        issued_at=now.isoformat(),expires_at=(now+timedelta(hours=1)).isoformat());grant[field] = 'expanded'
    with pytest.raises(LiveAdmissionDenied):validate_grant(grant,expected,now=now,fixture=True,protocol=C6_REMOTE)


def test_R1_JSON_and_negative_event_never_issue_positive_witness():
    from risk_agent.intervention.user_confirmed_admission import witness_c6_user_message
    now = datetime.now(timezone.utc)
    with pytest.raises(LiveAdmissionDenied):witness_c6_user_message(user_message='{"approved":true}',user_event_id='user:tty:negative',
        final_head='f'*40,manifest_sha256='a'*64,approval_reference=C6_REMOTE.approval_prefix+'negative',scope_hash='b'*64,
        issued_at=now.isoformat(),expires_at=(now+timedelta(hours=1)).isoformat(),protocol=C6_REMOTE)


def test_R1_default_plan_has_no_nonce_no_remote_and_no_local_renderer_requirement(tmp_path):
    from risk_agent_epr.live.c6_remote_host import plan
    row = plan(tmp_path)
    assert row['formal_gate_SSH_max'] == 3 and row['GET_max'] == 1 and row['production_nonce_claims'] == row['model_calls'] == 0


def test_remote_program_has_CPU_only_guards_no_wire_lookup_and_a_supervised_child():
    source = program_source();ast.parse(source)
    assert "'remote_CPU_weight_read_forbidden'" in source and "'remote_CPU_network_forbidden'" in source
    assert "CUDA_VISIBLE_DEVICES=''" in source and 'local_files_only=True' in source and 'trust_remote_code=False' in source
    assert 'tokenizer.apply_chat_template' in source and "get_context('fork')" in source and 'child.kill()' in source
    assert 'cache[key]' not in source and 'AutoModel' not in source and 'OpenAI(' not in source


def test_R1_schema_validates_actual_manifest_offline():
    manifest = manifest_remote(ROOT,code_freeze_commit='f'*40,run_id='p2_d10c6_remote_r1_20261212T000000Z_abcdef12')
    schema = json.loads((ROOT/'schemas/p2_d10c6_remote_r1.schema.json').read_bytes())
    result = subprocess.run(['/usr/bin/python3',str(ROOT/'scripts/validate_p2_d10b_json.py')],
        input=json.dumps(dict(schema=schema,documents=[manifest])),text=True,capture_output=True,check=True)
    assert json.loads(result.stdout)['external_requests'] == 0


@pytest.mark.parametrize('failure',[None,'worker_exit','asset_change','network','weights','outside_write'])
def test_real_local_supervisor_protocol_and_cleanup_with_explicit_fake_tokenizer(tmp_path,failure):
    # Execute the actual CPU program against an owned dummy worker and fake
    # tokenizer. This is an OS/pipe/cleanup test, never Qwen calibration evidence.
    bundle = tmp_path/'bundle';bundle.mkdir()
    for name in ('tokenizer.json','tokenizer_config.json','merges.txt','vocab.json'):
        (bundle/name).write_text(json.dumps({'chat_template':'fixture','tokenizer_class':'Qwen2Tokenizer'})
                                 if name == 'tokenizer_config.json' else '{}')
    executable = str(Path(sys.executable).absolute())
    worker = subprocess.Popen([executable,'-B','-c','import time;time.sleep(120)',str(bundle),
        '--served-model-name','Qwen/Qwen3-8B','--max-model-len','8192'],
        env={**os.environ,'CUDA_VISIBLE_DEVICES':'0','RISK_AGENT_DEPLOYMENT_ID':'fixture-local-owned'})
    lease = None
    try:
        ticks = Path('/proc',str(worker.pid),'stat').read_text().split(') ',1)[1].split()[19]
        owner = tmp_path/'worker-0.json'
        owner.write_text(json.dumps(dict(worker_id='worker-0',pid=worker.pid,proc_start_ticks=ticks,
            model_path=str(bundle),physical_gpu_id=0,deployment_id='fixture-local-owned')))
        owner.with_suffix('.log').write_text("(APIServer pid="+str(worker.pid)+") content format to be 'string'\n")
        versions = dict(transformers='5.22.2',tokenizers='0.23.3',jinja2='3.1.6',vllm='0.34.0')
        spec = dict(worker_id='worker-0',model_id='Qwen/Qwen3-8B',files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in bundle.iterdir()},
            versions=versions,python_version=sys.version.split()[0],python=executable,hostname=socket.gethostname(),uid=os.getuid(),
            model_directory=str(bundle),ownership_file=str(owner),package_files={},tokenizer_class='Qwen2Tokenizer',
            chat_template_source='tokenizer_config.json#chat_template',chat_template_sha256=hashlib.sha256(b'fixture').hexdigest(),
            content_format='string',context_window=8192)
        def popen(argv,**kwargs):
            original = shlex.split(argv[-1])[-1]
            settings = ast.literal_eval(ast.parse(original).body[-1].value.args[0])
            prelude = '''
import types,importlib.metadata
_versions=SET_VERSIONS
importlib.metadata.version=lambda name:_versions[name]
class Qwen2Tokenizer:
 def apply_chat_template(self,messages,tokenize=True,**kwargs):
  if any(m.get('content')=='forbidden_network' for m in messages):
   import socket;socket.getaddrinfo('must-not-resolve.invalid',443)
  if any(m.get('content')=='forbidden_weights' for m in messages):open(WEIGHT_PATH,'rb')
  if any(m.get('content')=='forbidden_write' for m in messages):open(OUTSIDE_PATH,'w').write('forbidden')
  text=json.dumps([messages,kwargs['tools']],ensure_ascii=False,separators=(',',':'))
  return list(text.encode()) if tokenize else text
 def encode(self,text,add_special_tokens=False):return list(text.encode())
class AutoTokenizer:
 @staticmethod
 def from_pretrained(path,**kwargs):
  assert kwargs == {'local_files_only':True,'trust_remote_code':False}
  return Qwen2Tokenizer()
import sys
sys.modules['transformers']=types.SimpleNamespace(AutoTokenizer=AutoTokenizer)
'''.replace('SET_VERSIONS',repr(versions)).replace('WEIGHT_PATH',repr(str(bundle/'dummy.safetensors'))).replace('OUTSIDE_PATH',repr(str(tmp_path/'outside-write')))
            code = program_source()+'\n'+prelude+'\nremote_main('+repr(settings)+')'
            return subprocess.Popen([executable,'-B','-u','-c',code],**kwargs)
        fixture = RemoteFixture(popen,lambda raw:dict(released=True,synthetic_fixture=True))
        lease = RemoteMeterLease(root=ROOT,directory=tmp_path/'native-channel',spec=spec,mode='AUDIT',fixture=fixture)
        wire = dict(model='Qwen/Qwen3-8B',max_tokens=1024,chat_template_kwargs={'enable_thinking':False},
                    messages=[{'role':'user','content':'CPU fixture'}],tools=[],tool_choice='required')
        custom = [dict(name='synthetic/'+str(i),wire=copy.deepcopy(wire),expected=None) for i in range(17)]
        lease.start().calibrate(custom)
        if failure is None:
            response = lease.measure(wire)
            assert response['prompt_tokens'] > 0
            lease.close()
            assert lease.closed_frame['child_reaped'] and lease.closed_frame['temporary_directory_removed']
        else:
            if failure == 'worker_exit':worker.terminate();worker.wait(timeout=5)
            elif failure == 'asset_change':(bundle/'tokenizer.json').write_text('modified owned fixture')
            else:wire['messages'][0]['content'] = 'forbidden_'+{'network':'network','weights':'weights','outside_write':'write'}[failure]
            with pytest.raises(RemoteMeterFailure):
                time.sleep(.25);lease.measure(wire)
            cleanup_failure(lease)
            assert not (tmp_path/'outside-write').exists()
        assert lease.process.poll() is not None
    finally:
        if lease is not None and lease.process is not None and lease.process.poll() is None:
            try:lease.close()
            except BaseException:pass
        if worker.poll() is None:worker.terminate();worker.wait(timeout=5)


@pytest.mark.parametrize('reply,accepted', [
    ('示例回执\n', True),
    ('示例回执改动\n', False),
    ('\x04', False),
])
def test_R1_controlling_terminal_interaction(reply, accepted):
    """Exercise only the text reader with a test phrase, never a grant or host."""
    import select

    child = """
import fcntl, os, sys, termios
sys.path.insert(0, 'src')
from risk_agent_epr.live.c6_host import terminal_confirmation
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
fcntl.ioctl(0, termios.TIOCSCTTY, 0)
try:
    result = terminal_confirmation('离线读写测试', '示例回执')
except LiveAdmissionDenied:
    sys.exit(42)
sys.exit(0 if result == '示例回执' else 1)
"""
    master, slave = os.openpty()
    try:
        with subprocess.Popen([sys.executable, '-B', '-c', child], cwd=ROOT,
                              stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              start_new_session=True) as process:
            try:
                display = bytearray()
                while '请完整输入上面一行确认：'.encode() not in display:
                    assert select.select([master], [], [], 10)[0], 'missing terminal prompt'
                    display.extend(os.read(master, 4096))
                assert '离线读写测试\n示例回执\n' in display.decode().replace('\r\n', '\n')
                os.write(master, reply.encode())
                out, err = process.communicate(timeout=10)
                assert process.returncode == (0 if accepted else 42), err
                assert not out
            finally:
                if process.poll() is None:
                    process.kill()
    finally:
        os.close(slave)
        os.close(master)


@pytest.mark.parametrize('address,state,available', [
    ('0100007F:1F40', '0A', True),
    ('0100007F:1F41', '0A', False),
    ('0100007F:1F40', '01', False),
    ('00000000:1F40', '0A', False),
    (None, None, False),
])
def test_R1_existing_local_worker0_listener_before_nonce(monkeypatch, address, state, available):
    from risk_agent_epr.live.c6_remote_proposal import require_worker_listener

    settings = RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')
    table = 'sl local_address rem_address st\n'
    if address:
        table += f'0: {address} 00000000:0000 {state}\n'
    monkeypatch.setattr(Path, 'read_text', lambda path: table if str(path) == '/proc/net/tcp' else '')
    if available:
        require_worker_listener(settings)
    else:
        with pytest.raises(LiveAdmissionDenied, match='local_forward_missing_before_nonce'):
            require_worker_listener(settings)
