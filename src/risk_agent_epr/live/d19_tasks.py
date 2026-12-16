"""Private Train instance construction and fixed, pre-outcome assignment."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from itertools import product
import random

from risk_agent.benchmark.intervention_expansion_generator import _aggregate, _csv, _ref, _step
from risk_agent.benchmark.schema import DataSplit, Domain, FileFixture, TaskSpec
from risk_agent.collection.answer_contracts import BoundAnswerContract, PublicAnswerTask
from risk_agent_epr.models import canonical, digest
from .d15 import F1, F2, configuration

T1 = "epr19_data_three_filter_group_sum"
T2 = "epr19_data_shared_prefix_dual_scope"
DATA_SEED, ORDER_SEED = 20261219, 20261220
PRIMARY = "data/a.csv"


@dataclass(frozen=True)
class Assignment:
    slot: int
    template: str
    fault: str
    position: int
    size: int
    arms: str
    seed: int


def schedule() -> tuple[Assignment, ...]:
    cells = list(product((T1, T2), (F1, F2), (1, 2)))
    system = [(t, f, p, size, "ABC") for t, f, p in cells for size in (12, 16)]
    mechanism = [(t, f, p, (12, 16)[(int(t == T1)+int(f == F2)+p)%2], "CDE") for t, f, p in cells]
    rng = random.Random(ORDER_SEED)
    rng.shuffle(system)
    rng.shuffle(mechanism)
    # Stagger both cohorts so a stopped suffix is observable in each.
    ordered = [item for i, m in enumerate(mechanism) for item in (*system[2*i:2*i+2], m)]
    return tuple(Assignment(i, *row, DATA_SEED*100+i) for i,row in enumerate(ordered, 1))


def instance(slot: int):
    if type(slot) is not int or not 1 <= slot <= 24:
        raise ValueError("unregistered D19 slot")
    spec = schedule()[slot-1]
    rng = random.Random(spec.seed)
    value, units = rng.randint(10000, 99999), rng.randint(100, 999)
    # Equal qualifying duplicates, near ties and independent one-predicate distractors.
    patterns = [
        ("alpha", "north", 0, 0), ("alpha", "north", 0, 0),
        ("beta", "north", 1, 2), ("gamma", "north", 3, 1),
        ("alpha", "north", -1, 1), ("beta", "north", 1, -1),
        ("gamma", "north", -2, -1), ("alpha", "south", 0, 0),
        ("beta", "south", 2, 0), ("gamma", "south", -1, 2),
        ("alpha", "south", -1, -2), ("beta", "south", 1, -1),
        ("gamma", "north", 9, -2), ("beta", "north", -3, 2),
        ("gamma", "south", 3, 0), ("alpha", "south", 1, -1),
    ]
    rows = [dict(group=g, region=r, value=value+v, units=units+u) for g,r,v,u in patterns[:spec.size]]
    rng.shuffle(rows)
    other = [dict(r, value=r["value"]+137, units=r["units"]-10) for r in rows]
    files = (FileFixture(PRIMARY, _csv(rows)), FileFixture("data/b.csv", _csv(other)))
    north = [r for r in rows if r["region"] == "north"]
    def select(i, column, number):
        return _step("filter_records", records=_ref(i), column=column, operator="gte", value=str(number))
    def agg(i, operation):
        return _step("aggregate_records", records=_ref(i), group_by="group", value_column="value", operation=operation)
    steps = [_step("read_csv", path=PRIMARY),
             _step("filter_records", records=_ref(1), column="region", operator="eq", value="north")]
    number = dict(type="object", additionalProperties=dict(type="number"))
    if spec.template == T1:
        goal = (f"In data/a.csv select rows with region north, value >= {value} and units >= {units}. "
                "Return a JSON mapping from group to the sum of value for those rows.")
        selected = [r for r in north if r["value"] >= value and r["units"] >= units]
        answer = _aggregate(selected, "group", "value", "sum")
        steps.extend([select(2, "value", value), select(3, "units", units), agg(4, "sum")])
        schema = number
    else:
        goal = ("In data/a.csv return a JSON object with totals and counts, each indexed by group. "
                f"Sum value over all rows with region north. Count rows with region north and units >= {units}.")
        selected = [r for r in north if r["units"] >= units]
        answer = dict(totals=_aggregate(north, "group", "value", "sum"),
                      counts=_aggregate(selected, "group", "value", "count"))
        steps.extend([select(2, "units", units), agg(2, "sum"), agg(3, "count")])
        schema = dict(type="object", required=["totals","counts"], additionalProperties=False,
                      properties=dict(totals=number, counts=dict(type="object", additionalProperties=dict(type="integer"))))
    goal += " Keep duplicate rows. Return only the requested native JSON result."
    task_id = "d19_"+digest([spec.seed, goal])[:20]
    task = TaskSpec(task_id=task_id, instance_id=task_id, template_id=spec.template,
                    split=DataSplit.TRAIN, seed=spec.seed, dataset_role="day7_catalog",
                    domain=Domain.DATA_ANALYSIS, prompt=goal, files=files, inventory=(), orders=(),
                    reference_steps=tuple(steps), expected=dict(result=answer, expansion_verifier_version=1,
                    expansion_state=dict(orders=[], inventory=[], committed_writes=0)))
    public = PublicAnswerTask(task_id, spec.template, task.domain.value, goal)
    contract = BoundAnswerContract(public, canonical(schema), digest([spec.template, schema]))
    return task, contract, configuration(spec.fault, spec.position)


def index() -> list[dict]:
    rows = []
    for spec in schedule():
        task, contract, fault = instance(spec.slot)
        rows.append(dict(**asdict(spec), task_id=task.task_id, split=task.split.value,
                         goal_hash=digest(task.prompt), data_hash=digest(task.files[0].content),
                         task_hash=digest(asdict(task)), contract_hash=contract.digest, fault_hash=digest(fault)))
    for key in ("task_id", "goal_hash", "data_hash", "task_hash"):
        if len({r[key] for r in rows}) != 24:
            raise ValueError("duplicate D19 instance")
    return rows
