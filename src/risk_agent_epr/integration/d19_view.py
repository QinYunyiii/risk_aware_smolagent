"""D19 goal parser only. The public language specifies scopes, never an execution order."""
from dataclasses import replace
import re

from risk_agent_epr.models import Obligation, Predicate
from .context import public_view


def view(public_task, tools, checkpoint_id):
    return parse(public_view(public_task, tools, checkpoint_id))


def parse(base):
    goal = base.public_goal.removesuffix(" Keep duplicate rows. Return only the requested native JSON result.")
    triple = re.fullmatch(r"In (data/a\.csv) select rows with region (\w+), value >= (\d+) and units >= (\d+)\. "
                          r"Return a JSON mapping from group to the sum of value for those rows\.", goal)
    dual = re.fullmatch(r"In (data/a\.csv) return a JSON object with totals and counts, each indexed by group\. "
                        r"Sum value over all rows with region (\w+)\. Count rows with region \2 and units >= (\d+)\.", goal)
    if not (triple or dual):
        raise ValueError("unsupported D19 public goal")
    source, region, *limits = (triple or dual).groups()
    predicates = [Predicate("region", "eq", region)]
    if triple:
        predicates.append(Predicate("value", "gte", limits[0]))
    predicates.append(Predicate("units", "gte", limits[-1]))
    obligations = []
    def add(scope, semantic, column=None, group=None):
        obligations.append(Obligation(f"O{len(obligations)+1:03d}", base.public_definition_ref, semantic,
                           (source,), tuple(scope), semantic, column, group, completion_criteria="SYMBOLIC_OPERATION"))
    # Each predicate is a required conjunct. Aggregate scopes require exact equality.
    for p in predicates:
        add([p], "filtered_records")
    add(predicates if triple else predicates[:1], "sum", "value", "group")
    if dual:
        add(predicates, "row_count", "value", "group")
    return replace(base, goal_kind="D19_SCOPED_AGGREGATES", obligations=tuple(obligations),
                   extraction_status="SUPPORTED_PUBLIC_FORM", extraction_note="D19 public CSV grammar v1")
