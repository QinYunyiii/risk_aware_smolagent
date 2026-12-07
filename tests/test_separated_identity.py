"""All identities, SSH processes, receipts and Provider responses here are fixtures."""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import socket
from types import SimpleNamespace

import certifi
import httpx2
import pytest

from risk_agent.collection import separated_identity as paired
from risk_agent.collection import separated_identity_remote as remote
from risk_agent.collection import separated_identity_evidence as proofs
from risk_agent.collection.d7_admission import settings_for_gate,PRIMARY,D7Session,_FACTORY
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied,NonceLedger
from risk_agent.intervention.live_preflight import tls_metadata,verify_server_identity,configuration_identity
from test_live_experiment_launch import metadata

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args,**kwargs):raise AssertionError('SEPARATED_OFFLINE_ONLY')
    monkeypatch.setattr(socket.socket,'connect',forbidden)
    monkeypatch.setattr(socket,'getaddrinfo',forbidden)
    monkeypatch.setenv('RISK_AGENT_API_KEY','separated-fixture-only')
    monkeypatch.setenv('RISK_AGENT_CA_BUNDLE',certifi.where())


def packet(binding,phase='prepare',now=None):
    now=now or datetime.now(timezone.utc)
    m=metadata()
    m.update(worker_id='worker-0',port=8000,pid=123,process_start_ticks='456',deployment_id='fixture',
        physical_gpu_id=0,model_path='/fixture/models',model_generation_defaults={'temperature':0},
        vllm_version='UNKNOWN',vllm_version_status='UNKNOWN',engineering_pilot_only=True,
        research_dataset_eligible=False,
        vllm_version_audit=dict(status='UNKNOWN',version='UNKNOWN',reason='METADATA_MATCH_COUNT_NOT_ONE'),
        ca_sha256=tls_metadata(settings_for_gate(ROOT))[0]['ca_sha256'],
        peer_certificate_sha256=hashlib.sha256(b'fixture-peer').hexdigest(),
        observed_at=(now-timedelta(seconds=10 if phase=='prepare' else 1)).isoformat())
    if phase=='refresh':
        m.pop('weights');m.pop('weight_files_predate_process_start')
    d=dict(profile=remote.PROFILE,phase=phase,binding=binding,metadata=m,
        file_snapshot={n:dict(path='/fixture/models/'+n,resolved='/fixture/models/'+n,
            chain=[dict(path='/fixture/models',inode=3)],
            target=dict(size=size,device=1,inode=i,mtime_ns=4,ctime_ns=5,mode=0o100644))
            for i,(n,size) in enumerate(remote.FILE_SIZES.items())},
        weight_bytes_read=remote.WEIGHT_BYTES if phase=='prepare' else 0,
        full_weight_hashes_computed=phase=='prepare')
    p=dict(document=d,raw_stdout_utf8='',ssh_audit=dict(profile=remote.PROFILE,phase=phase,binding=binding,
        ssh_attempts=1,remote_commands=1,ssh_exit_code=0,ssh_process_reaped=True,
        publickey_authenticated=True,remote_exit_status_zero=True,release_confirmed=True,
        automatic_retries=0,tunnels_created=0,batch_mode=True,strict_host_key_checking=True,
        clear_all_forwardings=True,elapsed_seconds=10,collector_sha256=hashlib.sha256((ROOT/'scripts/collect_worker1_identity.py').read_bytes()).hexdigest()))
    reseal(p);return p


def reseal(p):
    p['raw_stdout_utf8']=json.dumps(p['document'],sort_keys=True)
    p['ssh_audit']['stdout_sha256']=hashlib.sha256(p['raw_stdout_utf8'].encode()).hexdigest()
    p['ssh_audit']['program_sha256']=hashlib.sha256(remote.build_remote_program(ROOT,
        phase=p['document']['phase'],binding=p['document']['binding'],
        prepared_snapshot=p['document']['file_snapshot'] if p['document']['phase']=='refresh' else None)).hexdigest()


def offline_run(tmp_path,clock=None):
    return paired.open_offline_run(root=ROOT,output=tmp_path/'paired',run_id='separated_fixture',
        ledger=NonceLedger(tmp_path/'nonces.sqlite3'),**({'clock':clock} if clock else {}))


def prepare_run(r):
    r.reserve('prepare');p=packet(r.binding);r.accept_preparation(p);return p


def test_composite_is_explicit_and_retains_full_scan_time(tmp_path):
    r=offline_run(tmp_path);now=datetime.now(timezone.utc)
    p,q=packet(r.binding,now=now),packet(r.binding,'refresh',now)
    v=proofs.SeparatedIdentityVerifier(root=ROOT,settings=settings_for_gate(ROOT),binding=r.binding,
        preparation=p,refresh=q,now=now)
    assert v.evidence.observed_at==p['document']['metadata']['observed_at']
    assert v.evidence.observed_at!=q['document']['metadata']['observed_at']
    assert 'PRIOR_FULL_HASH' in json.loads(v.evidence.proof)['evidence_role']
    assert 'weights' not in q['document']['metadata'] and q['document']['weight_bytes_read']==0
    assert v.verify(v.evidence)
    tls,_=tls_metadata(settings_for_gate(ROOT))
    verify_server_identity(v.evidence,v,configuration_identity(settings_for_gate(ROOT),'worker-0'),tls['ca_sha256'],now)


@pytest.mark.parametrize('kind',[
    'partial','bad_hash','wrong_size','missing_file','false_full_claim','refresh_claims_hash',
    'file_inode','link','pid','start_ticks','deployment','worker','CA','model','generation',
    'release','timeout','exit','auth','raw_hash','program_hash','elapsed_nan','elapsed_negative','scope_run','scope_commit','scope_task',
    'old_601','expired','future','no_owner',
])
def test_invalid_combinations_fail_closed(tmp_path,kind):
    r=offline_run(tmp_path);now=datetime.now(timezone.utc)
    p,q=packet(r.binding,now=now),packet(r.binding,'refresh',now)
    first=next(iter(remote.FILE_SIZES))
    if kind=='partial':p['document']['weight_bytes_read']-=1
    if kind=='bad_hash':p['document']['metadata']['weights'][first]='0'*64
    if kind=='wrong_size':p['document']['file_snapshot'][first]['target']['size']-=1
    if kind=='missing_file':p['document']['file_snapshot'].pop(first)
    if kind=='false_full_claim':p['document']['full_weight_hashes_computed']=False
    if kind=='refresh_claims_hash':q['document']['metadata']['weights']={}
    if kind=='file_inode':q['document']['file_snapshot'][first]['target']['inode']=99
    if kind=='link':q['document']['file_snapshot'][first]['resolved']='/different/path'
    field={'pid':'pid','start_ticks':'process_start_ticks','deployment':'deployment_id','worker':'worker_id',
           'CA':'ca_sha256','model':'model_id','generation':'model_generation_defaults'}.get(kind)
    if field:q['document']['metadata'][field]='changed'
    if kind=='release':p['ssh_audit']['release_confirmed']=False
    if kind=='timeout':p['ssh_audit']['local_timeout']=True
    if kind=='exit':q['ssh_audit']['ssh_exit_code']=255
    if kind=='auth':q['ssh_audit']['publickey_authenticated']=False
    if kind.startswith('scope_'):
        key={'scope_run':'run_id','scope_commit':'repository_commit','scope_task':'task_id'}[kind]
        q['document']['binding']={**r.binding,key:'different'}
    if kind in ('old_601','expired','future'):
        seconds={'old_601':601,'expired':3601,'future':-1}[kind]
        p['document']['metadata']['observed_at']=(now-timedelta(seconds=seconds)).isoformat()
    if kind=='no_owner':q['document']['metadata']['listener_owned_by_process']=False
    reseal(p);reseal(q)
    if kind=='raw_hash':p['ssh_audit']['stdout_sha256']='0'*64
    if kind=='program_hash':p['ssh_audit']['program_sha256']='0'*64
    if kind=='elapsed_nan':p['ssh_audit']['elapsed_seconds']=float('nan')
    if kind=='elapsed_negative':p['ssh_audit']['elapsed_seconds']=-1
    with pytest.raises((LiveAdmissionDenied,ValueError,KeyError)):
        proofs.validate_pair(p,q,binding=r.binding,root=ROOT,now=now)


def test_composite_proof_mutation_cannot_extend_expiry(tmp_path):
    r=offline_run(tmp_path);now=datetime.now(timezone.utc)
    v=proofs.SeparatedIdentityVerifier(root=ROOT,settings=settings_for_gate(ROOT),binding=r.binding,
        preparation=packet(r.binding,now=now),refresh=packet(r.binding,'refresh',now),now=now)
    with pytest.raises(LiveAdmissionDenied):v.verify(replace(v.evidence,expires_at=(now+timedelta(days=1)).isoformat()))


def test_quota_preparation_consumption_and_nonce_survive_failure(tmp_path):
    r=offline_run(tmp_path);prepare_run(r)
    r.begin_online();r.reserve('online');r.reserve_get()
    with pytest.raises(LiveAdmissionDenied):r.reserve_get()
    with pytest.raises(LiveAdmissionDenied):r.begin_online()
    assert len(r.quota.receipt()['claims'])==3
    r.abort()
    with pytest.raises(LiveAdmissionDenied):r.check()
    with pytest.raises(LiveAdmissionDenied):offline_run(tmp_path)


def test_repeated_preparation_reservation_stops_parent(tmp_path):
    r=offline_run(tmp_path);prepare_run(r)
    with pytest.raises(LiveAdmissionDenied):r.reserve('prepare')
    assert r.failed and r.quota.receipt()['stopped']


@pytest.mark.parametrize('mutation',['reference','run_id','offline','binding','dependencies','clock','expiry','phase','online_started'])
def test_parent_scope_cannot_change_or_extend(tmp_path,mutation):
    ticks=[0.0];r=offline_run(tmp_path,lambda:ticks[0])
    if mutation=='binding':r.binding['worker_id']='worker-1'
    elif mutation=='dependencies':r.dependencies={}
    elif mutation=='clock':r.clock=lambda:0
    elif mutation=='expiry':ticks[0]=14400
    elif mutation=='phase':r.phase='online'
    elif mutation=='online_started':r.online_started=0
    else:setattr(r,mutation,not r.offline if mutation=='offline' else 'changed')
    with pytest.raises(LiveAdmissionDenied):r.check()
    assert r.failed


def test_preparation_mutation_or_missing_receipt_blocks_online(tmp_path):
    r=offline_run(tmp_path)
    with pytest.raises(LiveAdmissionDenied):r.begin_online()
    prepare_run(r);r.preparation['document']['weight_bytes_read']=1
    with pytest.raises(LiveAdmissionDenied):r.begin_online()


def test_online_deadline_is_separate_but_bounded(tmp_path):
    ticks=[0.0];r=offline_run(tmp_path,lambda:ticks[0]);prepare_run(r)
    ticks[0]=14300;r.begin_online();r.check()
    ticks[0]+=1050
    with pytest.raises(LiveAdmissionDenied):r.check()


def test_no_explicit_live_grant_no_storage_or_network(tmp_path):
    with pytest.raises(LiveAdmissionDenied,match='NEW_EXPLICIT'):
        paired.open_live_run(root=ROOT,output=tmp_path/'denied',run_id='deny',reference='old',
            approved_commit='a'*40,approved_manifest_sha256='b'*64)
    assert not (tmp_path/'denied').exists()
    r=offline_run(tmp_path)
    with pytest.raises(LiveAdmissionDenied,match='live_separated'):
        paired.execute_identity_phase(r,phase='prepare')


def test_default_CLI_and_missing_grant_never_send(monkeypatch,capsys):
    import runpy,sys
    scope=runpy.run_path(str(ROOT/'scripts/run_p2_d7_separated.py'))
    monkeypatch.setattr(sys,'argv',['run_p2_d7_separated.py'])
    scope['main']();value=json.loads(capsys.readouterr().out)
    assert value['experimental_network_requests']==0 and not value['execution_authorized']
    assert value['limits']['weight_bytes']==16381550382
    monkeypatch.setattr(sys,'argv',['run_p2_d7_separated.py','--mode','live'])
    with pytest.raises(SystemExit):scope['main']()


def test_remote_scan_exact_bytes_then_metadata_refresh_without_read(tmp_path,monkeypatch):
    (tmp_path/'a').write_bytes(b'abc');(tmp_path/'b').write_bytes(b'defg');sizes={'a':3,'b':4}
    hashes,times,snap,count=remote.checked_weights(tmp_path,sizes,phase='prepare')
    assert count==7 and hashes['a']==hashlib.sha256(b'abc').hexdigest()
    def forbidden(*args,**kwargs):raise AssertionError('refresh must not open weights')
    monkeypatch.setattr(remote.os,'open',forbidden)
    h,t,after,n=remote.checked_weights(tmp_path,sizes,phase='refresh',expected_snapshot=snap)
    assert after==snap and (h,t,n)==({},{},0)


@pytest.mark.parametrize('kind',['wrong_size','truncate','grow','replace','change_after_file','link_swap'])
def test_file_changes_before_during_after_scan_rejected(tmp_path,kind):
    a=tmp_path/'a';b=tmp_path/'b';a.write_bytes(b'abc');b.write_bytes(b'def')
    if kind=='wrong_size':a.write_bytes(b'a')
    if kind=='link_swap':
        original=tmp_path/'target';original.write_bytes(b'abc');a.unlink();a.symlink_to(original)
    def progress(event,**kw):
        if event=='weight_file_started' and kw['name']=='a':
            if kind=='truncate':a.write_bytes(b'a')
            if kind=='grow':a.write_bytes(b'abcdef')
            if kind=='replace':
                new=tmp_path/'new';new.write_bytes(b'abc');new.replace(a)
            if kind=='link_swap':
                target=tmp_path/'other';target.write_bytes(b'abc');a.unlink();a.symlink_to(target)
        if event=='weight_file_started' and kw['name']=='b' and kind=='change_after_file':a.write_bytes(b'xyz')
    with pytest.raises((ValueError,OSError)):
        remote.checked_weights(tmp_path,{'a':3,'b':3},phase='prepare',progress=progress)


def test_remote_collector_reuses_original_checks_and_never_fakes_refresh(tmp_path):
    (tmp_path/'a').write_bytes(b'abc')
    source=f'''from pathlib import Path
import hashlib
def ownership_path(worker):return {str(tmp_path)!r}
def collect(state_path,*,engineering_pilot,worker_id):
 model=Path(state_path);weights={{}};weight_times={{}}
 for name in ['a']:
  h=hashlib.sha256()
  with (model/name).open('rb') as f:
   for block in iter(lambda:f.read(8),b''):h.update(block)
  weights[name]=h.hexdigest()
 return dict(weights=weights,weight_file_times=weight_times,weight_files_predate_process_start=True,worker_id=worker_id)
'''
    first=remote.collect_document(source,phase='prepare',binding={'worker_id':'worker-0'},sizes={'a':3})
    quick=remote.collect_document(source,phase='refresh',binding={'worker_id':'worker-0'},sizes={'a':3},prepared_snapshot=first['file_snapshot'])
    assert first['metadata']['weights']['a']==hashlib.sha256(b'abc').hexdigest()
    assert first['weight_bytes_read']==3 and quick['weight_bytes_read']==0
    assert not quick['full_weight_hashes_computed'] and 'weights' not in quick['metadata']


def test_actual_remote_program_is_in_memory_only_and_has_remote_deadline():
    for phase in ('prepare','refresh'):
        code=remote.build_remote_program(ROOT,phase=phase,binding={'worker_id':'worker-0'})
        compile(code,'<offline>','exec')
        assert b'signal.setitimer' in code


@pytest.mark.parametrize('failure',[None,'release','exit','timeout','popen','audit_write'])
def test_owned_Fake_SSH_runs_actual_production_phase_and_seals_evidence(tmp_path,monkeypatch,failure):
    import subprocess
    monkeypatch.setattr(paired,'require_clean_worktree',lambda root:None)
    r=paired.SeparatedIdentityRun(paired._FACTORY,root=ROOT,output=tmp_path/'live_fixture',
        run_id='fake_ssh',reference='OFFLINE_ONLY_FAKE_PROCESS',ledger=NonceLedger(tmp_path/'nonce.sqlite3'),offline=False)
    # Supply a reviewed argv fixture rather than accessing a live SSH launcher.
    path=tmp_path/'argv.json'
    path.write_text(json.dumps({'ssh_argv':['ssh','-E','unused',
        '-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ClearAllForwardings=yes',
        '-o','ConnectionAttempts=1','-o','ConnectTimeout=15','-o','PasswordAuthentication=no',
        '-o','IdentitiesOnly=yes','risk-agent-remote','old-command']}))
    monkeypatch.setattr(paired,'SSH_SOURCE',str(path))
    p=packet(r.binding);calls=[];killed=[]
    class Process:
        pid=987654321
        returncode=None
        def communicate(self,input=None,timeout=None):
            if input is not None:
                assert b'collect_document' in input and timeout==14375
                if failure=='timeout':raise subprocess.TimeoutExpired('fake-SSH',timeout)
            self.returncode=255 if failure in ('exit','timeout') else 0
            return p['raw_stdout_utf8'].encode(),b'fixture-proxy-receipt'
        def poll(self):return self.returncode
    def popen(command,**kwargs):
        calls.append(command)
        assert command[-1]=='python3 -u -' and not any(x in command for x in ['-L','-R','-D','-N'])
        assert kwargs['start_new_session'] is True
        if failure=='popen':raise OSError('injected fork error')
        Path(command[command.index('-E')+1]).write_text('Authenticated using "publickey"\nExit status 0\n')
        return Process()
    monkeypatch.setattr(paired,'subprocess',SimpleNamespace(Popen=popen,PIPE=subprocess.PIPE,
        TimeoutExpired=subprocess.TimeoutExpired))
    monkeypatch.setattr(paired.os,'killpg',lambda pid,sig:killed.append((pid,sig)))
    released=[]
    def release(stderr):
        released.append(True);return {'released':failure not in ('release','popen'),'offline_mock':True}
    monkeypatch.setattr(paired.StandingPreflight,'_release_proxy',release)
    if failure=='audit_write':
        write=Path.write_bytes
        def fail_write(path,data):
            if path.name=='stdout.raw':raise OSError('injected audit disk failure')
            return write(path,data)
        monkeypatch.setattr(Path,'write_bytes',fail_write)
    if failure:
        with pytest.raises(Exception):paired.execute_identity_phase(r,phase='prepare')
        assert r.failed and r.quota.receipt()['stopped']
    else:
        result=paired.execute_identity_phase(r,phase='prepare');r.accept_preparation(result)
        assert r.preparation_hash and not r.failed
    assert len(calls)==1
    assert len(released)==1
    assert bool(killed)==(failure=='timeout')
    if failure=='audit_write':return
    manifest=json.loads((r.output/'prepare/artifact_manifest.json').read_text())
    for name,item in manifest.items():
        data=(r.output/'prepare'/name).read_bytes()
        assert hashlib.sha256(data).hexdigest()==item['sha256'] and len(data)==item['size_bytes']


@pytest.mark.parametrize('peer_ok,model_ok',[(True,True),(False,True),(True,False)])
def test_composite_GET_reuses_strict_transport_with_new_proof(tmp_path,monkeypatch,peer_ok,model_ok):
    from risk_agent.collection.separated_identity_preflight import SeparatedD7Preflight
    from risk_agent.collection import exploratory_preflight as original
    now=datetime.now(timezone.utc);r=offline_run(tmp_path)
    v=proofs.SeparatedIdentityVerifier(root=ROOT,settings=settings_for_gate(ROOT),binding=r.binding,
        preparation=packet(r.binding,now=now),refresh=packet(r.binding,'refresh',now),now=now)
    p=object.__new__(SeparatedD7Preflight)
    p.settings=settings_for_gate(ROOT);p.verifier=v
    p.batch=SimpleNamespace(digest='mock-parent',commit='a'*40,bindings=[SimpleNamespace(cohort_manifest_sha256='b'*64)])
    p.cache={'worker-0':{'server_evidence':v.evidence.proof}}
    out=tmp_path/'get';out.mkdir();p._next=lambda kind,worker:out
    class TLS:
        def getpeercert(self,binary):return b'fixture-peer' if peer_ok else b'wrong-peer'
    class Stream:
        def get_extra_info(self,name):return TLS()
    calls=[]
    def handle(request):
        calls.append(request)
        return httpx2.Response(200,json={'data':[{'id':p.settings.model_id if model_ok else 'wrong-model'}]},
            extensions={'network_stream':Stream()})
    def transport(**kwargs):
        assert kwargs['verify'].check_hostname and kwargs['trust_env'] is False and kwargs['retries']==0
        return httpx2.MockTransport(handle)
    monkeypatch.setattr(original.httpx2,'HTTPTransport',transport)
    if peer_ok and model_ok:assert p._get('worker-0')['b0']['TLS_verified']
    else:
        with pytest.raises(LiveAdmissionDenied):p._get('worker-0')
    assert len(calls)==1 and calls[0].url.path=='/v1/models'
    receipt=json.loads((out/'b0.json').read_text())
    assert receipt['client_closed'] and receipt['models_get_count']==1 and receipt['model_generations']==0


def test_full_composite_mock_chain_keeps_existing_Runner_hashes_and_budget(tmp_path,monkeypatch):
    import time
    from risk_agent.collection import d7_admission as d7
    from risk_agent.collection import separated_identity_preflight as pre
    from risk_agent.collection.d7_runner import D7Collector
    from risk_agent.collection.saved_expansion_cases import load_saved_cases
    from test_p2_d7_gate import Oracle
    from risk_agent.collection.exploratory_clock import AuthorizationClock
    # All synthetic evidence and the authorization clock share one UTC anchor.
    anchor=datetime.now(timezone.utc);mono=time.monotonic()
    class UTC(datetime):
        @classmethod
        def now(cls,tz=None):return anchor+timedelta(seconds=time.monotonic()-mono)
    monkeypatch.setattr(pre,'datetime',UTC)
    monkeypatch.setattr(d7,'AuthorizationClock',lambda path,**kw:AuthorizationClock(path,utc=lambda:UTC.now(timezone.utc),**kw))
    r=offline_run(tmp_path);first=prepare_run(r);r.begin_online()
    b=D7Session(_FACTORY,root=ROOT,output=tmp_path/'online',run_id=r.run_id,task_id=PRIMARY,
        settings=settings_for_gate(ROOT),reference=r.reference,ledger=r.ledger,offline=True,identity_run=r)
    p=object.__new__(pre.SeparatedD7Preflight)
    p.batch,p.root,p.output,p.settings=b,ROOT,tmp_path/'preflight',b.settings
    p.output.mkdir();p.identity_run=r;p.verifier=None;p._called=False
    p.cache={};p.last_receipts={};p._receipt_hashes={}
    quick=packet(r.binding,'refresh');quick['document']['metadata']['observed_at']=UTC.now(timezone.utc).isoformat();reseal(quick)
    def refresh(grant,phase):
        assert phase=='refresh';r.reserve('online');return quick
    monkeypatch.setattr(pre,'execute_identity_phase',refresh)
    def get(worker):
        r.reserve_get()
        return {'b0':dict(batch_digest=b.digest,worker_id='worker-0',
            cohort_manifest_sha256=b.bindings[0].cohort_manifest_sha256,git_commit=b.commit,
            models_get_count=1,model_generations=0,http_status=200,TLS_verified=True,client_closed=True,
            completed_at=UTC.now(timezone.utc).isoformat())}
    p._get=get;b._preflight=p
    case=next(c for c in load_saved_cases(ROOT) if c.task.task_id==PRIMARY)
    provider=Oracle(case.task.expected['result'])
    c=D7Collector(batch=b,directory=tmp_path/'collection',fixture_provider=provider)
    c.preflight=p
    open_task=b.open_task
    def sealed_open(task_id,*,prerequisites):
        p.verify_task_receipt(b.bindings[0],prerequisites)
        return open_task(task_id,prerequisites=prerequisites)
    b.open_task=sealed_open
    result=c.run_single()
    assert result['status']=='OFFLINE_FIXTURE_POSITIVE',result
    assert result['source_restore_continue_wire_equal'] and result['checkpoint_count']==1
    assert all(result['component']['restore_hashes'].values()) and result['component']['first_input_exact']
    assert result['cost']['model_requests']==5 and result['resources_released']
    assert not result['research_dataset_eligible'] and not result['real_model_positive']
    handoff=json.loads((b.output/'budget_handoff.json').read_text())
    assert handoff['source_spent']['model_requests']==1 and handoff['continue_remaining']['model_requests']==9
    assert not handoff['budget_reset'] and b.closed and not b.failed
    r.close();assert r.closed


def proposed_manifest():
    from risk_agent.collection.d7_admission import dependency_hashes
    from risk_agent.collection.d7_budget import TOTAL,SOURCE_CAPS,CONTINUE_RESERVE
    from risk_agent.collection.saved_expansion_cases import load_saved_cases
    from risk_agent.collection.answer_contracts import AnswerContracts,PublicAnswerTask
    from risk_agent.collection.final_answer_contract import wire_for_domain,prompt_templates
    from risk_agent.agent.agent_state_adapter import canonical_hash
    case=next(c for c in load_saved_cases(ROOT) if c.task.task_id==PRIMARY)
    contract=AnswerContracts(ROOT).bind(PublicAnswerTask.from_document(json.loads((ROOT/case.source_path).read_text())))
    return dict(profile=remote.PROFILE,limits=paired.LIMITS,dependencies=dependency_hashes(ROOT),
        task_id=PRIMARY,worker_id='worker-0',research_dataset_eligible=False,file_sizes=remote.FILE_SIZES,
        source_attempts=1,maximum_checkpoints=1,independent_continues=1,shared_task_budget=TOTAL,
        source_caps=SOURCE_CAPS,continue_minimum_reserve=CONTINUE_RESERVE,answer_contract_hash=contract.digest,
        expected_wire_hash=canonical_hash(wire_for_domain(case.task.domain,contract)),
        prompt_template_hash=canonical_hash(prompt_templates(contract)),
        model_id=settings_for_gate(ROOT).model_id,generation=settings_for_gate(ROOT).inference,
        original_task_prompt_sha256=hashlib.sha256(case.task.prompt.encode()).hexdigest(),
        full_scan_freshness_seconds=600,identity_lifetime_seconds=3600,automatic_retry=False,worker_failover=False)


@pytest.mark.parametrize('change',[None,'manifest_sha','commit','acceptance','task','worker','total','source',
                                  'continue','freshness','contract','model','generation','retry','eligibility'])
def test_new_live_factory_validates_frozen_scope_before_any_SSH(tmp_path,monkeypatch,change):
    from risk_agent.agent.agent_state_adapter import canonical_hash
    from risk_agent.intervention import user_confirmed_admission as user
    from risk_agent.intervention.live_preflight import git_head
    m=proposed_manifest()
    if change=='task':m['task_id']='wrong'
    if change=='worker':m['worker_id']='worker-1'
    if change=='total':m['shared_task_budget']={**m['shared_task_budget'],'model_requests':11}
    if change=='source':m['source_caps']={**m['source_caps'],'model_requests':2}
    if change=='continue':m['continue_minimum_reserve']={**m['continue_minimum_reserve'],'model_requests':0}
    if change=='freshness':m['full_scan_freshness_seconds']=601
    if change=='contract':m['answer_contract_hash']='b'*64
    if change=='model':m['model_id']='wrong'
    if change=='generation':m['generation']={**m['generation'],'temperature':1}
    if change=='retry':m['automatic_retry']=True
    if change=='eligibility':m['research_dataset_eligible']=True
    path=tmp_path/'manifest.json';path.write_text(json.dumps(m))
    acceptance=tmp_path/'acceptance.json';acceptance.write_text(json.dumps(dict(
        status='FAIL' if change=='acceptance' else 'PASS',dependency_hash=canonical_hash(m['dependencies']))))
    monkeypatch.setattr(paired,'MANIFEST',str(path));monkeypatch.setattr(paired,'ACCEPTANCE',str(acceptance))
    monkeypatch.setattr(paired,'require_clean_worktree',lambda root:None)
    monkeypatch.setattr(user,'_open_local_ledger',lambda:NonceLedger(tmp_path/'fixture_ledger.sqlite3'))
    kw=dict(root=ROOT,output=tmp_path/'output',run_id='fixture_admission',
        reference='USER_CONFIRMED_P2_D7_SEPARATED_STAGE3_OFFLINE_FIXTURE',
        approved_commit='a'*40 if change=='commit' else git_head(ROOT),
        approved_manifest_sha256='a'*64 if change=='manifest_sha' else hashlib.sha256(path.read_bytes()).hexdigest(),
        confirm_full_preparation_and_single_gate=True)
    if change:
        with pytest.raises(LiveAdmissionDenied):paired.open_live_run(**kw)
        assert not (tmp_path/'output').exists()
    else:
        run=paired.open_live_run(**kw);assert not run.offline and run.phase=='prepare'
        assert not run.quota.receipt()['claims']
