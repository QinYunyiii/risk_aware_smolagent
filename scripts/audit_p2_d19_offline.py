"""Verify one complete offline freeze. Never registers or authorizes a real batch."""
from collections import Counter
import json
import os
from pathlib import Path
import sys

from prepare_p2_d19 import ROOT, Offline, offline_guard, read, require, sha, checked, checked_path
from prepare_p2_d19 import digest, suites, verify_suites, write_new
from risk_agent_epr.integration.d19_plan_comparison import compare_sealed
from risk_agent_epr.live.d19_protocol import budget
from risk_agent_epr.live.d19_tasks import index, schedule
from risk_agent_epr.live.historical_replay import archive, review_d18

G_REPORT = "docs/phase2/audits/p2_d19_d18_g_diagnostic.json"
INPUTS = "docs/phase2/audits/p2_d19_offline_inputs.json"


def historical(base):
    proof = read(checked(ROOT,G_REPORT,"9684875aa9b72e25791f5c7be5c592dfd3b2507427a68a7ab82220c3f8a4b215"))
    folder = base/"d18_g_01"
    report = read(checked(folder,"report.json",proof["report_sha256"]))
    require(not report["smoke"] and report["summary"] == proof["summary"] and
            len(report["rows"])==40 and report["engineering"]==proof["engineering"],"d19_original_diagnostic")
    freeze = read(checked(base,"a1_01/freeze/freeze.json",report["engineering"]["freeze"]))
    for path,value in freeze["code_hashes"].items():
        checked(ROOT,path,value)
    for name,value in report["engineering"]["receipts"].items():
        checked(base,"a1_01/"+name+"/test_receipt.json",value)
    for name,key in (("execution_seal","execution_seal"),("public_inputs","inputs"),("plans","plans")):
        checked(folder,name+".json",report[key+"_sha256"])
    _,manifest,official = archive(ROOT)
    cases = {s["slot"]:ROOT/manifest["private_output"]/"tasks"/s["run_id"]
             for s,r in zip(manifest["roster"],official["rows"],strict=True) if r["eligible"]}
    require(compare_sealed(folder,cases)==report["rows"] and all(not r["model_calls"] and not r["joint_tokens"]
            for r in report["rows"]), "d19_diagnostic_comparison_changed")
    require(review_d18(ROOT)==official,"d19_historical_drift")
    return dict(diagnostic_sha256=proof["report_sha256"],historical_review=digest(official),groups=proof["summary"])


def matrix(directory):
    fixture_root = directory/"d19_protocol/pytest"
    slots = {}
    for path in fixture_root.glob("*/paired/diagnostic.json"):
        folder = path.parent.parent
        if folder.is_symlink():
            continue
        cp, = (folder/"source/checkpoints").glob("*/manifest.json")
        summary = read(path)
        groups = summary["results"]
        require(set(groups)=={"G1","G2"} and all(group["full"] and group["initial_hashes"]==read(cp)["hashes"]
                and group["cost"]["model_requests"]==group["cost"]["joint_tokens"]==0 for group in groups.values())
                and sha(path.parent/"plans.json")==summary["plans_sha256"],"d19_control_fixture")
        with (folder/"C/epr_audit.jsonl").open() as stream:
            source = json.loads(next(stream))["value"]["public"]["public_task"]["task_id"]
        slot, = [r["slot"] for r in index() if r["task_id"]==source]
        spec = schedule()[slot-1]
        expected = set(spec.arms) | ({"F"} if spec.arms=="CDE" else set())
        require(slot not in slots and {p.name for p in folder.iterdir() if p.is_dir()}==expected|{"source","paired"},
                "d19_fixture_membership")
        rows = {}
        for arm in sorted(expected):
            result, = (folder/arm).rglob("result.json")
            r = read(result)
            require(r["status"]=="VERIFIED" and r["y"]==1 and r["initial_hashes"]==read(cp)["hashes"],
                    "d19_fixture_status")
            rows[arm] = sha(result)
        slots[slot] = dict(slot=slot,results=rows,diagnostic=sha(path),opportunities=read(path.parent/"opportunities.json"))
    require(set(slots)==set(range(1,25)),"d19_incomplete_fixture")
    return dict(synthetic_only=True,scenario_digest=digest([slots[i] for i in sorted(slots)]),
                arms=dict(Counter(k for r in slots.values() for k in r["results"])),
                paired=2*len(slots),payload=sum(bool(r["opportunities"]["payload"]) for r in slots.values()),
                credit=sum(bool(r["opportunities"]["credit"]) for r in slots.values()))


def main():
    os.umask(0o077)
    sys.addaudithook(offline_guard)
    base = ROOT/"runs/phase2_p2_d19_offline"
    folder = checked_path(base,sys.argv[1])
    result = read(folder/"validation.json")
    binding = verify_suites(folder,suites(ROOT,Offline))
    tests = result["suites"]
    require(result["full_d19_collection"] and result["receipt_sha256"] == binding["receipts"] and
            result["freeze_sha256"]==binding["freeze"] and len(tests)==31 and tests["main"]["tests"]==481 and
            tests["provider"]["tests"]==16 and sum(r["tests"] for k,r in tests.items() if not k.startswith("d19_"))==1707
            and not any(s[k] for s in tests.values() for k in ("failures","errors","skipped")),"d19_test_evidence")
    source = read(checked(ROOT,INPUTS,"149bafc19f86b694ac6e24f9d582a54f11b4074567a921748045f7965f70ba18"))
    rules = read(ROOT/"configs/p2_d19_offline_design.json")
    require(source["items"]==index() and digest(index())==source["input_digest"] and
            digest(read(base/"routes_01/routes.json"))==source["route_digest"] and
            not rules["live_authorization"] and rules["budget"]==budget(), "d19_frozen_design")
    final = dict(stage="P2-D19-A", tests=sha(folder/"validation.json"),offline="PASS",
        total=result["total_tests"],history=historical(base),fixtures=matrix(folder),design=sha(ROOT/"configs/p2_d19_offline_design.json"),
        inputs=sha(ROOT/INPUTS),grant_created=False,real_network_operations=0,production_nonce_claims=0,
        research_dataset_eligible=False)
    write_new(folder/"offline_review.json",final)
    print(json.dumps(final))


if __name__=="__main__":
    main()
