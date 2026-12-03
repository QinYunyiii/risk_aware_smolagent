from dataclasses import replace
import json
from pathlib import Path
import pytest

from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.live_pilot_admission import run_live_branch
from risk_agent.intervention.model_backed_schema import Action, InputContractViolation
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from live_gate_helpers import ROOT, setup_live, no_live_network, evidence, FakeIdentityVerifier


@pytest.fixture(scope='module')
def bindings(tmp_path_factory):return load_pilot_bindings(ROOT,tmp_path_factory.mktemp('live_admission_bindings')/'tasks')


def test_source_checkpoint_mutation_rejected_before_client(tmp_path,bindings):
    b,a,r,p=setup_live(tmp_path,bindings[0]);path=b.checkpoint.checkpoint_path/'agent/agent_state.json'
    path.write_bytes(path.read_bytes()+b'\n')
    with pytest.raises(InputContractViolation):run_live_branch(r,b,Action.CONTINUE,a)
    assert not p.requests and not a.http_clients


@pytest.mark.parametrize('field',['taskspec_hash','verifier_version','catalog_hash'])
def test_task_verifier_catalog_tampering_rejected(tmp_path,bindings,field):
    b,a,r,p=setup_live(tmp_path,bindings[0]);b.record[field]='tampered'
    with pytest.raises(InputContractViolation):run_live_branch(r,b,Action.CONTINUE,a)
    assert not p.requests


def test_action_change_and_replan_suffix_tampering_rejected(tmp_path,bindings):
    b,a,r,p=setup_live(tmp_path,bindings[0])
    with pytest.raises(LiveAdmissionDenied):run_live_branch(r,b,Action.REPLAN,a)
    r.replan_prompt+=' altered'
    with pytest.raises(InputContractViolation):run_live_branch(r,b,Action.CONTINUE,a)
    assert not p.requests


def test_three_branches_share_no_mutable_state(tmp_path,bindings):
    rows=[];clients=[]
    for index,action in enumerate([Action.CONTINUE,Action.REPLAN,Action.RETRY]):
        folder=tmp_path/str(index);folder.mkdir()
        b,a,r,p=setup_live(folder,bindings[0],action)
        result=run_live_branch(r,b,action,a);rows.append(result);clients.extend(a.http_clients)
    assert len({r['workspace'] for r in rows})==3 and len({r['sqlite_inode'] for r in rows})==3
    assert all(r['initial_hashes']==rows[0]['initial_hashes'] for r in rows)
    assert all(r['initial_budget']==rows[0]['initial_budget'] for r in rows)
    assert len({id(c) for c in clients})==3 and all(c.is_closed for c in clients)


def test_one_consumed_authorization_covers_exactly_three_isolated_branches(tmp_path,bindings):
    import httpx2
    from risk_agent.intervention.live_production_adapter import LiveProductionAdapter
    from risk_agent.intervention.pilot_mock_provider import PublicPilotMockProvider
    b,first,runner,provider=setup_live(tmp_path,bindings[0]);adapters=[first];rows=[]
    rows.append(run_live_branch(runner,b,Action.CONTINUE,first))
    for action in [Action.REPLAN,Action.RETRY]:
        adapter=LiveProductionAdapter(root=ROOT,binding=b,settings=first.settings,session=first.session,action=action,
            server_evidence=evidence(first.settings,b.record['worker_id'],now=first.session._utc_clock()),server_verifier=FakeIdentityVerifier(),
            transport=httpx2.MockTransport(PublicPilotMockProvider()))
        adapters.append(adapter);rows.append(run_live_branch(runner,b,action,adapter))
    assert all(r['status']=='VERIFIED' and r['y']==1 for r in rows)
    assert len(first.session.branches)==3
    assert first.session.model_requests==sum(len(a.wire_records) for a in adapters)
    assert len({r['sqlite_inode'] for r in rows})==3
    assert all(r['initial_hashes']==rows[0]['initial_hashes'] for r in rows)
    with pytest.raises(LiveAdmissionDenied):
        LiveProductionAdapter(root=ROOT,binding=b,settings=first.settings,session=first.session,action='CONTINUE',
            server_evidence=evidence(first.settings,b.record['worker_id'],now=first.session._utc_clock()),server_verifier=FakeIdentityVerifier(),
            transport=httpx2.MockTransport(PublicPilotMockProvider()))


@pytest.mark.parametrize('mode',['NA','VETO'])
def test_NA_and_safety_veto_are_not_failure_labels(tmp_path,bindings,monkeypatch,mode):
    from risk_agent.intervention import model_backed_runner as engine
    from risk_agent.intervention.model_backed_schema import SafetyVeto
    b,a,r,p=setup_live(tmp_path,bindings[0],Action.RETRY)
    if mode=='NA':monkeypatch.setattr(engine,'public_retry_target',lambda *args:None)
    else:
        def veto(*args):raise SafetyVeto('offline conservative safety veto')
        monkeypatch.setattr(engine.ActionSafetyGuard,'require_retry',veto)
    result=run_live_branch(r,b,Action.RETRY,a)
    assert result['status']==('NOT_APPLICABLE' if mode=='NA' else 'SAFETY_VETO')
    assert result['y'] is None and not p.requests and all(c.is_closed for c in a.http_clients)


def test_interrupted_agent_stream_closed(tmp_path,bindings,monkeypatch):
    from risk_agent.collection.output_contract import CheckpointableToolCallingAgent
    closed=[]
    class Interrupted:
        def __iter__(self):return self
        def __next__(self):raise RuntimeError('offline interrupted stream')
        def close(self):closed.append(True)
    b,a,r,p=setup_live(tmp_path,bindings[0])
    monkeypatch.setattr(CheckpointableToolCallingAgent,'resume',lambda *args,**kwargs:Interrupted())
    result=run_live_branch(r,b,Action.CONTINUE,a)
    assert result['status']=='INFRASTRUCTURE_CENSORING' and result['y'] is None
    assert closed==[True] and all(c.is_closed for c in a.http_clients)
