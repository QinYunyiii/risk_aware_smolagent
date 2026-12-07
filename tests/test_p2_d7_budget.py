from types import SimpleNamespace
from dataclasses import replace
import json
import pytest
from risk_agent.collection.d7_budget import PhaseBudget,SOURCE_CAPS,CONTINUE_RESERVE,TOTAL
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from test_p2_d7_gate import setup,no_network,ROOT


def session(**changes):
    s=SimpleNamespace(model_requests=0,prompt_tokens=0,completion_tokens=0,started=0,clock=lambda:0,check=lambda:None,_d7_pending={})
    for k,v in changes.items():setattr(s,k,v)
    return s


def test_phase_caps_sum_to_original_budget():
    assert {k:SOURCE_CAPS[k]+CONTINUE_RESERVE[k] for k in TOTAL}==TOTAL

@pytest.mark.parametrize('key,value',[('model_requests',2),('prompt_tokens',9217)])
def test_continue_reserve_cannot_be_spent_by_source(key,value):
    s=session(**{key:value});p=PhaseBudget(s)
    with pytest.raises(LiveAdmissionDenied):p.enter_continue()
    assert p.phase=='source'


def test_exact_reserve_boundary_is_accepted_without_reset():
    s=session(model_requests=1,prompt_tokens=8192,completion_tokens=1024,clock=lambda:180)
    p=PhaseBudget(s,source_tools=2);before=vars(s).copy()
    handoff=p.enter_continue()
    assert handoff['continue_remaining']==CONTINUE_RESERVE
    assert vars(s)==before and p.phase=='reference_continue'
    with pytest.raises(LiveAdmissionDenied):p.enter_continue()

@pytest.mark.parametrize('resource',['tools','time','requests','tokens'])
def test_source_phase_limits_block_before_spending_continue_reserve(resource):
    s=session();p=PhaseBudget(s)
    if resource=='tools':
        with pytest.raises(LiveAdmissionDenied):p.source_tool_batch(3)
        assert p.source_tools==0
    else:
        if resource=='time':s.clock=lambda:180
        if resource=='requests':s.model_requests=1
        if resource=='tokens':s.prompt_tokens=1
        with pytest.raises(LiveAdmissionDenied):p.reserve_send()


def test_pending_provider_reservation_cannot_start_continue():
    p=PhaseBudget(session(_d7_pending={1:object()}))
    with pytest.raises(LiveAdmissionDenied,match='UNSETTLED'):p.enter_continue()


def test_actual_authorization_counter_is_shared_through_handoff(tmp_path):
    c,b,f=setup(tmp_path)
    binding,s=b.open_task(b.bindings[0].case.task.task_id)
    ticket=s.reserve_request(prompt=8192,completion=1024,timeout=1,model=True)
    with pytest.raises(LiveAdmissionDenied,match='UNSETTLED'):
        b.enter_continue(binding,s,binding.checkpoint_ids[0])
    s.settle(ticket,prompt=100,completion=10,elapsed=0)
    before=(s.model_requests,s.prompt_tokens,s.completion_tokens,s.started)
    b.enter_continue(binding,s,binding.checkpoint_ids[0])
    assert before==(s.model_requests,s.prompt_tokens,s.completion_tokens,s.started)
    assert b.active['session'] is s
    for i in range(9):
        t=s.reserve_request(prompt=1,completion=1,timeout=1,model=True)
        s.settle(t,prompt=1,completion=1,elapsed=0)
    assert s.model_requests==10
    with pytest.raises(LiveAdmissionDenied):s.reserve_request(prompt=1,completion=1,timeout=1,model=True)

@pytest.mark.parametrize('change',['task','worker','checkpoint','phase','contract','joint','candidate_list','offline'])
def test_single_scope_cannot_expand(tmp_path,change):
    c,b,f=setup(tmp_path);binding,s=b.open_task(b.bindings[0].case.task.task_id)
    if change=='task':
        with pytest.raises(LiveAdmissionDenied):b.open_task('iexp_file_manifest_report_crosscheck_001')
        return
    if change=='checkpoint':
        with pytest.raises(LiveAdmissionDenied):b.enter_continue(binding,s,'cp_'+'0'*40)
        return
    if change=='worker':b.bindings[0]=replace(binding,case=replace(binding.case,worker_id='worker-1'))
    if change=='phase':b.active['budget'].phase='reference_continue'
    if change=='contract':b.contract=replace(b.contract,schema_json='{"type":"string"}')
    if change=='joint':s.maximum_total_tokens=50001
    if change=='candidate_list':b.bindings.append(binding)
    if change=='offline':b.offline=False
    with pytest.raises(LiveAdmissionDenied):b.assert_adapter(binding,s,'source')
    assert not f.calls


def test_nonce_run_and_parent_cannot_be_replayed(tmp_path):
    from risk_agent.collection.d7_admission import open_offline_session
    c,b,f=setup(tmp_path)
    with pytest.raises(LiveAdmissionDenied):
        open_offline_session(root=ROOT,output=tmp_path/'again',run_id=b.run_id,
            task_id=b.bindings[0].case.task.task_id,ledger=b.ledger)


def test_total_deadline_is_not_restarted_for_continue(tmp_path):
    c,b,f=setup(tmp_path);binding,s=b.open_task(b.bindings[0].case.task.task_id)
    ticket=s.reserve_request(prompt=1,completion=1,timeout=1,model=True)
    s.settle(ticket,prompt=1,completion=1,elapsed=0)
    b.enter_continue(binding,s,binding.checkpoint_ids[0])
    s.clock=lambda:s.started+900
    with pytest.raises(LiveAdmissionDenied):s.check()


def test_default_cli_and_unauthorized_live_do_not_open_connections(monkeypatch,capsys):
    import runpy,sys
    scope=runpy.run_path(str(ROOT/'scripts/run_p2_d7_single_positive.py'))
    monkeypatch.setattr(sys,'argv',['run_p2_d7_single_positive.py'])
    scope['main']();result=json.loads(capsys.readouterr().out)
    assert result['status']=='AWAITING_STAGE3_APPROVAL' and result['experimental_network_operations']==0
    assert result['source_caps']==SOURCE_CAPS and result['continue_minimum_reserve']==CONTINUE_RESERVE
    monkeypatch.setattr(sys,'argv',['run_p2_d7_single_positive.py','--mode','live'])
    with pytest.raises(SystemExit) as exc:scope['main']()
    assert exc.value.code==2

@pytest.mark.parametrize('field',['model_requests','prompt_tokens','completion_tokens','started'])
def test_restoring_cannot_reset_authoritative_session_counters(tmp_path,field):
    c,b,f=setup(tmp_path);binding,s=b.open_task(b.bindings[0].case.task.task_id)
    t=s.reserve_request(prompt=100,completion=10,timeout=1,model=True)
    s.settle(t,prompt=100,completion=10,elapsed=0)
    setattr(s,field,0 if field!='started' else s.started+1)
    with pytest.raises(LiveAdmissionDenied,match='ledger_reset'):b.check()
    assert b.failed and not f.calls


def test_tool_counter_reset_and_unknown_tool_batch_cannot_handoff():
    p=PhaseBudget(session(model_requests=1))
    p.source_tool_batch(1,runtime_before=0)
    with pytest.raises(LiveAdmissionDenied,match='UNSETTLED_TOOL'):p.enter_continue()
    p.settle_tools(1);p.enter_continue()
    with pytest.raises(LiveAdmissionDenied,match='RESET'):p.source_tool_batch(1,runtime_before=0)


def test_forward_mapping_is_checked_without_connecting():
    from risk_agent.collection.d7_connection import validate_forward_args
    argv=['ssh','-F','/dev/null','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','PasswordAuthentication=no','-L','127.0.0.1:8000:127.0.0.1:8000','remote']
    validate_forward_args(argv)
    with pytest.raises(LiveAdmissionDenied):validate_forward_args([a.replace(':8000',':8001') for a in argv])
    with pytest.raises(LiveAdmissionDenied):validate_forward_args([*argv,'-D','8080'])
