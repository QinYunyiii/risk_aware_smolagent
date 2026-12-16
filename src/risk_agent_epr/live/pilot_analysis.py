"""Reconcile immutable pilot evidence, then compute descriptive paired statistics."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import hashlib
import math
from pathlib import Path
import sqlite3
from statistics import mean, stdev

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.user_confirmed_admission import _check_store
from risk_agent_epr.integration.outcomes import verified_label
from .c6_audit import audit_run
from .c6_offline import read
from .c6_remote_protocol import decode_frame
from .contracts import D11, D11B, D12, D12R1, D13, D13B, D13C, D13CR1, D13CR2, D14, D15, D17, D18, D19, epr_phase, order_for, timed_pilot, pilot_protocol, ORDER, PARENT_LIMITS, bindings, checkpoint_slot, receipt_scope, require, sha, validate_grant
from .pilot import (AUDITS, D11_MANIFEST_SHA, D11_RESULTS_SHA, D11B_MANIFEST_SHA, D11B_RESULTS_SHA,
                    D12_MANIFEST_SHA, D12_STOP_SHA, D12R1_MANIFEST_SHA, D12R1_RESULTS_SHA,
                    D13_MANIFEST_SHA, D13_RESULTS_SHA, SIZE, input_rows, checked_size, pilot_size, select)

D17_MANIFEST_SHA = "8add2ded0c0ff78f490ec0cf1135ead2a1202286955a20f4758268eee53addc4"
D15_MANIFEST_SHA = "e6a067e698a4a1e7a85805ef47a94a010c2d0f4453a55fe6a58976f3e0f236a3"
D15_RESULTS_SHA = "a08d0d7fde31d8962d21c2045fed293d2ad8d7f95865c431058a4cf13c61b1dc"
D14_MANIFEST_SHA = "da5036ae13448e63100658a21dec91910458bac5692f4f615403f518c6e80f94"
D14_RESULTS_SHA = "a16ff98a64dde923ce679eed316a22af88fb869ddbb63c4bcd12498870000606"
D13CR2_MANIFEST_SHA = "26809c886620693c65200598c0bfa7a23bd09b6b944439c3e4226cf8aecf55f6"
D13CR2_RESULTS_SHA = "4e4bdc4195ab2b6b3cc3548f0a9509c58d75befd603a472c7493bf8798804355"
D13CR1_MANIFEST_SHA = "f53712479eef4ce599a9772a2888fc016bf4c0eea89ff1c3b2613da09c0dfe09"
D13CR1_STOP_SHA = "b99a71a63d802dd15c49ec164db26fcc0e50f8c0e6e7a0681d4f8a56dea73e68"
D13C_MANIFEST_SHA = "b2c0393983df1204108c9dbe7f9a62ad023acc6b2eabdb6006c42688c65da496"
D13C_STOP_SHA = "797f3de8237cf248ddfa7fb1f1e956775658685abfd281bcb7d512f12cdf5d83"
D13B_MANIFEST_SHA = "0efe0ae81e0310442d954b5134f61850243972f346e48246e6b589db6d6cc29e"
D13B_STOP_SHA = "5b4d20fa9cf44a8d3e574934b0d237de7cccd30c8f164a5900f99c7c4e48989f"
COSTS = tuple(PARENT_LIMITS)
CHECKS = {"result", "typed_result", "exact_orders", "exact_inventory", "idempotency_count",
          "idempotency_business_identity", "immutable_file:data/a.csv", "immutable_file:data/b.csv", "exact_files"}


def _stats(values):
    return dict(mean=mean(values) if values else None, sample_sd=stdev(values) if len(values) > 1 else None)


def _paired(rows: list[dict], base: str, target: str, *, recovery: bool = False) -> dict:
    pairs = [r for r in rows if all(r["labels"].get(a) is not None for a in (base, target))]
    delta = [r["labels"][target] - r["labels"][base] for r in pairs]
    comparison = dict(n=len(pairs), rescue=delta.count(1), harm=delta.count(-1), same=delta.count(0),
                success_rate_delta=mean(delta) if delta else None,
                cost_delta={k: _stats([r["cost"][target][k]-r["cost"][base][k] for r in pairs]) for k in COSTS})
    if recovery:
        failed = sum(r["labels"][base] == 0 for r in pairs)
        comparison.update(paired_control_failures=failed, rescue_rate=delta.count(1)/failed if failed else None)
    return comparison


def _group(rows: list[dict], *, recovery: bool = False) -> dict:
    actions = {}
    for action in ORDER:
        observed = [r for r in rows if action in r["labels"]]
        labels = [r["labels"][action] for r in observed if r["labels"][action] is not None]
        actions[action] = dict(attempted=len(observed), binary=len(labels), successes=sum(labels),
                               success_rate=mean(labels) if labels else None,
                               states=dict(Counter(r["statuses"][action] for r in observed)),
                               nonbinary=len(observed)-len(labels))
    executed = [r for r in rows if r["entered_execution"]]
    return dict(sources=len(rows), eligible=sum(r["eligible"] for r in rows),
                complete_binary_triples=sum(all(r["labels"].get(a) is not None for a in ORDER) for r in rows),
                actions=actions, epr_decisions=dict(Counter(r["decision"] for r in rows if r["eligible"])),
                epr_entered=len(executed), epr_executed_successes=sum(r["labels"]["EPR"] == 1 for r in executed),
                costs={a: {k: _stats([r["cost"][a][k] for r in rows if a in r["cost"]]) for k in COSTS}
                       for a in ("source", *ORDER)},
                comparisons={target+"_vs_"+base: _paired(rows, base, target, recovery=recovery)
                             for base, target in (("CONTINUE", "EPR"), ("CONTINUE", "REPLAN"), ("REPLAN", "EPR"))})


def aggregate(batch: dict, rows: list[dict]) -> dict:
    """Only a contiguous pre-registered prefix may be reported."""
    if batch["stage"] == D19.stage:
        from .d19_reporting import aggregate as d19_aggregate
        return d19_aggregate(batch,rows)
    size = checked_size(batch)
    require(len(rows) <= size, "pilot_size")
    for spec, row in zip(batch["roster"], rows):
        require(row["slot"] == spec["slot"] and row["template"] == spec["task"]["template_id"]
                and row["task_id"] == spec["task"]["task_id"], "pilot_order")
        actions = set(ORDER) if row["eligible"] else set()
        require(set(row["labels"]) == set(row["statuses"]) == actions and set(row["cost"]) == actions | {"source"}
                and all(y is None or (type(y) is int and y in (0, 1)) for y in row["labels"].values()),
                "pilot_missing_branch_or_label")
        for k in COSTS:
            values = [v[k] for v in row["cost"].values()]
            require(all(type(x) in ((int, float) if k == "wall_seconds" else (int,)) and
                        math.isfinite(x) and x >= 0 for x in values) and sum(values) <= PARENT_LIMITS[k],
                    "pilot_invalid_cost")
    totals = {k: sum(p[k] for r in rows for p in r["cost"].values()) for k in COSTS}
    require(all(totals[k] <= batch["batch_limits"][k] for k in COSTS), "pilot_total_budget")
    templates = sorted({c["task"]["template_id"] for c in batch["roster"]})
    recovery = "input_row_counts" in batch
    strata = {t: _group([r for r in rows if r["template"] == t], recovery=recovery) for t in templates}
    overall = _group(rows, recovery=recovery)
    # Two clusters only. Deleting either leaves the other, not an iid confidence interval.
    for name, pair in overall["comparisons"].items():
        effects = [s["comparisons"][name]["success_rate_delta"] for s in strata.values()]
        pair["leave_one_template_out_range"] = None if None in effects else [min(effects), max(effects)]
    result = dict(planned=size, audited=len(rows), pending=size-len(rows), coverage_at_least_five=overall["eligible"] >= 5,
                totals=totals, overall=overall, by_template=strata, rows=rows, research_dataset_eligible=False)
    if recovery:
        counts = input_rows(batch["stage"])
        require(batch["input_row_counts"] == list(counts), "pilot_size_strata")
        result["by_input_rows"] = {
            str(n): _group([r for r in rows if counts[r["slot"] - 1] == n], recovery=True)
            for n in sorted(set(counts))
        }
    if batch["stage"] in (D15.stage, D17.stage, D18.stage):
        from .d15 import summarize
        summarize(result, rows, _group)
    if batch["stage"] == D14.stage:
        from .d14 import summarize
        summarize(result, rows, _group)
    if batch["stage"] in (D13.stage, D13B.stage):
        result["by_block"] = {
            str(start // SIZE + 1): _group(rows[start:start+SIZE], recovery=True)
            for start in range(0, size, SIZE)
        }
    if batch["stage"] in (D13C.stage, D13CR1.stage, D13CR2.stage):
        result["by_block"] = {}
        offset = 0
        for index, count in enumerate(batch["block_sizes"], 1):
            result["by_block"][str(index)] = _group(rows[offset:offset+count], recovery=True)
            offset += count
    if batch["stage"] in (D13B.stage, D13C.stage, D13CR1.stage, D13CR2.stage):
        split = batch["replication_size"]
        result["by_cohort"] = {
            "replication": _group(rows[:split], recovery=True),
            "mean_followup": _group(rows[split:], recovery=True),
        }
    return result


def _claims(items: dict[str, str]) -> None:
    with sqlite3.connect(_check_store().as_uri()+"?mode=ro", uri=True) as db:
        for name, value in items.items():
            key = hashlib.sha256(name.encode()).hexdigest()
            require(db.execute("SELECT digest FROM claims WHERE nonce=?", (key,)).fetchall() == [(value,)],
                    "pilot_ledger_binding")


def extract_row(directory: Path, member: dict, audit: dict, *, protocol=D11) -> dict:
    """Read the original status, label and exact incremental cost of each branch."""
    result = read(directory/"final_result.json")
    account = read(directory/"accounting.json")
    eligibility = read(directory/"source_eligibility.json")
    source, = result["sources"]
    require(source["task_id"] == member["task"]["task_id"] and source["source_attempted"] is True and
            canonical_hash(read(directory/"collection/task_private.json")) == member["task"]["task_spec_hash"]
            and canonical_hash(read(directory/"collection/fault_private.json")) == member["task"]["fault_config_hash"],
            "pilot_task_evidence")
    cost = {p["phase"]: p["parent_cost"] for p in account["providers"]}
    require(cost["source"] == source["cost"] and all(sum(p[k] for p in cost.values()) == v
            for k, v in audit["accounting_totals"].items()), "pilot_source_cost")
    eligible = eligibility["eligible"]
    require([b["action"] for b in result["branches"]] == (list(order_for(protocol,member)) if eligible else []), "pilot_branch_set")
    if eligible:
        pair = read(directory/"checkpoint_binding.json")
        require(source["checkpoint_id"] == checkpoint_slot(member, protocol=protocol)
                and all(pair[k] == member["task"][k] for k in
                        ("task_spec_hash", "answer_contract_hash", "public_task_view_hash")), "pilot_captured_task")
    statuses, labels = {}, {}
    decision, entered = None, False
    for branch in result["branches"]:
        action = branch["action"]
        require(canonical_hash(read(directory/"collection"/(action+"_result.json"))) == canonical_hash(branch)
                and branch["checkpoint_id"] == source["checkpoint_id"] and branch["cost"] == cost[action]
                and branch["paired_budget_hash"] == pair["paired_budget_hash"] and not branch.get("fatal_integrity")
                and branch["status"] != "INFRASTRUCTURE_CENSORING", "pilot_branch_evidence")
        label = verified_label(dict(branch,action="EPR") if epr_phase(protocol,action) else branch)
        require(branch["y"] is None or (label is not None and type(branch["y"]) is int and label == branch["y"]),
                "pilot_unverified_label")
        if label is not None:
            checks = branch["verifier"]["checks"] if epr_phase(protocol,action) else branch["outcome"]["verifier_checks"]
            require(set(checks) == CHECKS, "pilot_nine_checks")
        if protocol is D19 and epr_phase(protocol,action):
            require(not branch["tool_attempts"] or branch.get("validator",{}).get("decision")=="ACCEPT",
                    "d19_unapproved_dispatch")
        if action == "EPR":
            decision = branch.get("validator", {}).get("decision", "NOT_REACHED")
            entered = branch["tool_attempts"] > 0
            require(not entered or decision == "ACCEPT", "pilot_unapproved_dispatch")
        labels[action], statuses[action] = label, branch["status"]
    require(labels == audit["verdict"]["raw_labels"], "pilot_labels_changed")
    fields = {}
    if protocol in (D15, D17, D18, D19):
        fields = {key: eligibility[key] for key in ("fault_type", "filter_index", "triggered_matching_faults", "source_reason")}
        require(all(fields[k] == member[k] for k in ("fault_type", "filter_index")), "d15_assignment")
    if protocol is D19:
        fields["cohort"] = member["cohort"]
    return dict(**fields, slot=member["slot"], template=member["task"]["template_id"], task_id=source["task_id"],
                eligible=eligible, labels=labels, statuses=statuses, decision=decision, entered_execution=entered,
                cost=cost, task_wall_seconds=account["actual_task_wall_seconds"],
                preflight_wall_seconds=account["preflight_wall_seconds"], root_sha256=audit["inventory"]["root_sha256"],
                original_gate=audit["verdict"]["status"])


def audit_member(root: Path, batch: dict, item: dict, scope: dict, *, protocol=D11) -> dict:
    member = select(batch, item["run_id"])
    directory = root / member["private_output"]
    audit = audit_run(directory, expected_protocol=protocol)
    parent = read(directory/"parent_receipt.json")
    grant = parent["grant"]
    settings = RemoteModelSettings.from_yaml(root/"configs/remote_model_continue_v2_2.yaml")
    expected = bindings(member, sha(root/protocol.manifest), scope["head"], settings, protocol=protocol)
    validate_grant(grant, expected, now=datetime.fromisoformat(scope["issued_at"]), fixture=False, protocol=protocol)
    digest = receipt_scope(grant)
    require(grant["issued_at"] == scope["issued_at"] and grant["expires_at"] == scope["expires_at"]
            and digest == parent["grant_digest"] == scope["grants"][item["run_id"]]
            and grant["reference"] == scope["reference"] and parent["confirmation_sha256"] == scope["event_sha256"]
            and audit["evidence_role"] == "LIVE_SINGLE_TASK_ENGINEERING", "pilot_live_scope")
    _claims({protocol.namespace+":approval:"+grant["reference"]+":"+item["run_id"]: digest,
             protocol.namespace+":nonce:"+grant["nonce"]: digest, protocol.namespace+":run:"+item["run_id"]: digest})
    release = read(directory/"renderer_release.json")
    frames = [decode_frame(line) for line in (directory/"renderer_channel/stdout.raw").read_bytes().splitlines(keepends=True)]
    require(frames == [release["hello"], *[r["response"] for r in release["measurement_records"]], release["closed_frame"]],
            "pilot_renderer_frames")
    get, = (directory/"preflight").glob("**/b0.json")
    require(read(get)["worker_id"] == "worker-0" and read(get)["http_status"] == 200 and
            all(w["http_status"] == 200 for p in read(directory/"accounting.json")["providers"] for w in p["wire"]),
            "pilot_http_receipts")
    return extract_row(directory, member, audit, protocol=protocol)


def verify_scope(batch: dict, protocol, scope: dict, manifest_sha: str) -> None:
    """Reconcile the original approval mode even after local delegation is revoked."""
    from . import pilot_delegation
    if "delegation_sha256" in batch["entry"]:
        require(scope["source"] == batch["entry"]["confirmation_scope"] == pilot_delegation.SOURCE
                and batch["trusted_confirmation"]["mode"] == pilot_delegation.MODE and timed_pilot(protocol)
                and scope.get("delegation_sha256") == batch["entry"]["delegation_sha256"]
                and batch["entry"]["actual_TTY_confirmation_required"] is False, "pilot_delegation_scope")
        expected = pilot_delegation.event_hash(batch, scope["head"], manifest_sha, scope["reference"],
                                              scope["issued_at"], scope["expires_at"])
    else:
        require(scope["source"] == "controlling_terminal" and "delegation_sha256" not in scope
                and batch["entry"]["actual_TTY_confirmation_required"] is True,
                "pilot_terminal_scope")
        event = f"批准执行 {protocol.stage} {scope['head']} {manifest_sha} {scope['reference']}"
        expected = hashlib.sha256(event.encode()).hexdigest()
    require(scope["manifest_sha256"] == manifest_sha and scope["event_sha256"] == expected
            and list(scope["grants"]) == [s["run_id"] for s in batch["roster"]], "pilot_batch_confirmation")


def review(root: Path, *, protocol=D11) -> dict:
    """Read back the confirmed roster. Missing suffixes can never become observations."""
    require(pilot_protocol(protocol), "pilot_protocol")
    if protocol is D18:
        # Only this sealed, completed batch has an archive. Live admission
        # continues to regenerate the manifest against today's entire tree.
        from .historical_replay import review_d18
        return review_d18(root)
    batch = read(root/protocol.manifest)
    size = checked_size(batch)
    if protocol is D13CR1:
        require(sha(root/protocol.manifest) == D13CR1_MANIFEST_SHA, "pilot_d13cr1_archived_manifest")
        _check_stopped_tree(root / batch["private_output"], root / AUDITS / "p2_d13cr1_stopped_20261215_results.json",
                            D13CR1_STOP_SHA, "d13cr1")
    elif protocol is D13C:
        require(sha(root/protocol.manifest) == D13C_MANIFEST_SHA, "pilot_d13c_archived_manifest")
        _check_stopped_tree(root / batch["private_output"], root / AUDITS / "p2_d13c_stopped_20261215_results.json",
                            D13C_STOP_SHA, "d13c")
    elif protocol is D13B:
        # This exact batch stopped before Source 4. The later logging repair
        # must never synthesize the missing parent receipts or re-admit it.
        require(sha(root/protocol.manifest) == D13B_MANIFEST_SHA, "pilot_d13b_archived_manifest")
        _check_d13b_tree(root / batch["private_output"], root / AUDITS / "p2_d13b_stopped_20261215_results.json")
    elif protocol in (D11, D11B, D12, D12R1, D13, D13CR2, D14, D15, D17):
        # Read-only replay binds the archived roster, not today's dependency tree.
        # Live admission always regenerates the entire manifest.
        expected = {D11: D11_MANIFEST_SHA, D11B: D11B_MANIFEST_SHA, D12: D12_MANIFEST_SHA,
                    D12R1: D12R1_MANIFEST_SHA, D13: D13_MANIFEST_SHA, D13CR2: D13CR2_MANIFEST_SHA, D14: D14_MANIFEST_SHA,
                    D15: D15_MANIFEST_SHA, D17: D17_MANIFEST_SHA}[protocol]
        require(sha(root/protocol.manifest) == expected, "pilot_archived_manifest")
    else:
        from .c6_remote_proposal import validate_remote_manifest
        validate_remote_manifest(root, batch, protocol=protocol)
    folder = root/batch["private_output"]
    scope = read(folder/"scope.json")
    verify_scope(batch, protocol, scope, sha(root/protocol.manifest))
    _claims({protocol.namespace+":batch:"+batch["batch_id"]: canonical_hash(scope),
             protocol.namespace+":approval:"+scope["reference"]: canonical_hash(scope)})
    if protocol in (D14, D15, D17, D18, D19) and "delegation_sha256" in batch["entry"]:
        _claims({protocol.namespace + ":delegation:" + scope["delegation_sha256"]: canonical_hash(scope)})
    if timed_pilot(protocol) and ((folder/"owned.json").exists() or (folder/"start_01.json").exists()
                               or (folder/"report.json").exists()):
        from .pilot_clock import check_clock
        observation = read(folder/"preconnect_clock.json")
        check_clock(scope, observation)
        _claims({protocol.namespace+":clock:"+batch["batch_id"]: canonical_hash(observation)})
    rows = []
    for spec in batch["roster"]:
        i = spec["slot"]
        checkpoint = folder/f"audit_{i:02d}.json"
        if not checkpoint.exists():
            continue
        require(i == len(rows)+1 and read(folder/f"start_{i:02d}.json") ==
                dict(slot=i, run_id=spec["run_id"], attempt=1), "pilot_missing_predecessor")
        row = audit_member(root, batch, spec, scope, protocol=protocol)
        require(canonical_hash(row) == canonical_hash(read(checkpoint)), "pilot_replay_disagreement")
        rows.append(row)
    report = aggregate(batch, rows)
    started = sorted(folder.glob("start_*.json"))
    require(len(started) in (len(rows), len(rows)+1) and len(started) <= size and
            [read(p) for p in started] == [dict(slot=s["slot"], run_id=s["run_id"], attempt=1)
                                           for s in batch["roster"][:len(started)]], "pilot_start_order")
    tasks = {p.name for p in (folder/"tasks").glob("*") if p.is_dir()}
    require(tasks <= set(list(scope["grants"])[:len(started)]) and
            len(list(folder.glob("audit_*.json"))) == len(rows), "pilot_extra_task")
    complete = len(rows) == size and (folder/"report.json").exists() and not (folder/"stopped.json").exists()
    if complete:
        closed = read(folder/"closed.json")
        require(read(folder/"owned.json")["owned"] is True and closed["released"] is True and
                closed["proxy"]["released"] is True and closed["automatic_retries"] == 0
                and closed["forward_ssh"] == 1 and canonical_hash(report) == canonical_hash(read(folder/"report.json")),
                "pilot_batch_reconciliation")
    return dict(report, execution_head=scope["head"], manifest_sha256=scope["manifest_sha256"],
                status="COMPLETE" if complete else "BLOCKED_OR_IN_PROGRESS", started=len(started),
                unstarted=size-len(started), attempted_unaudited=len(started)-len(rows), automatic_retries=0)


def _check_d13b_tree(folder: Path, summary: Path) -> None:
    _check_stopped_tree(folder, summary, D13B_STOP_SHA, "d13b")


def _check_stopped_tree(folder: Path, summary: Path, expected: str, name: str) -> None:
    require(sha(summary) == expected and not folder.is_symlink(), f"pilot_{name}_stop_summary")
    previous = read(summary)
    paths = list(folder.rglob("*"))
    require(not any(p.is_symlink() for p in paths), f"pilot_{name}_link")
    inventory = {p.relative_to(folder).as_posix(): sha(p) for p in paths if p.is_file()}
    require(len(inventory) == previous["private_files"]
            and canonical_hash(inventory) == previous["private_tree_sha256"], f"pilot_{name}_stopped_tree")


def verify_d13b_stop(root: Path) -> dict:
    """Admit only the untouched suffix of a stopped, non-retryable batch."""
    path = root / AUDITS / "p2_d13b_process_check_20261215.json"
    require(sha(path) == "521ca9363fddec31f7f14589bc85f65c162d5409e6a12e5f892f0de4aca280e9",
            "pilot_d13b_process_check")
    check = read(path)
    require(check["ssh_attempts"] == 1 and check["local_proxy_exited"] is True
            and check["observation"] == dict(hostname_matches=True, uid_matches=True, boot_matches=True,
                                             matching_session_processes=0, unreadable_candidates=0),
            "pilot_d13b_lingering_process")
    report = review(root, protocol=D13B)
    previous = read(root / AUDITS / "p2_d13b_stopped_20261215_results.json")
    require(previous["status"] == "BLOCKED" and previous["retry_allowed"] is False
            and (report["started"], report["audited"], report["unstarted"]) == (4, 3, 20)
            and all(report[k] == previous[k] for k in report if k != "status")
            and report["status"] == previous["official_status"], "pilot_d13b_stop_evidence")
    return dict(manifest_sha256=D13B_MANIFEST_SHA, stopped_summary_sha256=D13B_STOP_SHA,
                process_check_sha256=sha(path), started=4, audited=3, unstarted=20)


def verify_d13cr1_stop(root: Path) -> dict:
    """Keep the incomplete first task out of all comparisons and never allow its replay."""
    report = review(root, protocol=D13CR1)
    previous = read(root / AUDITS / "p2_d13cr1_stopped_20261215_results.json")
    require(previous["status"] == "BLOCKED" and previous["retry_allowed"] is False
            and (report["started"], report["audited"], report["unstarted"]) == (1, 0, 18)
            and previous["incident"]["receipt_error"] == "D10C4_C7_parent_provenance"
            and previous["incident"]["considered_in_comparisons"] is False
            and previous["forward_released"] and previous["renderer_closed"] and previous["clients_closed"]
            and all(report[k] == previous[k] for k in report if k != "status")
            and report["status"] == previous["official_status"], "pilot_d13cr1_stop_evidence")
    return dict(manifest_sha256=D13CR1_MANIFEST_SHA, stopped_summary_sha256=D13CR1_STOP_SHA,
                started=1, audited=0, unstarted=18)


def verify_d13c_stop(root: Path) -> dict:
    """Require the archived first start, its absent labels and the independent process check."""
    diagnostic = root / AUDITS / "p2_d13c_cpu_diagnostic_20261215.json"
    require(sha(diagnostic) == "f98ddf71b98b271c43c8231be09b658c2e8f31dd8b2eaa257ffcb37d3a23ed82",
            "pilot_d13c_process_check")
    check = read(diagnostic)
    require(check["original_summary_sha256"] == D13C_STOP_SHA and check["local_proxy_exited"] is True
            and check["observation"] == dict(hostname_matches=True, uid_matches=True, boot_matches=True,
                                             matching_session_processes=0, unreadable_candidates=0),
            "pilot_d13c_lingering_process")
    report = review(root, protocol=D13C)
    previous = read(root / AUDITS / "p2_d13c_stopped_20261215_results.json")
    require(previous["status"] == "BLOCKED" and previous["retry_allowed"] is False
            and (report["started"], report["audited"], report["unstarted"]) == (1, 0, 19)
            and report["totals"]["model_requests"] == 0
            and all(report[k] == previous[k] for k in report if k != "status")
            and report["status"] == previous["official_status"], "pilot_d13c_stop_evidence")
    return dict(manifest_sha256=D13C_MANIFEST_SHA, stopped_summary_sha256=D13C_STOP_SHA,
                process_check_sha256=sha(diagnostic), started=1, audited=0, unstarted=19)


def verify_d12_stop(root: Path) -> dict:
    """Require the exact, closed zero-task predecessor before admitting R1."""
    path = root / AUDITS / "p2_d12_stopped_20261214_results.json"
    require(sha(path) == D12_STOP_SHA, "pilot_stopped_summary")
    summary = read(path)
    report = review(root, protocol=D12)
    folder = root / read(root/D12.manifest)["private_output"]
    files = summary["evidence_sha256"]
    require(report["started"] == report["attempted_unaudited"] == 1 and report["audited"] == 0
            and report["execution_head"] == summary["execution_head"] and not report["rows"]
            and {p.name for p in folder.iterdir()} == set(files)
            and all(not (folder/name).is_symlink() and sha(folder/name) == digest for name, digest in files.items())
            and read(folder/"stopped.json")["retry_allowed"] is False
            and read(folder/"closed.json")["released"] is True, "pilot_stopped_evidence")
    return dict(manifest_sha256=D12_MANIFEST_SHA, stopped_summary_sha256=D12_STOP_SHA, audited=0)


def verify_d11(root: Path) -> dict:
    """Replay every sealed predecessor member, including its four null labels."""
    return _verify_batch(root, D11, D11_MANIFEST_SHA, D11_RESULTS_SHA)


def verify_d11b(root: Path) -> dict:
    return _verify_batch(root, D11B, D11B_MANIFEST_SHA, D11B_RESULTS_SHA)


def verify_d12r1(root: Path) -> dict:
    return _verify_batch(root, D12R1, D12R1_MANIFEST_SHA, D12R1_RESULTS_SHA)


def verify_d13(root: Path) -> dict:
    return _verify_batch(root, D13, D13_MANIFEST_SHA, D13_RESULTS_SHA)


def verify_d13cr2(root: Path) -> dict:
    return _verify_batch(root, D13CR2, D13CR2_MANIFEST_SHA, D13CR2_RESULTS_SHA)


def verify_d14(root: Path) -> dict:
    return _verify_batch(root, D14, D14_MANIFEST_SHA, D14_RESULTS_SHA)


def verify_d15(root: Path) -> dict:
    return _verify_batch(root, D15, D15_MANIFEST_SHA, D15_RESULTS_SHA)


def _verify_batch(root: Path, protocol, manifest_sha: str, result_sha: str) -> dict:
    date = "20261215" if protocol in (D13CR2, D14, D15) else "20261214"
    path = root / AUDITS / f"p2_{protocol.namespace}_live_{date}_results.json"
    require(sha(path) == result_sha, "pilot_prior_results")
    previous = read(path)
    report = review(root, protocol=protocol)
    original = root/read(root/protocol.manifest)["private_output"]/"report.json"
    require(report["status"] == "COMPLETE" and report["audited"] == pilot_size(protocol.stage)
            and sha(original) == previous["private_report_sha256"]
            and canonical_hash(report) == canonical_hash({key: previous[key] for key in report}),
            "pilot_prior_evidence")
    return dict(manifest_sha256=manifest_sha, results_sha256=result_sha,
                report_sha256=sha(original), audited=report["audited"])
