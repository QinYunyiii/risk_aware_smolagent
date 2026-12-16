from copy import deepcopy
from itertools import product
import pytest
from risk_agent_epr.live.d19_statistics import EXCLUDED, NONDELIVERY, coverage, flow, outcome, paired, recovery


def branch(arm,y):
    action = {"A":"CONTINUE","B":"REPLAN"}.get(arm,"EPR")
    if y is None:
        return dict(action=action,status="TRUNCATED_OUTPUT",y=None)
    checks = dict(result=bool(y),file=True)
    return dict(action=action,y=y,status="VERIFIED" if y else "VERIFICATION_FAILURE",
                verifier=dict(passed=bool(y),checks=checks),validator=dict(decision="ACCEPT"),
                outcome=dict(verifier_passed=bool(y),verifier_checks=checks,y_continue=y,
                             outcome_status="verified_success" if y else "verified_failure"))


def case(a,c,b):
    return dict(eligible=True,integrity=True,arms="ABC",branches={k:branch(k,v) for k,v in zip("ACB",(a,c,b))})


@pytest.mark.parametrize("a,c,b",product((0,1,None),repeat=3))
def test_joint_bounds(a,c,b):
    rows = [case(0,1,0),case(a,c,b)]
    original = deepcopy(rows)
    all_rates = []
    pair_deltas = []
    for x,y,z in product(*[(0,1) if v is None else (v,) for v in (a,c,b)]):
        n = 1+int(not x)
        all_rates.append((1+int(not x and y and not z)-int(not x and not y and z))/n)
        pair_deltas.append((1+y-z)/2)
    assert recovery(rows)["sensitivity"]["net"] == [min(all_rates),max(all_rates)]
    assert paired(rows,"C","B")["sensitivity"] == [min(pair_deltas),max(pair_deltas)]
    assert rows == original


@pytest.mark.parametrize("status",sorted(EXCLUDED))
def test_exclude(status):
    row = case(0,1,None)
    row["branches"]["B"]["status"] = status
    assert recovery([row])["n"] == paired([row],"C","B")["n"] == 0
    assert paired([row],"C","A")["n"] == 1


@pytest.mark.parametrize("status",sorted(NONDELIVERY))
def test_null_is_not_relabelled(status):
    row = case(0,None,0)
    row["branches"]["C"]["status"] = status
    assert paired([row],"C","A")["delivery_delta"] == 0
    assert paired([row],"C","A")["complete_n"] == 0
    assert recovery([row])["complete_n"] == 0 and row["branches"]["C"]["y"] is None


def test_no_failure():
    assert recovery([case(1,0,0)])["sensitivity"]["C"] is None
    r = recovery([case(None,1,0)])
    assert r["zero_denominator_possible"] and r["sensitivity"]["net"] == [1,1]
    assert r["denominator_range"] == [0,1] and r["independent_C"] is None
    assert paired([case(None,None,None)],"C","B")["sensitivity"] == [-1,1]


def test_flow_and_coverage():
    first = dict(case(0,1,0),template="T2",position=2,source_started=True,source_integrity=True,
                 triggered=True,opportunity_payload=True,opportunity_credit=True)
    lost = dict(first,eligible=False,triggered=False,reason="TARGET_NOT_REACHED")
    rows = [first,lost,dict(first,source_started=False,eligible=False)]
    result, = flow(rows)
    assert (result["assigned"],result["eligible"],result["rate"]) == (3,1,0.5)
    assert coverage(rows,"C")["C"]["rate"] == 1 and not coverage(rows,"CD")["C"]["n"]
    assert paired(rows,"C","D")["n"] == 0


def test_unverifiable():
    with pytest.raises(ValueError):
        outcome(dict(branch("C",1),y=False))
    with pytest.raises(ValueError):
        outcome(dict(branch("C",None),status="new_unknown"))
