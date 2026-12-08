"""Fake SSH + strict-TLS Mock GET + native Agent branches, never real network."""
import ast
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import socket
from types import SimpleNamespace

import certifi
import httpx2
import pytest

from risk_agent.intervention.live_gate_authorization import NonceLedger,LiveAdmissionDenied
from risk_agent_d93.admission import open_batch,APPROVED_MANIFEST
from risk_agent_d93.preflight import ContinuationPreflight,FixtureTransport
from risk_agent_d93.runner import ContinuationRunner
from risk_agent_d93.execution import collect,results
from risk_agent_d91.time_evidence import NS,iso,utc_ns
from risk_agent_d91.preflight_time import PROFILE
from test_separated_identity import packet
from test_p2_d8_pilot import NativeFixture,proof

ROOT=Path(__file__).resolve().parents[1]
pytestmark=pytest.mark.timeout(240)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*a,**k):raise AssertionError('D93_OFFLINE_NO_SSH_HTTP_TLS_NETWORK')
    monkeypatch.setattr(socket.socket,'connect',deny);monkeypatch.setattr(socket,'getaddrinfo',deny)
    monkeypatch.setenv('RISK_AGENT_API_KEY','d93-fixture-only-not-a-real-key')
    monkeypatch.setenv('RISK_AGENT_CA_BUNDLE',certifi.where())


class FakeIdentity:
    def __init__(self,batch,*,bad_nonce=False):
        self.batch=batch;self.ssh=[];self.gets=[];self.bad_nonce=bad_nonce;self.clients=[]

    def fixture(self):
        backend=self
        class Process:
            def __init__(self,argv,**kwargs):
                self.argv=argv;self.pid=123456789;self.returncode=None
                Path(argv[argv.index('-E')+1]).write_text('Authenticated using "publickey".\nExit status 0\n')
            def communicate(self,input=None,timeout=None):
                tree=ast.parse(input)
                node=next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='settings' for t in n.targets))
                settings=json.loads(ast.literal_eval(node.value.args[0]))
                calls=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='_d91_stamp']
                assert len(calls)==1
                fields=ast.literal_eval(calls[0].args[1]);phase=settings['phase'];binding=settings['binding']
                p=packet(binding,phase,datetime.now(timezone.utc));doc=p['document'];doc['profile']=PROFILE
                sample=backend.batch.time_context.sample()
                doc['time_evidence']=dict(fields,remote_hostname=doc['metadata']['hostname'],
                    remote_host_boot_id='22222222-2222-4222-8222-222222222222',remote_worker_pid=doc['metadata']['pid'],
                    remote_process_start_time=doc['metadata']['process_start_time'],
                    remote_process_start_ticks=str(doc['metadata']['process_start_ticks']),
                    remote_wall_utc=iso(utc_ns(sample.wall_utc)+3*NS),remote_monotonic_ns=sample.monotonic_ns+5000*NS,
                    remote_clock_sync_status='UNKNOWN',remote_reported_clock_offset='UNKNOWN',remote_reported_clock_uncertainty='UNKNOWN')
                if backend.bad_nonce:doc['time_evidence']['challenge_nonce']='WRONG'
                backend.ssh.append(dict(phase=phase,binding=binding,program_sha=hashlib.sha256(input).hexdigest()))
                self.returncode=0
                return json.dumps(doc,sort_keys=True).encode(),b'FAKE SSH ONLY'
            def poll(self):return self.returncode
        peer=b'fixture-peer'
        class Client(httpx2.Client):
            def __init__(self,**kwargs):
                def handle(request):
                    backend.gets.append(str(request.url));assert request.method=='GET'
                    stream=SimpleNamespace(get_extra_info=lambda key:SimpleNamespace(getpeercert=lambda binary:peer))
                    return httpx2.Response(200,json={'data':[{'id':'Qwen/Qwen3-8B'}]},extensions={'network_stream':stream})
                super().__init__(**{**kwargs,'transport':httpx2.MockTransport(handle)})
                backend.clients.append(self)
        def transport(**kwargs):
            assert kwargs['verify'].check_hostname and kwargs['verify'].verify_mode==2
            assert kwargs['trust_env'] is False and kwargs['retries']==0
            return None
        fake_http=SimpleNamespace(Client=Client,HTTPTransport=transport)
        return FixtureTransport(popen=Process,httpx=fake_http,
            release_proxy=lambda raw:dict(released=True,fixture_only=True,other_processes_touched=False))


def setup(tmp_path):
    b=open_batch(root=ROOT,output=tmp_path/'authorization',run_id='d93_offline',ledger=NonceLedger(tmp_path/'nonces.sqlite'),offline=True)
    native=NativeFixture(b.cases)
    runner=ContinuationRunner(batch=b,directory=tmp_path/'collection',fixture_provider=native)
    backend=FakeIdentity(b)
    preflight=ContinuationPreflight(b,tmp_path/'preflight',fixture=backend.fixture())
    return b,runner,backend,preflight,native


def test_exact28_and_live_code_binding_before_grant_claim(tmp_path):
    b,_,_,_,_=setup(tmp_path)
    assert len(b.bindings)==28 and b.cases[0].slot['source_order']==21 and b.cases[-1].slot['source_order']==48
    assert b.manifest_sha==APPROVED_MANIFEST
    for old in b.proposal['completed_tasks']:assert old not in {c.task.task_id for c in b.cases}
    ledger=NonceLedger(tmp_path/'denied.sqlite')
    with pytest.raises(LiveAdmissionDenied):
        open_batch(root=ROOT,output=tmp_path/'denied',run_id='denied',ledger=ledger,offline=False,
                   approved_execution_commit='0'*40,confirm_new_code_binding=False)
    assert not (tmp_path/'denied').exists()


def test_one_real_body_mock_v2_identity_then_source_restore_three_actions(tmp_path):
    b,r,f,p,n=setup(tmp_path);binding=b.bindings[0]
    b.prepare_task(binding);evidence=p(binding)
    r.run_task(binding,evidence)
    assert len(r.sources)==1 and len(r.results)==3 and len(f.ssh)==2 and len(f.gets)==1
    assert all(x['six_hashes_match'] and x['source_unchanged'] and x['client_closed'] for x in r.results)
    assert b.time_context._receipts
    assert len({json.dumps(x['initial_budget'],sort_keys=True) for x in r.results})==1
    assert all(c.is_closed for c in f.clients)


def test_complete28_production_mock_shared_clock_cumulative_budget_and_epoch_limits(tmp_path):
    b,r,f,p,n=setup(tmp_path)
    collect(b,r,p)
    assert b.closed and not b.failed and b.index==28 and len(r.sources)==28
    assert len(f.ssh)==33 and len(f.gets)==28
    assert Counter(x['phase'] for x in f.ssh)==dict(prepare=5,refresh=28)
    assert all(x['six_hashes_match'] and x['source_unchanged'] and x['client_closed'] for x in r.results)
    assert b.preflight_quota.receipt()['limits']==dict(ssh=33,get=28,full_preparations=5,weight_bytes=81907751910)
    final=results(b,r,status='OFFLINE_FIXTURE_PASS',failure=None)
    assert final['planned_source_attempts']==28 and final['offline_fixture'] and not final['research_dataset_eligible']
    assert sum(x['cost']['model_requests'] for x in b.receipts)==len(n.calls)<=396
    for k,limit in b.budget['original_execution_total'].items():
        used=sum(t['cost'][k] for t in b.receipts)
        assert b.budget['actual_consumed'][k]+b.budget['reserved_in_failed_parent'][k]+used<=limit
    for source in r.sources:
        rows=[x for x in r.results if x['task_id']==source['task_id']]
        if source['checkpoint_id']:
            assert len(rows)==3 and len({x['workspace'] for x in rows})==3
            assert len({x['sqlite_inode'] for x in rows})==3
            assert len({json.dumps(x['initial_hashes'],sort_keys=True) for x in rows})==1


def test_bad_time_nonce_aborts_before_GET_or_model_and_cannot_repeat(tmp_path):
    b,r,_,_,n=setup(tmp_path)
    # Use a separately owned fake directory, not a second production grant.
    backend=FakeIdentity(b,bad_nonce=True)
    pre=ContinuationPreflight(b,tmp_path/'bad_preflight',fixture=backend.fixture())
    b.prepare_task(b.bindings[0])
    with pytest.raises(LiveAdmissionDenied):pre(b.bindings[0])
    assert b.failed and len(backend.ssh)==1 and not backend.gets and not n.calls
    with pytest.raises(LiveAdmissionDenied):pre(b.bindings[0])
    assert len(backend.ssh)==1


def test_budget_stop_and_nonce_and_action_replay_without_network(tmp_path):
    b,r,_,_,n=setup(tmp_path)
    with pytest.raises(LiveAdmissionDenied):b.prepare_task(b.bindings[1])
    x=b.bindings[0];b.prepare_task(x);b.open_task(x,proof(b))
    with pytest.raises(LiveAdmissionDenied):b.phase('REPLAN')
    b.phase('source');b.active['phase']['session'].model_requests+=1
    with pytest.raises(LiveAdmissionDenied):b.check()
    assert b.failed and not n.calls
    with pytest.raises(LiveAdmissionDenied):
        open_batch(root=ROOT,output=tmp_path/'again',run_id='d93_offline',ledger=b.ledger,offline=True)
