from collections import Counter
from dataclasses import replace
import csv
from io import StringIO
from itertools import product
from pathlib import Path

import pytest

from risk_agent.benchmark.schema import DataSplit
from risk_agent.collection.answer_contracts import validate_answer
from risk_agent_epr.integration.d19_view import view
from risk_agent_epr.integration.proposal import public_tools
from risk_agent_epr.live.d19_tasks import T1, T2, F1, F2, schedule, instance, index
from risk_agent_epr.live.d19_routes import simulate
from risk_agent_epr.live.pilot import instance as historical
from risk_agent_epr.live.contracts import D18

ROOT = Path(__file__).resolve().parents[1]


def test_assignment_and_nonoverlap():
    assert index() == index()
    assert Counter(r.arms for r in schedule()) == {"ABC":16, "CDE":8}
    for key in ("ABC","CDE"):
        rows = [r for r in schedule() if r.arms == key]
        assert {size:sum(r.size == size for r in rows) for size in (12,16)} == {12:len(rows)//2,16:len(rows)//2}
        assert Counter((r.template,r.fault,r.position) for r in rows) == {
            k:len(rows)//8 for k in product((T1,T2),(F1,F2),(1,2))}
    old = [historical(ROOT,i,protocol=D18)[0] for i in range(1,25)]
    for i in range(1,25):
        task = instance(i)[0]
        assert all(task.template_id != t.template_id and task.task_id != t.task_id and
                   task.prompt != t.prompt and task.files[0].content != t.files[0].content for t in old)


@pytest.mark.parametrize("i", range(1,25))
def test_instance(i):
    task, contract, fault = instance(i)
    record = schedule()[i-1]
    rows = list(csv.DictReader(StringIO(task.files[0].content)))
    assert len(rows) == record.size and len({tuple(r.items()) for r in rows}) == record.size-1
    assert task.split is DataSplit.TRAIN and fault["call_indices"] == [record.position]
    assert task.template_id == record.template and fault["fault_type"] == record.fault
    assert validate_answer(task.expected["result"], contract.schema).valid
    assert not validate_answer({"a": True},contract.schema).valid
    assert not validate_answer("{}",contract.schema).valid
    tools = public_tools(contract)
    public = view(contract.public_task, tools, "fixture")
    assert len(public.obligations) == 4
    assert [len(o.required_scope) for o in public.obligations if o.group_by] == (
        [3] if record.template == T1 else [1,2])
    assert record.fault not in task.prompt and "filter_records" not in task.prompt
    with pytest.raises(ValueError):
        view(replace(contract.public_task,prompt=task.prompt+" unexpected"),tools,"fixture")


@pytest.mark.parametrize("i", range(1,25))
def test_orders_and_loss(i, tmp_path):
    results = simulate(i, tmp_path/"workspace")
    spec = schedule()[i-1]
    assert len(results) == (12 if spec.template == T1 else 6)
    for r in results:
        assert r["verified_complete_route"] and r["slot"] == i
        if r["path_first"]:
            assert not r["would_qualify"]
        elif spec.position == 2 and r["sequence"][1] == "sum":
            assert r["reason"] == "TARGET_NOT_REACHED" and not r["triggered"]
        else:
            assert r["triggered"] and r["would_qualify"]


@pytest.mark.parametrize("slot", [0,-1,25,True,1.2,"1"])
def test_bad_slots(slot):
    with pytest.raises(ValueError):
        instance(slot)
