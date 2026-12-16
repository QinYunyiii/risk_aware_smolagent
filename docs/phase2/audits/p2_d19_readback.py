"""D19 post-run descriptive diagnostics. Read-only raw receipts and G seals, no planning."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/"src"), str(ROOT/"scripts")]
from run_p2_d10c5_offline_tests import offline_guard
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.contracts import D19, require, sha
from risk_agent_epr.live.d19_reporting import CODES
from risk_agent_epr.live.d19_roster import ARMS
from risk_agent_epr.live.d19_tasks import schedule
from risk_agent_epr.models import digest


def discharged(release):
    return release["closed"] is True and not release["cleanup_errors"]


def main():
    sys.addaudithook(offline_guard)
    registration = read(ROOT/"docs/phase2/audits/p2_d19_public_registration.json")
    manifest = read(ROOT/D19.manifest)
    batch = manifest["batch_id"]
    base = ROOT/manifest["private_output"]
    location = ROOT/"runs/phase2_p2_d19_audits"/batch
    report = read(location/"report.json")
    official = read(location/"official.json")
    scope,closed = read(base/"scope.json"),read(base/"closed.json")
    require(report["status"]=="COMPLETE" and report["batch"]==registration["batch_id"]==batch and
            report["manifest_sha256"]==sha(ROOT/D19.manifest)==registration["manifest_sha256"] and
            sha(ROOT/D19.acceptance)==registration["acceptance_sha256"] and
            report["official_sha256"]==sha(location/"official.json") and report["closure_sha256"]==sha(base/"closed.json")
            and report["private_report_sha256"]==sha(base/"report.json") and closed["proxy"]["released"]
            and closed["released"] and not closed["automatic_retries"] and scope["head"]==report["execution_head"]
            and not (base/"stopped.json").exists(),"sealed_batch")
    issued = datetime.fromisoformat(scope["issued_at"]).timestamp()
    released = (base/"closed.json").stat().st_mtime
    require(issued<=released<datetime.fromisoformat(scope["expires_at"]).timestamp(),"lifetime")
    costs,counts,failures,first = defaultdict(Counter),Counter(),Counter(),Counter()
    records,clients,meters = [],set(),set()
    counts["ssh"] += closed["forward_ssh"]
    for spec,m,r,official_row in zip(schedule(),manifest["roster"],report["rows"],official["rows"],strict=True):
        i = spec.slot
        folder = base/"tasks"/m["run_id"]
        raw = read(folder/"final_result.json")
        account = read(folder/"accounting.json")
        grant = read(folder/"parent_receipt.json")["grant"]
        source, = raw["sources"]
        require(r["slot"]==official_row["slot"]==i==grant["d19_slot"] and spec.arms==r["arms"]==grant["d19_cohort"]
                and r["inventory"]==sha(folder/"artifact_manifest.json") and read(base/f"audit_{i:02d}.json")==official_row
                and read(base/f"start_{i:02d}.json")==dict(slot=i,attempt=1,run_id=m["run_id"])
                and source["task_id"]==m["task"]["task_id"] and not account["synthetic_fixture"]
                and account["cleanup_valid"] and account["parent_session"]["closed"] and not account["parent_session"]["failed"],
                "member_identity")
        members = read(folder/"artifact_manifest.json")
        require(set(members)=={p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
                -{"artifact_manifest.json"} and all(sha(folder/k)==v["sha256"] and
                (folder/k).stat().st_size==v["size_bytes"] for k,v in members.items()),"member_bytes")
        b0file, = (folder/"preflight").glob("**/b0.json")
        b0 = read(b0file)
        require(b0["worker_id"]=="worker-0" and b0["TLS_verified"] and b0["client_closed"] and
                b0["http_status"]==200 and b0["models_get_count"]==1 and not b0["model_generations"],"tls_get")
        counts["get"] += 1
        channel = read(folder/"renderer_release.json")
        quota = read(folder/"preflight_quota.json")
        require(channel["session_id"] not in meters and discharged(channel) and channel["release"]["released"]
                and channel["closed_frame"]["child_reaped"] and channel["closed_frame"]["temporary_directory_removed"]
                and not channel["automatic_reconnect"] and channel["ssh_attempts"]==1
                and channel["calibration_count"]==17 and len(channel["measurement_records"])==r["total_rpc"]
                and not channel["synthetic_fixture"] and not channel["fatal_error"],"channel")
        meters.add(channel["session_id"])
        counts.update(ssh=channel["ssh_attempts"]+sum(v["reserved"]["ssh"] for v in quota["claims"].values()),
                      rpc=channel["measurements"],calibration=channel["calibration_count"])
        phases = account["providers"]
        require([p["phase"] for p in phases]==["source"]+(m["execution_order"] if r["eligible"] else []) and
                [b["action"] for b in raw["branches"]]==[p["phase"] for p in phases[1:]],"phase_order")
        history = read(folder/"collection/source"/source["task_id"]/"runtime.json")["tool_history"]
        route = [[h["tool_name"],h["tool_arguments"].get("operation"),h["tool_arguments"].get("column")] for h in history]
        counts["sources"] += 1
        counts["eligible"] += int(r["eligible"])
        item = dict(slot=i,route=route,cohort=spec.arms,eligible=r["eligible"],candidates={},
                    source_hash=sha(folder/"source_receipt.json"),channel_hash=sha(folder/"renderer_release.json"),
                    account_hash=sha(folder/"accounting.json"),get_hash=sha(b0file))
        for n,p in enumerate(phases):
            native = p["native_session"]
            phase = p["phase"]
            code = CODES.get(phase,phase)
            cost = p["parent_cost"]
            require(native["authorization_digest"] not in clients and discharged(p["resource_release"])
                    and p["totals_match"] and native["closed"] and not native["failed"]
                    and native["model_requests"]==len(p["wire"])==cost["model_requests"]
                    and all(w["http_status"]==200 for w in p["wire"]),"session")
            clients.add(native["authorization_digest"])
            costs[code].update(cost)
            counts.update(generations=len(p["wire"]),tokens=cost["joint_tokens"],
                          tools=cost["tool_attempts"],steps=cost["agent_steps"])
            for w in p["wire"]:
                u = w["raw_response_snapshot"]["usage"]
                counts.update(prompt=u["prompt_tokens"],completion=u["completion_tokens"])
            if n==0:
                require(cost==source["cost"]==r["source_cost"],"source_account")
                continue
            b = raw["branches"][n-1]
            require(b["y"]==r["branches"][code]["y"]==official_row["labels"][phase]
                    and b["status"]==r["branches"][code]["status"] and b["cost"]==cost,"raw_outcome")
            if phase not in ARMS:
                failures.update(k for k,v in b["outcome"]["verifier_checks"].items() if not v)
                continue
            # Preserve the original envelope. Inspect only the recorded declarations.
            if b["status"]=="CANDIDATE_PARSE_FAILURE":
                first[b["reason"]] += 1
                require(b["y"] is None and not b["tool_attempts"] and not b["final_answer_requests"]
                        and b["candidate_requests"]==1 and not b["correction_requests"],"rejection")
                call, = p["wire"][0]["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"]
                args = call["function"]["arguments"]
                c = (json.loads(args) if isinstance(args,str) else args)["candidate"]
                budget = c["budget_estimate"]
                length = len(c["steps"])
                item["candidates"][code] = dict(raw_argument_hash=digest(args),reason=b["reason"],steps=length,
                    estimated_steps=budget["agent_steps"],estimated_tools=budget["tool_attempts"],
                    equal_consumed=budget==c["consumed_budget"],
                    matches_source_counts=budget["agent_steps"]==source["cost"]["agent_steps"] and
                        budget["tool_attempts"]==source["cost"]["tool_attempts"],
                    counts_match_plan=length==budget["agent_steps"]==budget["tool_attempts"])
        if r["eligible"]:
            path = location/f"g_{i:02d}"
            results = read(path/"diagnostic.json")
            require(r["diagnostic_sha256"]==sha(path/"diagnostic.json") and
                    results["plans_sha256"]==r["plans_sha256"]==sha(path/"plans.json") and
                    len(results["release"])==2 and all(map(discharged,results["release"])),"diagnostic_seals")
            for name,g in results["results"].items():
                require(g["initial_hashes"]==read(folder/"checkpoint_binding.json")["six_hashes"]
                        and g["cost"]["model_requests"]==g["cost"]["joint_tokens"]==0
                        and g["full"]==r["controls"][name]["full"],"diagnostic_results")
        records.append(item)
    require(counts["sources"]==report["audited"]==24 and counts["rpc"]==report["audited_rpc"]
            and counts["ssh"]==report["audited_ssh_including_forward"] and
            counts["generations"]+counts["get"]==report["audited_http"] and
            counts["tokens"]==counts["prompt"]+counts["completion"] and
            all(counts[k]==report["audited_totals"][field] for k,field in dict(
                tokens="joint_tokens",generations="model_requests",tools="tool_attempts",steps="agent_steps").items()),
            "totals")
    print(json.dumps(dict(stage=D19.stage,batch=batch,post_hoc=True,real_network_operations_during_readback=0,
        report_sha256=sha(location/"report.json"),scope_sha256=sha(base/"scope.json"),elapsed_to_closure_seconds=released-issued,
        clients=len(clients),channels=len(meters),totals=counts,incremental_costs=costs,
        baseline_failed_checks=failures,first_candidate_failure=first,records=records,
        script_sha256=sha(Path(__file__)),research_dataset_eligible=False),indent=2))


if __name__=="__main__":
    main()
