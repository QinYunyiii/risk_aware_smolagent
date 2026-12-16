"""Paired estimands for eligible, assigned, started and integrity-audited branches."""
from __future__ import annotations

from collections import Counter
from itertools import product
from statistics import mean
from risk_agent_epr.integration.outcomes import verified_label

EXCLUDED = frozenset({"NOT_ASSIGNED","NOT_STARTED","UNSTARTED","INFRASTRUCTURE_CENSORING",
                      "NO_ELIGIBLE_CHECKPOINT","UNSTARTED_SUFFIX"})
NONDELIVERY = frozenset({"REJECT","UNKNOWN","NEEDS_REFRESH","BLOCKED_BUDGET","BLOCKED_CONTEXT_BUDGET",
                         "TRUNCATED_OUTPUT","CANDIDATE_PARSE_FAILURE","SAFETY_VETO","TOOL_EXECUTION_FAILURE",
                         "BUDGET_EXHAUSTION","FINAL_ANSWER_CONTRACT_FAILURE"})


def outcome(branch):
    if branch.get("fatal_integrity") or branch["status"] in EXCLUDED:
        return None
    y = verified_label(branch)
    if branch.get("y") is not None and y is None:
        raise ValueError("unverifiable binary label")
    if y is None and branch["status"] not in NONDELIVERY:
        raise ValueError("unclassified branch termination")
    return dict(y=y,delivery=int(y==1 and branch["status"]=="VERIFIED"),
                possible=(0,1) if y is None else (y,),status=branch["status"])


def valid_pairs(rows, arms):
    for row in rows:
        if not row["eligible"] or not row["integrity"] or not set(arms)<=set(row["arms"]):
            continue
        pair = [outcome(row["branches"][a]) for a in arms]
        if all(r is not None for r in pair):
            yield row,pair


def paired(rows,x,y):
    pairs = list(valid_pairs(rows,(x,y)))
    n = len(pairs)
    delivery = [a["delivery"]-b["delivery"] for _,(a,b) in pairs]
    binary = [a["y"]-b["y"] for _,(a,b) in pairs if a["y"] is not None and b["y"] is not None]
    worst = [min(a["possible"])-max(b["possible"]) for _,(a,b) in pairs]
    best = [max(a["possible"])-min(b["possible"]) for _,(a,b) in pairs]
    differences = {}
    for row,_ in pairs:
        left,right = [row["branches"][arm].get("cost",{}) for arm in (x,y)]
        for field in left.keys() & right.keys():
            if all(type(c[field]) in (float,int) for c in (left,right)):
                differences.setdefault(field,[]).append(left[field]-right[field])
    return dict(n=n,delivery_delta=mean(delivery) if n else None,delivery_wins=delivery.count(1),
                delivery_losses=delivery.count(-1),complete_n=len(binary),harm=binary.count(-1),
                rescue=binary.count(1),verified_delta=mean(binary) if binary else None,
                sensitivity=[mean(worst),mean(best)] if n else None,
                cost={k:dict(n=len(v),mean_delta=mean(v)) for k,v in differences.items()})


def recovery(rows):
    """Joint states prevent numerator and failure denominator using incompatible assignments."""
    triples = list(valid_pairs(rows,("A","C","B")))
    states = {(0,0,0)}
    patterns = Counter()
    for _,triple in triples:
        if all(t["y"] is not None for t in triple):
            patterns["".join(str(t["y"]) for t in triple)] += 1
        additions = {(int(a==0),int((a,c,b)==(0,1,0)),int((a,c,b)==(0,0,1)))
                     for a,c,b in product(*(t["possible"] for t in triple))}
        states = {(n+f,x+l,y+r) for n,x,y in states for f,l,r in additions}
    rates = [(x/n,y/n,(x-y)/n) for n,x,y in states if n]
    failures = sum(count for key,count in patterns.items() if key[0]=="0")
    return dict(n=len(triples),complete_n=sum(patterns.values()),patterns_ACB=dict(patterns),
                continue_failures=failures,independent_C=patterns["010"]/failures if failures else None,
                independent_B=patterns["001"]/failures if failures else None,
                net=(patterns["010"]-patterns["001"])/failures if failures else None,
                zero_denominator_possible=(0,0,0) in states,
                denominator_range=[min(s[0] for s in states),max(s[0] for s in states)],
                sensitivity={name:[min(v[i] for v in rates),max(v[i] for v in rates)] if rates else None
                             for i,name in enumerate(("C","B","net"))})


def coverage(rows,arms):
    pairs = list(valid_pairs(rows,arms))
    report = {}
    for arm in arms:
        members = [r["branches"][arm] for r,_ in pairs]
        valid = sum(b.get("validator",{}).get("decision")=="ACCEPT" for b in members)
        report[arm] = dict(n=len(members),valid=valid,rate=valid/len(members) if members else None)
    return report


def flow(rows):
    out = []
    for template,position in sorted({(r["template"],r["position"]) for r in rows}):
        selected = [r for r in rows if (r["template"],r["position"]) == (template,position)]
        started = [r for r in selected if r["source_started"]]
        audited = [r for r in started if r["source_integrity"]]
        cp = [r for r in audited if r["eligible"]]
        out.append(dict(template=template,position=position,assigned=len(selected),started=len(started),
                        audited=len(audited),hits=sum(r["triggered"] for r in audited),eligible=len(cp),
                        rate=len(cp)/len(audited) if audited else None,
                        opportunity_payload=sum(r["opportunity_payload"] for r in cp),
                        opportunity_credit=sum(r["opportunity_credit"] for r in cp),
                        attrition=dict(Counter(r["reason"] for r in audited if not r["eligible"]))))
    return out
