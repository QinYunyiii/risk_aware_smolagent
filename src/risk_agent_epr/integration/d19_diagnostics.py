"""A1. A new, isolated local restore per G branch. No online capabilities."""
from __future__ import annotations

from pathlib import Path
import subprocess
from time import perf_counter_ns
from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.collection.answer_contracts import validate_answer
from risk_agent.collection.day5_gate import checkpoint_inventory
from risk_agent.intervention.model_backed_schema import CheckpointInput
from risk_agent.intervention.offline_provider import OfflineScriptedModel
from risk_agent.intervention.production_adapter import ResourceLease
from risk_agent_epr.candidate import parse_candidate
from risk_agent_epr.ledger import ObligationLedger
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.contracts import D18, require, sha
from risk_agent_epr.live.historical_replay import archive
from risk_agent_epr.live.pilot import instance
from risk_agent_epr.models import Budget, canonical, digest
from risk_agent_epr.updater import RollingEvidenceUpdater
from risk_agent_epr.validator import validate
from .controller import frozen_binding
from .d18_planner import D18PlanGenerator
from .d19_public_input import extract, generate
from .d19_deterministic_answer import assemble
from .executor import ControlledExecutor
from .harness import restore_branch
from .identity_observation import checked_path
from .path_evidence import PathEvidenceLedger
from .recorder import ResultRecorder


def seal(path: Path, value: dict) -> str:
    with path.open("x") as handle:
        handle.write(canonical(value)+"\n")
    return sha(path)


def validate_plan(root: Path, context, ledger, raw: dict):
    planner = D18PlanGenerator(root)
    schema = planner.bound_schema(context)
    response = subprocess.run(["/usr/bin/python3", "-B", str(root/"scripts/validate_p2_d10b_json.py")],
                              input=canonical(dict(schema=schema, documents=[raw])).encode(),
                              capture_output=True, timeout=15)
    if response.returncode:
        if response.returncode == 1 and response.stderr.startswith(b'{"document_type":'):
            raise ValueError("schema rejection")
        response.check_returncode()
    planner.check_candidate(raw, schema)
    plan = parse_candidate(raw)
    frame = context.body["budget"]
    budget = Budget.create(frame["ledger_id"], frame["limits"], frame["consumed"],
                           reserved=frame["reserved"], minimum_followup=frame["minimum_followup"])
    decision = validate(context.view, ledger, plan, budget, at_step=ledger.step,
                        obligations=ObligationLedger(context.view))
    return plan, decision


def execute_case(root: Path, directory: Path, slot: int, output: Path, generated: dict) -> dict:
    row = dict(input_hash=generated["input_sha256"], generated="plan" in generated,
               valid=False, executed=False, full=False, model_calls=0, joint_tokens=0,
               status=generated["status"], tools=0, steps=0)
    if not row["generated"]:
        return dict(row, reason=generated["reason"])
    context, ledger, inputs = extract(directory)
    raw = generated["plan"]
    require(generated["input_sha256"] == digest(inputs[generated["planner"]]) and
            generated["plan_hash"] == digest(raw), "d19_plan_or_input_changed")
    try:
        plan, decision = validate_plan(root, context, ledger, raw)
    except ValueError as error:
        return dict(row, status="INVALID_PLAN", reason=str(error))
    row.update(status=decision.decision, valid=decision.decision == "ACCEPT", decision=decision.to_dict())
    if not row["valid"]:
        return row
    task, contract, _, _ = instance(root, slot, protocol=D18)
    path = directory/"collection/source"/task.task_id/"checkpoints"/ledger.checkpoint_id
    cp = CheckpointInput(ledger.checkpoint_id, path, task)
    before = checkpoint_inventory(path)
    binding = read(directory/"checkpoint_binding.json")
    require(frozen_binding(cp, contract) == binding, "d19_original_cp_binding")
    client = OfflineScriptedModel([])
    lease = ResourceLease(client, owned=True)
    try:
        state = restore_branch(cp, contract, client, output, root)
        lease = state.lease
        require(state.hashes == binding["six_hashes"] and
                state.baseline.next_model_input_hash == context.hashes["source_prefix_hash"]
                and state.environment.workspace.resolve().is_relative_to(output.resolve()), "d19_restored_state")
        recorder = ResultRecorder(output)
        updater = RollingEvidenceUpdater(PathEvidenceLedger.from_prefix(ledger))
        executor = ControlledExecutor(agent=state.agent, model=state.model, runtime=state.runtime,
                                      environment=state.environment, injector=state.injector, updater=updater,
                                      budget=state.budget, recorder=recorder)
        status = executor.execute(plan, admission_decision=decision)
        receipt = state.budget.receipt()
        cost = receipt["branch_cost"]
        require(not client.received and not state.model.requests and receipt["steps_verified"]
                and cost["model_requests"] == cost["joint_tokens"] == 0
                and all(x >= 0 for x in receipt["remaining"].values()), "d19_diagnostic_usage")
        new = updater.evidence.events[len(ledger.events):]
        require(cost["tool_attempts"] == cost["agent_steps"] == len(new) <= 5, "d19_step_receipts")
        row.update(status=status, six_hashes=state.hashes, workspace_inode=state.environment.workspace.stat().st_ino,
                   database_inode=state.environment.database_path.stat().st_ino, budget=receipt,
                   tools=len(new), steps=cost["agent_steps"], operations=[digest([e.tool, e.arguments, e.result]) for e in new])
        if status == "EXECUTED":
            obligations = updater.obligations.snapshot(updater.evidence)
            require(len(new) == len(plan.steps) and all(o["status"] == "PUBLICLY_SUPPORTED" for o in obligations),
                    "d19_obligation_execution")
            outputs = [(s.metric_semantics, e.result) for s,e in zip(plan.steps, new, strict=True)
                       if s.operation == "aggregate_records"]
            row["executed"] = True
            answer = assemble(context.view.public_goal, outputs)
            row["answer_hash"] = digest(answer)
            valid = validate_answer(answer, contract.schema).valid
            verdict = ExpansionVerifier().verify(task, state.environment, answer)
            row.update(full=valid and verdict.passed, checks=dict(verdict.checks), contract_valid=valid,
                       status="VERIFIED" if valid and verdict.passed else "VERIFICATION_FAILURE")
        require(digest(raw) == generated["plan_hash"], "d19_plan_mutation")
    finally:
        lease.close()
        row["release"] = lease.receipt()
        require(row["release"]["closed"] and not row["release"]["cleanup_errors"]
                and checkpoint_inventory(path) == before, "d19_cleanup_or_cp_change")
    return row


def check_sources(cases: dict, original: dict) -> None:
    roots = {row["slot"]: row["root_sha256"] for row in original["rows"]}
    for slot, directory in cases.items():
        index = checked_path(directory, "artifact_manifest.json")
        require(sha(index) == roots[slot], "d19_source_root")
        members = read(index)
        require({p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file()}
                == set(members) | {"artifact_manifest.json"}, "d19_source_membership")
        for name, expected in members.items():
            path = checked_path(directory, name)
            require(path.stat().st_size == expected["size_bytes"] and sha(path) == expected["sha256"],
                    "d19_source_mutation")


def diagnose(root: Path, folder: Path, *, evidence, smoke=False) -> dict:
    from .d19_plan_comparison import compare_sealed
    binding, manifest, original = archive(root)
    cases = {s["slot"]: root/manifest["private_output"]/"tasks"/s["run_id"]
             for s, row in zip(manifest["roster"], original["rows"], strict=True) if row["eligible"]}
    require(len(cases) == 20 and set(range(1,25))-cases.keys() == {2,8,18,24}, "d19_fixed_cp_membership")
    if smoke:
        cases = {1:cases[1]}
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    frozen = evidence()
    seal(folder/"engineering.json", frozen)
    check_sources(cases, original)
    inputs, plans = {}, {}
    for slot, directory in cases.items():
        context, _, packets = extract(directory)
        for group, packet in packets.items():
            key = f"{slot:02d}_{group}"
            inputs[key] = packet
            started = perf_counter_ns()
            plans[key] = generate(group, packet, context)
            plans[key]["planning_ns"] = perf_counter_ns() - started
    # This barrier precedes every new execution and every historical response comparison.
    input_hash = seal(folder/"public_inputs.json", inputs)
    plan_hash = seal(folder/"plans.json", plans)
    results = {}
    for key, item in read(folder/"plans.json").items():
        slot = int(key.split("_")[0])
        output = folder/key
        output.mkdir(mode=0o700, exist_ok=False)
        result = execute_case(root, cases[slot], slot, output, item)
        results[key] = seal(output/"result.json", result)
    require(sha(folder/"public_inputs.json") == input_hash and sha(folder/"plans.json") == plan_hash,
            "d19_input_or_plan_changed")
    seal(folder/"execution_seal.json", dict(plans_sha256=plan_hash, results=results))
    check_sources(cases, original)
    rows = compare_sealed(folder, cases) if not smoke else [dict(group=k.split("_")[1], **read(folder/k/"result.json")) for k in results]
    for field in ("workspace_inode", "database_inode"):
        identities = [r[field] for r in rows if field in r]
        require(len(set(identities)) == len(identities), "d19_branch_isolation")
    summary = {}
    for group in ("G1", "G2"):
        members = [r for r in rows if r["group"] == group]
        summary[group] = dict(n=len(members), **{k:sum(r[k] for r in members)
            for k in ("generated","valid","executed","full","model_calls","joint_tokens","tools","steps")},
            comparisons={k:sum(r.get("comparison",{}).get(k,False) for r in members)
                         for k in ("exact","normalized","ordered_steps","semantic","same_execution","same_answer")} if not smoke else {})
    report = dict(schema="p2_d19_d18_offline_diagnostic_v1", smoke=smoke, batch=binding["batch_id"],
                  eligible_for_research=False, original_manifest=sha(root/D18.manifest),
                  plans_sha256=plan_hash, execution_seal_sha256=sha(folder/"execution_seal.json"),
                  inputs_sha256=sha(folder/"public_inputs.json"), summary=summary, rows=rows)
    require(evidence() == frozen and read(folder/"engineering.json") == frozen, "d19_code_drift")
    report["engineering"] = frozen
    seal(folder/"report.json", report)
    return summary
