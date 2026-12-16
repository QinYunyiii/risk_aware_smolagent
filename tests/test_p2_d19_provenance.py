from dataclasses import replace
from types import SimpleNamespace

import pytest

from risk_agent_epr.integration.d19_provenance import EventLedger, Policy, Updater, admission, project
from risk_agent_epr.integration.d19_view import view
from risk_agent_epr.integration.proposal import public_tools
from risk_agent_epr.ledger import EvidenceLedger, filter_rows
from risk_agent_epr.live.d19_tasks import instance, T2, schedule
from risk_agent_epr.models import Budget, CandidatePlan, PlanStep, Predicate, PublicEvent, canonical

SLOT = next(s.slot for s in schedule() if s.template == T2)
TASK, CONTRACT, _ = instance(SLOT)
VIEW = view(CONTRACT.public_task, public_tools(CONTRACT), "cp")
ROWS = [{"group":"a","region":"north","value":"1","units":"4"}]*2
A, B = "data/a.csv", "data/b.csv"
REGION, UNITS = (o.required_scope[0] for o in VIEW.obligations[:2])
READ = PlanStep("S1","read_csv",source=A,expected_output_type="array")
FRAME = Budget.create("budget", dict(joint_tokens=20000,model_requests=2,tool_attempts=5,agent_steps=7,wall_seconds=100),
                      dict(joint_tokens=0,model_requests=0,tool_attempts=0,agent_steps=0,wall_seconds=0))


def select(step, parent, predicate=REGION):
    return PlanStep(step,"filter_records",depends_on=(parent,),predicates=(predicate,),expected_output_type="array")


def metric(step,parent,kind):
    return PlanStep(step,"aggregate_records",depends_on=(parent,),metric_semantics=kind,
                    column="value",group_by="group",expected_output_type="object")


def proposal(*steps, keep=()):
    return CandidatePlan("p","cp",VIEW.view_hash,keep,tuple(o.obligation_id for o in VIEW.obligations),
        steps,"budget",FRAME.consumed_json,canonical(dict(model_requests=0,joint_tokens=0,tool_attempts=len(steps),
                                                         agent_steps=len(steps),wall_seconds=len(steps))))


def prefix(arm="D", *, rows=ROWS, version=None, other=False, filtered=False):
    base = EvidenceLedger(VIEW, checkpoint_id="cp")
    base.append(PublicEvent.create("read",1,1,"read_csv",dict(path=A),rows,file_version=version))
    if other:
        base.append(PublicEvent.create("another",2,2,"read_csv",dict(path=B),rows,file_version=version))
    if filtered:
        base.append(PublicEvent.create("filter",2,2,"filter_records",dict(records=rows,column="region",
                    operator="eq",value="north"),rows,file_version=version))
    return EventLedger.begin(base,Policy(arm,"branch"))


def observe(ledger,step,output,bindings=None,version=None):
    args = ledger.bind(step,bindings or {})
    n = len(ledger.events)+1
    return ledger.append(PublicEvent.create("call"+str(n),n,n,step.operation,args,output,file_version=version,
                                          source_ref="epr_execution:"+step.step_id))


@pytest.mark.parametrize("arm", ["C","D","E","F"])
@pytest.mark.parametrize("rows", [ROWS, [], ROWS[:1]])
@pytest.mark.parametrize("other", [False,True])
def test_same_value_fresh_producer(arm,rows,other):
    ledger = prefix(arm,rows=rows,other=other)
    if arm in ("D","F"):
        with pytest.raises(PermissionError):
            ledger.bind(select("S1","E0001"),{})
    else:
        assert ledger.authorize("E0001").owner == A
    read = observe(ledger,READ,rows)
    new = observe(ledger,select("S2","S1"),rows,{"S1":read.evidence_id})
    assert new.transformation_lineage == (read.evidence_id,) and new.data_owner == A
    assert ledger.authorize(new.evidence_id).origin == "new"
    assert ledger.audit[0]["recomputation"] and ledger.audit[-1]["new_step_transfer"]
    assert not any(e["history_payload"] for e in ledger.audit)


@pytest.mark.parametrize("field", ["branch","arm","event_id","event_hash","revision","step","checkpoint","owner",
                                   "origin","production_step","sequence","version","evidence_id","evidence_hash"])
def test_identity_cannot_be_replaced(field):
    ledger = prefix("C")
    ledger.producers["E0001"] = replace(ledger.producers["E0001"],**{field:"forged"})
    with pytest.raises(PermissionError):
        ledger.authorize("E0001")


@pytest.mark.parametrize("ref", ["C1","E0001","S1","S9","source","E0002","e0001"])
def test_alias_and_compression(ref):
    ledger = prefix()
    observe(ledger,READ,ROWS)
    with pytest.raises(PermissionError):
        ledger.bind(select("S2",ref),{ref:"E0001"})


def test_no_hash_fallback():
    ledger = prefix()
    with pytest.raises(PermissionError):
        ledger.resolve_records(ROWS)
    observe(ledger,READ,ROWS)
    ledger.bind(select("S2","S1"), {"S1":"E0002"})
    with pytest.raises(PermissionError):
        ledger.resolve_records(ROWS[:1])


def test_path_verification_distinct_from_dataflow():
    ledger = prefix()
    step = PlanStep("S1","filter_data",source=A,predicates=(REGION,),expected_output_type="array")
    new = observe(ledger,step,ROWS)
    assert new.transformation_lineage == ("E0001",)
    assert ledger.audit[0]["verification_only"][0]["origin"] == "history"
    assert ledger.audit[0]["parent"] is None and ledger.audit[0]["path_acquisition"]
    assert ledger.authorize("E0002").origin == "new"


@pytest.mark.parametrize("version,expected", [("v1","CONFLICTED"),("v2","INVALIDATED")])
def test_version_change(version,expected):
    ledger = prefix("C",version="v1",filtered=True)
    observe(ledger,READ,ROWS[:1],version=version)
    assert all(ledger.current[e].status == expected for e in ("E0001","E0002"))
    with pytest.raises(PermissionError):
        ledger.authorize("E0002")


def test_cross_branch_and_transitive():
    a = prefix("C")
    observe(a,select("S1","E0001"),ROWS)
    assert a.audit[-1]["history_payload"]
    a.policy = Policy("C","another")
    with pytest.raises(PermissionError):
        a.authorize("E0002")
    b = prefix()
    observe(b,READ,ROWS)
    observe(b,select("S2","S1"),ROWS,{"S1":"E0002"})
    b.edges["E0003"] = ("E0001",)
    with pytest.raises(PermissionError):
        b.authorize("E0003")


@pytest.mark.parametrize("arm", ["C","D","E","F"])
def test_credit_and_residual_policy(arm):
    ledger = prefix(arm,filtered=True)
    updater = Updater(ledger)
    reuse = arm in ("C","E")
    assert (updater.obligations.history[-1]["obligations"][0]["status"] == "PUBLICLY_SUPPORTED") == reuse
    steps = (select("S1","E0002",UNITS),metric("S2","E0002","sum"),metric("S3","S1","row_count"))
    proposed = proposal(*steps,keep=("E0002",))
    assert (admission(VIEW,ledger,proposed,FRAME,at_step=2).decision == "ACCEPT") == reuse
    full = proposal(READ,select("S2","S1"),select("S3","S2",UNITS),metric("S4","S2","sum"),metric("S5","S3","row_count"))
    assert admission(VIEW,ledger,full,FRAME,at_step=2).decision == "ACCEPT"
    observe(ledger,READ,ROWS)
    observe(ledger,full.steps[1],ROWS,{"S1":"E0003"})
    projected, frame = project(full, full.steps[2:], {"S1":"E0003","S2":"E0004"}, updater, SimpleNamespace(frame=lambda:FRAME))
    assert ("E0002" in projected.preserved_evidence_ids) == reuse
    assert "E0004" in projected.preserved_evidence_ids
    assert admission(VIEW,ledger,projected,frame,at_step=4).decision == "ACCEPT"


@pytest.mark.parametrize("problem", ["scope","repeat","missing","duplicate","future","wrong_source","compressed"])
def test_broken_graph(problem):
    ledger = prefix("C")
    steps = [select("S1","E0001"),select("S2","S1",UNITS),metric("S3","S1","sum"),metric("S4","S2","row_count")]
    if problem == "scope":
        steps[2] = metric("S3","S2","sum")
    if problem == "repeat":
        steps.append(select("S5","S2"))
    if problem == "missing":
        steps.pop()
    if problem == "duplicate":
        steps.append(metric("S5","S1","sum"))
    if problem == "future":
        steps[0] = select("S1","S3")
    if problem == "wrong_source":
        steps.append(replace(READ,step_id="S5",source=B))
    if problem == "compressed":
        steps[0] = select("S1","C1")
    assert admission(VIEW,ledger,proposal(*steps),FRAME,at_step=1).decision != "ACCEPT"
