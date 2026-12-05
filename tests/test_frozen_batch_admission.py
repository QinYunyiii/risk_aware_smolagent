"""All approvals, preflight and SSH receipts here are synthetic offline fixtures."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
import hashlib,json,sqlite3
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest

from live_gate_helpers import ROOT,no_live_network
from production_adapter_helpers import local_binding
from test_live_experiment_launch import metadata
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention import frozen_batch_admission as batch
from risk_agent.intervention import user_confirmed_admission as user
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.live_preflight import admission_expectations,tls_metadata
from risk_agent.intervention.live_pilot_admission import require_b1_production_session
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from risk_agent.intervention.trusted_operator_verifier import canonical_bytes


@pytest.fixture(scope='module')
def bindings(tmp_path_factory):
    return load_pilot_bindings(ROOT,tmp_path_factory.mktemp('frozen_batch_binding')/'private_tasks')


@pytest.fixture
def ctx(tmp_path,monkeypatch,bindings):
    fixed=datetime.now(timezone.utc)
    clock=SimpleNamespace(now=fixed)
    class ClockUTC(datetime):
        @classmethod
        def now(cls,tz=None):return clock.now.astimezone(tz) if tz else clock.now.replace(tzinfo=None)
    monkeypatch.setattr(batch,'datetime',ClockUTC)
    monkeypatch.setattr(batch,'require_clean_worktree',lambda root:None)
    monkeypatch.setattr(user,'state_directory',lambda:tmp_path/'state')
    settings=RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')
    contracts,caps=batch.frozen_batch_contracts(ROOT,bindings,settings)
    return SimpleNamespace(bindings=bindings,settings=settings,caps=caps,contracts=contracts,clock=clock,
        tmp=tmp_path,monkeypatch=monkeypatch)


def approval(ctx,ref='OFFLINE_B2_FIXTURE_ONLY',run_id='offline_batch_fixture',**changes):
    return batch.make_batch_approval(root=ROOT,bindings=ctx.bindings,settings=ctx.settings,
        approval_reference=ref,run_id=run_id,limits={**ctx.caps,**changes},confirm_b2=True)


def opened(ctx,proof=None,ref='OFFLINE_B2_FIXTURE_ONLY',run_id='offline_batch_fixture'):
    return batch.open_batch_user_session(root=ROOT,bindings=ctx.bindings,settings=ctx.settings,
        approval=proof or approval(ctx,ref,run_id),approval_reference=ref,run_id=run_id)


def prerequisites(ctx,binding=None,allow_unknown=False,**changes):
    binding=binding or ctx.bindings[0]
    worker=binding.record['worker_id']
    m=metadata()
    m.update(worker_id=worker,port=8000 if worker=='worker-0' else 8001,
        ca_sha256=tls_metadata(ctx.settings)[0]['ca_sha256'],
        observed_at=(ctx.clock.now-timedelta(seconds=1)).isoformat())
    m.update(changes)
    raw=canonical_bytes(m)
    audit=dict(evidence_role='live_read_only_ssh_collection',ssh_exit_code=0,ssh_attempts=1,remote_commands=1,
        tunnels_created=0,batch_mode=True,strict_host_key_checking=True,clear_all_forwardings=True,
        user_approval_reference='OFFLINE_SSH_FIXTURE_NEVER_LIVE',stdout_sha256=hashlib.sha256(raw).hexdigest())
    evidence=user.make_user_server_evidence(root=ROOT,settings=ctx.settings,raw_metadata=raw,ssh_audit=audit,
        worker_id=worker,allow_unknown_vllm_version=allow_unknown)
    e=admission_expectations(ROOT,binding,ctx.settings)
    b0=canonical_bytes(dict(evidence_role='live_b0_preflight',status='PASS',
        completed_at=(ctx.clock.now-timedelta(seconds=1)).isoformat(),
        **{k:e[k] for k in ('repository_commit','pilot_manifest_sha256','endpoint','worker_id')},
        result=dict(http_status=200,TLS_verified=True,client_closed=True,models_get_count=1,
            model_generations=0,model_ids=[e['model_id']]),
        session=dict(failed=False,network_requests=1,model_requests=0,prompt_tokens=0,completion_tokens=0)))
    return dict(b0_receipt=b0,server_evidence=evidence)


def opened_cp(ctx):
    b=opened(ctx)
    return b,*b.open_checkpoint('pilot_day4_01',**prerequisites(ctx))


def finished_rows(ctx,session,tool_calls=0):
    contract=next(c for c in ctx.contracts if tuple(c['expected']['candidate_ids'])==session.authorization.candidate_ids)
    rows=[]
    for action in contract['actions']:
        candidate=session.authorization.candidate_ids[0]
        cp=session.authorization.checkpoint_ids[0]
        session.begin_branch(candidate,cp,action)
        rows.append(dict(candidate_id=candidate,checkpoint_id=cp,
            worker_id=session.authorization.worker_id,action=action,status='VERIFIED',y=0,source_unchanged=True,client_closed=True,
            six_hashes_match=True,cleanup_errors=[],usage_complete=True,tool_calls=tool_calls,
            model_requests=0,prompt_tokens=0,completion_tokens=0))
    return rows


def test_fixed_two_workers_and_source_derived_caps(ctx):
    assert len(ctx.contracts)==12
    assert [r['expected']['worker_id'] for r in ctx.contracts].count('worker-0')==5
    assert sum(len(r['actions']) for r in ctx.contracts)==27
    assert sum('RETRY' not in r['actions'] for r in ctx.contracts)==9
    assert ctx.caps['maximum_model_requests']==243
    assert ctx.caps['maximum_total_tokens']==1299770
    assert ctx.caps['maximum_tool_calls']==297


def test_no_confirmation_no_ledger_no_approval(ctx):
    with pytest.raises(LiveAdmissionDenied):
        batch.make_batch_approval(root=ROOT,bindings=ctx.bindings,settings=ctx.settings,
            approval_reference='offline',run_id='offline',limits=ctx.caps)
    assert not user.state_directory().exists()


@pytest.mark.parametrize('change',[{'maximum_model_requests':244,'maximum_network_requests':244},
    {'maximum_prompt_tokens':1299771},{'maximum_completion_tokens':248833},{'maximum_total_tokens':1299771},
    {'maximum_tool_calls':298},{'maximum_branch_count':28},{'maximum_wall_time':25000},
    {'maximum_compute_or_cost_budget':25000},{'maximum_total_tokens':True},{'maximum_wall_time':float('nan')}])
def test_parent_budget_cannot_exceed_sources_or_hide_invalid_values(ctx,change):
    with pytest.raises(LiveAdmissionDenied):approval(ctx,**change)


@pytest.mark.parametrize('field,value',[('repository_commit','a'*40),('plan_sha256','b'*64),
    ('pilot_manifest_sha256','c'*64),('run_id','another'),('approval_reference','another'),
    ('research_dataset_eligible',True),('scope','GATE_B1_SINGLE_CHECKPOINT')])
def test_parent_bound_fields_cannot_be_changed(ctx,field,value):
    d=json.loads(approval(ctx).proof);d[field]=value
    with pytest.raises(LiveAdmissionDenied):opened(ctx,batch.BatchApproval(canonical_bytes(d)))
    assert not user.state_directory().exists()


def test_subset_or_reordered_candidates_rejected(ctx):
    for bindings in [ctx.bindings[:1],list(reversed(ctx.bindings))]:
        with pytest.raises(LiveAdmissionDenied):batch.frozen_batch_contracts(ROOT,bindings,ctx.settings)


def test_parent_nonce_stays_spent_after_close_and_recreation(ctx):
    first=opened(ctx);first.close()
    ctx.clock.now+=timedelta(seconds=1)
    with pytest.raises(LiveAdmissionDenied):opened(ctx,approval(ctx))
    assert not opened(ctx,approval(ctx,ref='OFFLINE_NEW',run_id='offline_new'),ref='OFFLINE_NEW',run_id='offline_new').failed


def test_new_reference_cannot_reuse_run_id(ctx):
    opened(ctx).close()
    with pytest.raises(LiveAdmissionDenied):opened(ctx,approval(ctx,ref='NEW_REF'),ref='NEW_REF')


def test_child_nonce_is_durably_claimed_and_replay_stops_parent(ctx):
    p=approval(ctx);d=json.loads(p.proof)
    nonce=hashlib.sha256((d['authorization_nonce']+'\0pilot_day4_01').encode()).hexdigest()
    user._open_local_ledger().claim_record(nonce,'a'*64)
    b=opened(ctx,p)
    with pytest.raises(LiveAdmissionDenied):b.open_checkpoint('pilot_day4_01',**prerequisites(ctx))
    assert b.failed


@pytest.mark.parametrize('candidate',['pilot_day4_02','pilot_day4_13','unknown'])
def test_out_of_scope_or_out_of_order_candidate_fails_closed(ctx,candidate):
    b=opened(ctx)
    with pytest.raises(LiveAdmissionDenied):b.open_checkpoint(candidate,**prerequisites(ctx))
    assert b.failed and b.active is None


@pytest.mark.parametrize('action',['RETRY','UNKNOWN','STOP'])
def test_action_scope_and_order_violation_aborts_whole_batch(ctx,action):
    b,s,e,v=opened_cp(ctx)
    with pytest.raises(LiveAdmissionDenied):s.begin_branch('pilot_day4_01',ctx.bindings[0].checkpoint.checkpoint_id,action)
    assert s.failed and b.failed


def test_branch_replay_stops_batch(ctx):
    b,s,e,v=opened_cp(ctx)
    s.begin_branch('pilot_day4_01',ctx.bindings[0].checkpoint.checkpoint_id,'CONTINUE')
    with pytest.raises(LiveAdmissionDenied):s.begin_branch('pilot_day4_01',ctx.bindings[0].checkpoint.checkpoint_id,'CONTINUE')
    assert b.failed


def test_RETRY_NA_never_becomes_a_real_branch(ctx):
    b=opened(ctx)
    for binding in ctx.bindings[:3]:
        s,e,v=b.open_checkpoint(binding.record['pilot_candidate_id'],**prerequisites(ctx,binding))
        b.finish_checkpoint(s,finished_rows(ctx,s))
    s,e,v=b.open_checkpoint('pilot_day4_04',**prerequisites(ctx,ctx.bindings[3]))
    assert s.authorization.permitted_actions==('CONTINUE','REPLAN')
    with pytest.raises(LiveAdmissionDenied):s.begin_branch('pilot_day4_04',s.authorization.checkpoint_ids[0],'RETRY')
    assert b.failed and s.requests==0


def test_child_joint_budget_cannot_be_increased_after_admission(ctx):
    b,s,e,v=opened_cp(ctx)
    s.maximum_total_tokens+=1
    with pytest.raises(LiveAdmissionDenied):s.check()
    assert b.failed


@pytest.mark.parametrize('field,value',[('worker_id','worker-0'),('candidate_ids',['pilot_day4_02']),
    ('generation_config_hash','a'*64)])
def test_parent_candidate_worker_and_generation_contract_tampering_rejected(ctx,field,value):
    d=json.loads(approval(ctx).proof)
    d['contracts'][0]['expected'][field]=value
    with pytest.raises(LiveAdmissionDenied):opened(ctx,batch.BatchApproval(canonical_bytes(d)))
    assert not user.state_directory().exists()


def test_cannot_admit_two_CP_sessions_simultaneously(ctx):
    b,s,e,v=opened_cp(ctx)
    with pytest.raises(LiveAdmissionDenied):b.open_checkpoint('pilot_day4_01',**prerequisites(ctx))
    assert b.failed and s.failed


def test_production_seal_binds_strict_verifier_and_evidence(ctx):
    b,s,e,v=opened_cp(ctx)
    require_b1_production_session(s,e,v)
    with pytest.raises(LiveAdmissionDenied):require_b1_production_session(s,replace(e,proof=b'changed'),v)
    v.allow_unknown_vllm_version=True
    with pytest.raises(LiveAdmissionDenied):require_b1_production_session(s,e,v)


@pytest.mark.parametrize('limit',['maximum_model_requests','maximum_total_tokens','maximum_tool_calls'])
def test_parent_cumulative_reservation_precedes_any_branch(ctx,limit):
    changes={limit:ctx.contracts[0]['limits'][limit]-1}
    if limit=='maximum_model_requests':changes['maximum_network_requests']=changes[limit]
    b=opened(ctx,approval(ctx,**changes))
    with pytest.raises(LiveAdmissionDenied):b.open_checkpoint('pilot_day4_01',**prerequisites(ctx))
    assert b.failed and b.active is None and b.index==0


def test_request_count_cap_failure_propagates_to_parent(ctx):
    b,s,e,v=opened_cp(ctx)
    for _ in range(27):s.reserve_request(prompt=0,completion=0,timeout=1,model=True)
    with pytest.raises(LiveAdmissionDenied):s.reserve_request(prompt=0,completion=0,timeout=1,model=True)
    assert b.failed and s.failed


def test_joint_token_cap_is_not_prompt_plus_completion(ctx):
    b,s,e,v=opened_cp(ctx)
    s.reserve_request(prompt=s.maximum_total_tokens,completion=0,timeout=1,model=True)
    with pytest.raises(LiveAdmissionDenied):s.reserve_request(prompt=0,completion=1,timeout=1,model=True)
    assert b.failed


def test_invalid_provider_usage_retains_reservation_and_stops_parent(ctx):
    b,s,e,v=opened_cp(ctx)
    ticket=s.reserve_request(prompt=2,completion=2,timeout=1,model=True)
    with pytest.raises(LiveAdmissionDenied):s.settle(ticket,prompt=3,completion=0,elapsed=.1)
    assert s.prompt_tokens==2 and b.failed and b.reserved['maximum_total_tokens']==144849


def test_ordinary_binary_failure_and_known_costs_release_reservation(ctx):
    b,s,e,v=opened_cp(ctx)
    rows=finished_rows(ctx,s,tool_calls=1)
    b.finish_checkpoint(s,rows)
    assert b.index==1 and s.closed and not b.failed and b.used['maximum_tool_calls']==3
    assert b.reserved['maximum_total_tokens']==0
    second,e,v=b.open_checkpoint('pilot_day4_02',**prerequisites(ctx,ctx.bindings[1]))
    assert second.authorization.worker_id=='worker-0'


@pytest.mark.parametrize('change',[{'cleanup_errors':[{'resource':'fixture'}]},{'source_unchanged':False},
    {'six_hashes_match':False},{'client_closed':False},{'status':'INFRASTRUCTURE_CENSORING'},
    {'usage_complete':False},{'tool_calls':12},{'worker_id':'worker-0'}])
def test_bad_CP_receipt_stops_and_retains_full_reservation(ctx,change):
    b,s,e,v=opened_cp(ctx);rows=finished_rows(ctx,s,tool_calls=1)
    if 'tool_calls' in change:
        for r in rows:r.update(change)
    else:rows[0].update(change)
    with pytest.raises(LiveAdmissionDenied):b.finish_checkpoint(s,rows)
    assert b.failed and s.failed and b.index==0 and b.reserved['maximum_tool_calls']==33


def test_unknown_runtime_exception_does_not_extend_to_batch(ctx):
    b=opened(ctx)
    p=prerequisites(ctx,allow_unknown=True,vllm_version='UNKNOWN',vllm_version_status='UNKNOWN',
        engineering_pilot_only=True,research_dataset_eligible=False,
        vllm_version_audit={'status':'UNKNOWN','version':'UNKNOWN','reason':'METADATA_MATCH_COUNT_NOT_ONE','match_count':2})
    with pytest.raises(LiveAdmissionDenied):b.open_checkpoint('pilot_day4_01',**p)
    assert b.failed


@pytest.mark.parametrize('kind',['identity_stale','B0_stale','wrong_worker','B0_mock'])
def test_fresh_exact_real_prerequisite_contract_required(ctx,kind):
    b=opened(ctx);p=prerequisites(ctx)
    if kind=='identity_stale':p=prerequisites(ctx,observed_at=(ctx.clock.now-timedelta(seconds=601)).isoformat())
    elif kind=='wrong_worker':p=prerequisites(ctx,ctx.bindings[1])
    else:
        d=json.loads(p['b0_receipt'])
        if kind=='B0_stale':d['completed_at']=(ctx.clock.now-timedelta(seconds=3601)).isoformat()
        else:d['result']['TLS_verified']=False
        p['b0_receipt']=canonical_bytes(d)
    with pytest.raises(LiveAdmissionDenied):b.open_checkpoint('pilot_day4_01',**p)
    assert b.failed


def test_expiry_between_branches_stops_without_renewal(ctx):
    b,s,e,v=opened_cp(ctx)
    ctx.clock.now+=timedelta(seconds=3601)
    with pytest.raises(LiveAdmissionDenied):s.check()
    assert s.failed and b.failed


def test_clock_rollback_cannot_admit_child_before_parent_issue_time(ctx):
    b=opened(ctx)
    ctx.clock.now-=timedelta(seconds=2)
    with pytest.raises(LiveAdmissionDenied):b.open_checkpoint('pilot_day4_01',**prerequisites(ctx))
    assert b.failed and b.active is None


def test_real_source_change_detected_without_modifying_original(ctx):
    from risk_agent.intervention.model_backed_schema import InputContractViolation
    original=ctx.bindings[0].checkpoint.checkpoint_path/'runtime/tool_history.json'
    digest=hashlib.sha256(original.read_bytes()).hexdigest()
    local=local_binding(ctx.tmp/'copied',ctx.bindings[0]);ctx.bindings=[local,*ctx.bindings[1:]]
    (local.checkpoint.checkpoint_path/'runtime/tool_history.json').write_text('[]')
    with pytest.raises(InputContractViolation):approval(ctx)
    assert hashlib.sha256(original.read_bytes()).hexdigest()==digest


def test_worker0_B0_stays_one_GET_separately_approved(ctx,monkeypatch):
    from risk_agent.intervention.b0_operator_admission import open_b0_user_session,consume_b0_send_permit
    monkeypatch.setattr(user,'require_clean_worktree',lambda root:None)
    b=ctx.bindings[1]
    e=user.make_user_envelope(root=ROOT,binding=b,settings=ctx.settings,scope='GATE_B0_MODELS_PREFLIGHT',approval_reference='OFFLINE_WORKER0_B0')
    s=open_b0_user_session(root=ROOT,binding=b,settings=ctx.settings,envelope=e,approval_reference='OFFLINE_WORKER0_B0')
    consume_b0_send_permit(s)
    with pytest.raises(LiveAdmissionDenied):consume_b0_send_permit(s)
    assert s.authorization.maximum_model_requests==0 and s.authorization.worker_id=='worker-0'


def test_collector_both_workers_still_require_real_container_before_reading_state(ctx,monkeypatch):
    import runpy
    collector=runpy.run_path(str(ROOT/'scripts/collect_worker1_identity.py'))
    monkeypatch.setattr(collector['socket'],'gethostname',lambda:'offline_wrong_container')
    for worker in ('worker-0','worker-1'):
        path=collector['ownership_path'](worker)
        assert path.endswith('/'+worker+'.json')
        with pytest.raises(RuntimeError,match='wrong_remote_container_or_user'):
            collector['collect'](path,worker_id=worker)
    with pytest.raises(ValueError):collector['ownership_path']('worker-2')
