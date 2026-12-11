"""Synthetic failure injection and lossless public projection. No live authorization."""
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from smolagents.memory import ActionStep

from risk_agent_epr.integration import branch, executor
from risk_agent_epr.integration.budget import BranchBudget
from risk_agent_epr.integration.context import compact_projection, expand_projection
from risk_agent_epr.integration.context_budget import load_pinned_meter
from risk_agent_epr.integration.c4_replay import meter_from_profile
from risk_agent_epr.integration.fixtures import epr_client
from risk_agent_epr.integration.recorder import CandidateAuditFailure, CandidateFailure
from risk_agent_epr.ledger import EvidenceLedger, ObligationLedger
from risk_agent_epr.fixtures import make_view
from risk_agent_epr.models import PublicEvent, canonical, digest
from risk_agent.intervention.production_adapter import ResourceLease
from test_p2_d10c_epr_integration import source, no_network

ROOT = Path(__file__).resolve().parents[1]


def complex_ledger():
    ledger = EvidenceLedger(make_view("dual"),checkpoint_id="complex-fixture")
    rows = [dict(region="north",value="100",meta={"result_ref":"literal"},flag=True,optional=None),
            dict(region="north",value="1",meta={"records_ref":[1,"1",False]},flag=False,optional="null"),
            dict(region="south",value="100",meta={},flag=True,optional=None)]
    def append(tool,args,result,version=None,error=False):
        number = len(ledger.events)+1
        ledger.append(PublicEvent.create("call"+str(number),number,number,tool,args,result,
            file_version=version,error=error,source_ref="fixture:observation:"+str(number)))
    append("read_csv",{"path":"data/a.csv"},rows,"a-v1")
    append("filter_records",dict(records=rows,column="region",operator="eq",value="north"),rows[:2])
    append("filter_records",dict(records=rows[:2],column="value",operator="gte",value="10"),rows[:1])
    append("aggregate_records",dict(records=rows[:1],group_by="region",value_column="value",operation="sum"),{"north":100.0})
    append("read_csv",{"path":"data/b.csv"},rows,"b-v1")
    append("filter_records",dict(records=rows,column="region",operator="eq",value="north"),rows[:2])
    changed = copy.deepcopy(rows);changed[0]["value"]="101"
    append("read_csv",{"path":"data/b.csv"},changed,"b-v1")
    append("read_csv",{"path":"data/a.csv"},changed,"a-v2")
    append("read_csv",{"path":"data/c.csv"},rows[:1],"c-v1",error=True)
    return ledger


def project(ledger):
    body = dict(public_task={"prompt":ledger.view.public_goal},public_view=ledger.view.summary(),
        evidence=ledger.export(),obligations=list(ObligationLedger(ledger.view).update(ledger)),
        budget={"remaining":{}},visible_errors=["partial rows returned with error"],source_prefix_hash="prefix")
    return compact_projection(body,ledger,[])


def test_complex_evidence_values_sources_revisions_and_dependencies_roundtrip():
    ledger = complex_ledger();before=digest(ledger.export());compact=project(ledger);expanded=expand_projection(compact)
    assert before == digest(ledger.export())
    expected = [dict(call_id=e.event_id,source_ref=e.source_ref,source_hash=e.source_hash,step=e.step,
        sequence=e.sequence,tool=e.tool,arguments=e.arguments,error=e.error,file_version=e.file_version,result=e.result)
        for e in ledger.events]
    assert canonical(expanded["operations"]) == canonical(expected)
    assert canonical(expanded["evidence"]["current"]) == canonical([{**e.summary(),"payload":e.payload} for e in ledger.current.values()])
    assert any("result_ref" in e for e in compact["operations"])
    assert sum("records_ref" in e for e in compact["operations"]) >= 3
    assert expanded["operations"][0]["result"] == expanded["operations"][4]["result"]
    assert ledger.current["E0001"].data_owner != ledger.current["E0005"].data_owner
    statuses={e.status for e in ledger.current.values()}
    assert {"INVALIDATED","CONFLICTED","ERROR_ONLY"} <= statuses
    assert ledger.current["E0004"].transformation_lineage == ("E0003",)
    assert ledger.current["E0003"].transformation_lineage == ("E0002",)
    assert ledger.current["E0002"].transformation_lineage == ("E0001",)
    assert expanded["operations"][-1]["error"] and expanded["operations"][-1]["result"]
    assert expanded["operations"][0]["result"][0]["meta"] == {"result_ref":"literal"}
    assert compact["obligations"] == expanded["obligations"]


@pytest.mark.parametrize("corruption",["dangling","cycle","records_hash","result_hash","evidence_hash","duplicate_event","ambiguous_result"])
def test_projection_ref_corruption_fails(corruption):
    value=project(complex_ledger())
    if corruption in ("dangling","cycle"):
        operation=next(e for e in value["operations"] if "result_ref" in e)
        operation["result_ref"]="missing" if corruption=="dangling" else operation["call_id"]
    elif corruption=="records_hash":
        next(e for e in value["operations"] if "records_ref" in e)["records_hash"]="0"*64
    elif corruption=="result_hash":value["operations"][0]["result_hash"]="0"*64
    elif corruption=="evidence_hash":value["evidence"]["current"][0]["payload_sha256"]="0"*64
    elif corruption=="duplicate_event":value["operations"][1]["call_id"]=value["operations"][0]["call_id"]
    else:value["operations"][0]["result_ref"]=value["operations"][0]["call_id"]
    with pytest.raises(ValueError):expand_projection(value)


@pytest.mark.parametrize("fault",["budget","lease","inventory_before","inventory_after","snapshot","result","combined"])
def test_primary_survives_branch_finalization(tmp_path,source,monkeypatch,fault):
    primary_seen=False
    def primary(*args,**kwargs):
        nonlocal primary_seen
        primary_seen=True
        raise CandidateFailure("TRUNCATED_OUTPUT","PRIMARY_truncation")
    monkeypatch.setattr(branch.PlanGenerator,"generate",primary)
    def fail(label):
        def broken(*args,**kwargs):raise OSError(label)
        return broken
    if fault in ("budget","combined"):monkeypatch.setattr(BranchBudget,"receipt",fail("budget-error"))
    if fault in ("lease","combined"):monkeypatch.setattr(ResourceLease,"receipt",fail("lease-error"))
    inventory=branch.checkpoint_inventory
    calls=0
    def checked(path):
        nonlocal calls
        calls+=1
        if (fault=="inventory_before" and calls==1) or (fault in ("inventory_after","combined") and calls>1):
            raise OSError("inventory-error")
        return inventory(path)
    monkeypatch.setattr(branch,"checkpoint_inventory",checked)
    capture=branch.AgentStateAdapter.capture
    def snapshot(agent):
        if primary_seen and fault in ("snapshot","combined"):raise OSError("snapshot-error")
        return capture(agent)
    monkeypatch.setattr(branch.AgentStateAdapter,"capture",snapshot)
    write=branch.write_json
    def persisted(path,value):
        if path.name=="result.json" and fault in ("result","combined"):raise OSError("result-error")
        return write(path,value)
    monkeypatch.setattr(branch,"write_json",persisted)
    client=epr_client()
    if fault in ("result","combined"):
        with pytest.raises(CandidateAuditFailure) as caught:
            branch.run_epr(root=ROOT,directory=tmp_path/"branch",checkpoint=source[0],contract=source[1],client=client)
        failure=caught.value
        assert failure.primary["message"]=="PRIMARY_truncation" and failure.__cause__.status=="TRUNCATED_OUTPUT"
        phases={e['phase'] for e in failure.audit_errors}
        assert "persist:result.json" in phases
        if fault=="combined":assert {"budget.receipt","lease.receipt","checkpoint_inventory","persist:final_agent_state.json"} <= phases
    else:
        result=branch.run_epr(root=ROOT,directory=tmp_path/"branch",checkpoint=source[0],contract=source[1],client=client)
        assert result["status"]=="INFRASTRUCTURE_CENSORING" and result["y"] is None
        assert result["primary_exception"]["message"] == ("inventory-error" if fault=="inventory_before" else "PRIMARY_truncation")
        if fault!="inventory_before":assert result["secondary_errors"]
        assert (tmp_path/"branch/result.json").is_file()
    assert client.client.closed


@pytest.mark.parametrize("target",["controlled","final"])
@pytest.mark.parametrize("primary_failure",[False,True])
def test_execution_and_stream_and_finalize_failures_are_preserved(tmp_path,source,monkeypatch,target,primary_failure):
    def inject(state):
        process=state.agent.process_tool_calls;finish=state.agent._finalize_step
        class Stream:
            def __init__(self,original):self.original=original
            def __iter__(self):return self
            def __next__(self):
                try:
                    return next(self.original)
                except StopIteration:
                    if primary_failure:
                        raise ValueError("PRIMARY_execution")
                    raise
            def close(self):
                self.original.close()
                raise OSError("secondary-stream-close")
        def dispatch(message,step):
            final=message.tool_calls[0].function.name=="final_answer"
            return Stream(process(message,step)) if final==(target=="final") else process(message,step)
        def finalized(step):
            final=step.model_output_message.tool_calls[0].function.name=="final_answer"
            if final==(target=="final"):raise RuntimeError("secondary-finalize")
            finish(step)
        state.agent.process_tool_calls=dispatch;state.agent._finalize_step=finalized
    def forbidden(*args):raise AssertionError("verifier_after_finalization_failure")
    monkeypatch.setattr(branch.ExpansionVerifier,"verify",forbidden)
    result=branch.run_epr(root=ROOT,directory=tmp_path/"branch",checkpoint=source[0],contract=source[1],client=epr_client(),runtime_hook=inject)
    assert result['status']=='INFRASTRUCTURE_CENSORING' and result['y'] is None
    messages=[e['message'] for e in result['secondary_errors']]
    assert 'secondary-stream-close' in messages and 'secondary-finalize' in messages
    if primary_failure:assert result['primary_exception']['message']=='PRIMARY_execution'
    assert result['final_answer_requests']==int(target=='final')


@pytest.mark.parametrize("fault",["close","finalize","snapshot","append","close_and_snapshot","all"])
def test_action_finalizers_continue_independently(monkeypatch,fault):
    memory=[];runtime=NS();step=NS()
    def operation(label):
        def run(*args):
            active=(fault==label or fault=="all" or (fault=="close_and_snapshot" and label in ("close","snapshot")))
            if active:raise OSError(label)
            return NS(payload={"memory":{"steps":[]}})
        return run
    class Steps(list):
        def append(self,step):
            operation("append")();super().append(step)
    agent=NS(_finalize_step=operation("finalize"),memory=NS(steps=Steps()))
    monkeypatch.setattr(executor.AgentStateAdapter,"capture",operation("snapshot"))
    failure=CandidateAuditFailure(ValueError("PRIMARY"))
    with pytest.raises(CandidateAuditFailure) as caught:
        executor.finalize_action(agent,runtime,step,NS(close=operation("close")),failure,"fixture")
    assert caught.value.primary['message']=='PRIMARY'
    assert failure.operations['fixture.stream.close'] in ('failed','succeeded')
    assert failure.operations['fixture._finalize_step'] in ('failed','succeeded')
    assert failure.operations['fixture.memory.append'] in ('failed','succeeded')
    if fault in ('finalize','append','all'):assert failure.operations['fixture.snapshot']=='unavailable'


@pytest.mark.parametrize("mutation",["success","missing","duplicate","wrong_number","wrong_tool","not_final"])
def test_final_request_actionstep_identity(tmp_path,source,mutation):
    result=branch.run_epr(root=ROOT,directory=tmp_path/'branch',checkpoint=source[0],contract=source[1],client=epr_client())
    state=result['_retained'];budget=state.budget
    assert result['status']=='VERIFIED'
    final=next(s for s in state.agent.memory.steps if isinstance(s,ActionStep) and s.is_final_answer)
    event=next(r for r in budget.steps if r['role']=='final')
    assert final.step_number==event['number'] and budget.final_dispatch_completed
    if mutation=='missing':state.agent.memory.steps.remove(final)
    elif mutation=='duplicate':state.agent.memory.steps.append(copy.deepcopy(final))
    elif mutation=='wrong_number':final.step_number+=1
    elif mutation=='wrong_tool':final.tool_calls[0].name='read_csv'
    elif mutation=='not_final':final.is_final_answer=False
    assert budget.steps_verified() == (mutation=='success')


def test_self_supplied_profile_sha_cannot_establish_worker_identity(tmp_path):
    profile=tmp_path/'profile.json';profile.write_text('{}')
    with pytest.raises(ValueError,match='C4_tokenizer_identity_not_recorded'):
        meter_from_profile(ROOT,tmp_path,profile,hashlib.sha256(profile.read_bytes()).hexdigest())


@pytest.mark.parametrize("fault",["transformers","tokenizers","jinja2","content_format","template_hash","request_count","one_request_count","nonflat_ids","boolean_ids","success"])
def test_pinned_renderer_identity_and_all_twelve_counts(tmp_path,monkeypatch,fault):
    import sys
    import importlib.metadata
    from risk_agent_epr.integration import c4_replay
    template='synthetic template'
    files={'tokenizer.json':'{}','tokenizer_config.json':json.dumps({'chat_template':template})}
    for name,text in files.items():(tmp_path/name).write_text(text)
    expected=dict(worker_id='worker-0',model_id='Qwen/Qwen3-8B',worker_process_identity_sha256='fixture',
        files={name:hashlib.sha256(text.encode()).hexdigest() for name,text in files.items()},
        versions={name:'synthetic-v1' for name in ('transformers','tokenizers','jinja2')},content_format='string',
        chat_template_source='tokenizer_config.json#chat_template',chat_template_sha256=hashlib.sha256(template.encode()).hexdigest())
    monkeypatch.setattr(c4_replay,'historical_tokenizer_identity',lambda _:expected)
    monkeypatch.setattr(importlib.metadata,'version',lambda name:'synthetic-v2' if name==fault else 'synthetic-v1')
    def apply(messages,**kwargs):
        assert kwargs['return_dict'] is False
        n=int(messages[0]['content'])
        if fault=='nonflat_ids':return {'input_ids':[0]*n}
        if fault=='boolean_ids':return [False]*n
        return [0]*(n+int(fault=='one_request_count' and n==7232))
    tokenizer=NS(apply_chat_template=apply)
    monkeypatch.setitem(sys.modules,'transformers',NS(AutoTokenizer=NS(from_pretrained=lambda *a,**kw:tokenizer)))
    profile=copy.deepcopy(expected)
    if fault=='content_format':profile['content_format']='unverified'
    if fault=='template_hash':profile['chat_template_sha256']='0'*64
    numbers=[2581,7232,*range(10,20)]
    calibration=[(dict(messages=[dict(role='user',content=str(n))],tools=[],tool_choice='required',
                      model='SYNTHETIC_RENDERER',max_tokens=1024,chat_template_kwargs={'enable_thinking':False}),n) for n in numbers]
    if fault=='request_count':calibration.pop()
    if fault=='success':
        meter=load_pinned_meter(tmp_path,profile,calibration,historical_evidence_root=ROOT)
        assert meter.historical_identity_verified and meter.calibration_verified
    else:
        with pytest.raises(ValueError):load_pinned_meter(tmp_path,profile,calibration,historical_evidence_root=ROOT)
