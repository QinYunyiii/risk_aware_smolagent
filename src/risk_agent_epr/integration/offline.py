"""Fake E2E artifacts only. No live mode, preflight, nonce claim or credentials."""
from __future__ import annotations

from dataclasses import replace
import copy
import hashlib
import json
from pathlib import Path
import sys
import time
import uuid

from risk_agent.intervention.offline_provider import OfflineScriptedModel, tool_message
from risk_agent.intervention.model_backed_runner import write_json
from risk_agent_d10a.evidence import EvidenceStore
from risk_agent_epr.models import digest
from risk_agent_epr.offline import schema_validate as validate_d10b
from . import executor as execution_module
from .fixtures import fixture_task, epr_client, ordinary_client, MockToolRuntime, FakeClock
from .harness import capture_fake_source
from .branch import run_epr
from .controller import run_fake_pair
from .sdk_probe import probe_sdk
from .proposal import proposed_manifest, prospective_task
from .budget import LIMITS, PROTOCOL_LIMITS, SOURCE_LIMITS

BASE = "9a88bfe731ea02f90d332698ecac0276eaf230d8"
STATUS = "D10C_OFFLINE_INTEGRATION_PASS_AWAITING_SINGLE_TASK_APPROVAL"
FILES = {"generation": "p2_d10c_candidate_plan_generation_results.json", "validation": "p2_d10c_validator_integration_results.json",
         "execution": "p2_d10c_execution_results.json", "isolation": "p2_d10c_branch_isolation_results.json",
         "budget": "p2_d10c_budget_results.json", "manifest": "p2_d10c_single_task_manifest.json"}


def sources(root):
    paths = list((root/"src/risk_agent_epr/integration").glob("*.py"))
    paths += list((root/"tests").glob("test_p2_d10c*.py"))
    paths += list((root/"scripts").glob("*p2_d10c*.py"))
    paths += list((root/"schemas").glob("p2_d10c*.json"))
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def dependencies(root):
    names = ["src/risk_agent/intervention/model_backed_runner.py", "src/risk_agent/intervention/model_backed_actions.py",
        "src/risk_agent/intervention/model_backed_safety.py", "src/risk_agent/agent/recording_model.py",
        "src/risk_agent/agent/checkpointable_tool_agent.py", "src/risk_agent/checkpoint/v2_manager.py",
        "src/risk_agent/collection/decision_checkpoint.py", "src/risk_agent/collection/final_answer_contract.py",
        "src/risk_agent/collection/formal_faults.py", "src/risk_agent/collection/answer_contracts.py",
        "src/risk_agent/benchmark/intervention_expansion_verifier.py", "src/risk_agent/benchmark/intervention_expansion_generator.py",
        "src/risk_agent/tools/data_analysis_tools.py", "src/risk_agent/tools/file_retrieval_tools.py", "configs/answer_contracts_v1.json",
        "configs/formal_intervention_expansion_v1.yaml", "docs/phase2/formal_intervention_expansion_manifest_v1.json",
        "configs/remote_model_continue_v2_2.yaml", "schemas/p2_d10b_epr_schema_v1.json"]
    names += [p.relative_to(root).as_posix() for p in (root/"src/risk_agent_epr").glob("*.py")]
    return {n: hashlib.sha256((root/n).read_bytes()).hexdigest() for n in names}


def install_guard(root):
    allowed = (root/"scripts/validate_p2_d10b_json.py").resolve()
    def guard(event, args):
        if event.startswith("socket."):
            raise RuntimeError("D10C offline entry forbids socket/DNS operations")
        if event == "subprocess.Popen":
            argv = args[1]
            if not (isinstance(argv, (list, tuple)) and len(argv) == 2 and Path(argv[1]).resolve() == allowed and Path(argv[0]).name.startswith("python")):
                raise RuntimeError("D10C permits only its local JSON Schema validator subprocess")
    sys.addaudithook(guard)


def audit_rows(result):
    path = Path(result["directory"])/"epr_audit.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def summarize(case_id, result):
    audit = audit_rows(result)
    candidate = next((r["value"] for r in audit if r["kind"] == "candidate"), {})
    return dict(case_id=case_id, status=result["status"], synthetic_y=result.get("y"),
        candidate_hash=result.get("candidate_plan_hash"), candidate_requests=result.get("candidate_requests", 0),
        final_answer_requests=result.get("final_answer_requests", 0), actual_model_requests=result.get("model_requests", 0),
        tool_attempts=result.get("tool_attempts", 0), initial_validator=result.get("validator"),
        context_hashes=result.get("context_hashes"), rolling_updates=result.get("rolling_update_count", 0),
        source_unchanged=result["source_unchanged"], client_closed=result["resource_release"]["closed"],
        cleanup_errors=len(result["resource_release"]["cleanup_errors"]),
        no_correction=result["correction_requests"] == 0, no_fallback=not result["fallback_used"],
        budget=result.get("budget"), phase_costs_ns={k: result.get(k) for k in (
            "context_build_latency_ns", "planning_phase_latency_ns", "candidate_parse_latency_ns", "validation_latency_ns",
            "residual_validation_latency_ns", "execution_phase_latency_ns")},
        reason=result.get("reason"), synthetic_clock=result.get("synthetic_clock", False),
        original_verifier=result.get("verifier"), audit_sha256=hashlib.sha256((Path(result["directory"])/"epr_audit.jsonl").read_bytes()).hexdigest() if audit else None,
        candidate_native_object=bool(candidate), raw_historical_trajectory_exported=False)


def build(root: Path, directory: Path, *, frozen_code_commit: str | None):
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    before = EvidenceStore(root).verify_all()
    task, contract = fixture_task(root)
    cp = capture_fake_source(root=root, directory=directory/"source", task=task, contract=contract,
        client=OfflineScriptedModel([tool_message("read_csv", {"path": "data/a.csv"}, "source-read")]))
    variants = dict(valid="VERIFIED", alternative="VERIFIED", reverse="VERIFIED", reread="VERIFIED", missing_evidence="REJECT",
        omission="REJECT", future="REJECT", source_swap="REJECT", semantic="REJECT", row_count="REJECT",
        wrong_value_column="REJECT", wrong_group_key="REJECT", unknown_tool="REJECT",
        bad_arguments="REJECT", underestimate="BLOCKED_BUDGET", unknown="UNKNOWN")
    expected = [{"case_id": k, "expected_status": v} for k, v in variants.items()]
    expected += [dict(case_id=k, expected_status=v) for k, v in (
        ("final_contract", "FINAL_ANSWER_CONTRACT_FAILURE"), ("rolling_conflict", "NEEDS_REFRESH"),
        ("execution_budget", "BLOCKED_BUDGET"), ("residual_omission", "REJECT"), ("stale", "NEEDS_REFRESH"),
        ("provider_outage", "INFRASTRUCTURE_CENSORING"))]
    write_json(directory/"fixture_oracles.json", dict(oracles=expected, scope="Synthetic engineering scenarios only, fixed before execution"))
    rows = []
    retained = []
    raw_candidate = None
    for variant in variants:
        result = run_epr(root=root, directory=directory/variant, checkpoint=cp, contract=contract, client=epr_client(variant))
        retained.append(result.pop("_retained", None))
        if variant == "valid":
            raw_candidate = next(r["value"]["raw"] for r in audit_rows(result) if r["kind"] == "candidate")
        rows.append(summarize(variant, result))
    bad = run_epr(root=root, directory=directory/"final_contract", checkpoint=cp, contract=contract, client=epr_client(bad_final=True))
    rows.append(summarize("final_contract", bad))
    def conflict(state):
        MockToolRuntime(lambda name, args, result, count: args["records"] if name == "filter_records" else result).install(state.agent, state.runtime)
    bad = run_epr(root=root, directory=directory/"rolling_conflict", checkpoint=cp, contract=contract, client=epr_client(), runtime_hook=conflict)
    rows.append(summarize("rolling_conflict", bad))
    clock = FakeClock()
    bad = run_epr(root=root, directory=directory/"execution_budget", checkpoint=cp, contract=contract, client=epr_client(),
        clock=clock, before_dispatch=lambda step, args: clock.advance(301) if step.step_id == "F2" else None)
    rows.append(summarize("execution_budget", bad))
    # Local per-call dependency injection, matching the existing scoped Harness
    # pattern; do not monkeypatch the production module or frozen Validator.
    original_residual = execution_module.residual
    counter = 0
    def omitted(*args, **kwargs):
        nonlocal counter
        plan, budget = original_residual(*args, **kwargs)
        counter += 1
        if counter == 2:
            plan = replace(plan, addressed_obligation_ids=("O001", "O003"))
        return plan, budget
    from .harness import scoped
    injected = scoped(execution_module.ControlledExecutor.execute, residual=omitted)
    from . import branch as branch_module
    class FaultyProjectionExecutor(execution_module.ControlledExecutor):
        execute = injected
    injected_branch = scoped(branch_module.run_epr, ControlledExecutor=FaultyProjectionExecutor)
    bad = injected_branch(root=root, directory=directory/"residual_omission", checkpoint=cp, contract=contract, client=epr_client())
    rows.append(summarize("residual_omission", bad))
    def changed(name, args, result, count):
        if name == "read_csv" and count == 2:
            result = copy.deepcopy(result)
            result[0]["value"] = "999"
        return result
    stale_cp = capture_fake_source(root=root, directory=directory/"stale_source", task=task, contract=contract,
        client=OfflineScriptedModel([tool_message("read_csv", {"path": "data/a.csv"}, "stale-read1"),
                                    tool_message("read_csv", {"path": "data/a.csv"}, "stale-read2")]),
        fixture_target_step=2, fixture_runtime_hook=MockToolRuntime(changed).install)
    bad = run_epr(root=root, directory=directory/"stale", checkpoint=stale_cp, contract=contract, client=epr_client("stale"))
    rows.append(summarize("stale", bad))
    bad = run_epr(root=root, directory=directory/"provider_outage", checkpoint=cp, contract=contract,
        client=OfflineScriptedModel([ConnectionError("synthetic provider unavailable")]))
    rows.append(summarize("provider_outage", bad))
    by_id = {r["case_id"]: r for r in rows}
    if any(by_id[r["case_id"]]["status"] != r["expected_status"] for r in expected):
        raise ValueError("offline_E2E_oracle_mismatch")
    if any(not r["client_closed"] or not r["source_unchanged"] or r["cleanup_errors"] or not r["no_correction"] or not r["no_fallback"] for r in rows):
        raise ValueError("offline_E2E_safety_or_release_failed")
    pair = run_fake_pair(root=root, directory=directory/"three_way_pair", checkpoint=cp, contract=contract,
        client_factory=lambda action: epr_client() if action == "EPR" else ordinary_client(task.prompt))
    pt, pc, fault, _ = prospective_task(root)
    prospective_cp = capture_fake_source(root=root, directory=directory/"prospective_source", task=pt, contract=pc,
        client=OfflineScriptedModel([tool_message("read_csv", {"path": "data/a.csv"}, "prospective-source")]), fault_case=fault)
    future_pair = run_fake_pair(root=root, directory=directory/"prospective_three_way_pair", checkpoint=prospective_cp, contract=pc,
        client_factory=lambda action: epr_client() if action == "EPR" else ordinary_client(pt.prompt, initial_read=True))
    for p in (pair, future_pair):
        if not all(p["isolation"][k] for k in ("complete", "initial_state_equal", "source_unchanged", "unique_workspaces", "unique_sqlite", "unique_clients", "unique_agents", "unique_runtimes", "unique_models", "unique_budgets", "generation_equal", "all_clients_closed")):
            raise ValueError("offline_pair_isolation_failed")
    model_requests = json.loads((directory/"valid/model_requests.json").read_text())
    bound_schema = next(t["inputs"]["candidate"] for t in model_requests[0]["public_tool_schemas"] if t["name"] == "epr_candidate_plan")
    sdk = probe_sdk(root, directory/"sdk_mock", contract, raw_candidate, schema_override=bound_schema)
    after = EvidenceStore(root).verify_all()
    if before != after:
        raise ValueError("historical_artifacts_changed")
    common = dict(schema_version="p2_d10c_integration_v1", base_commit=BASE, code_freeze_commit=frozen_code_commit,
        status=STATUS if frozen_code_commit else "D10C_PARTIAL", evidence_role="SYNTHETIC_OFFLINE_ENGINEERING_ONLY",
        research_dataset_eligible=False, real_network_operations=0, real_model_calls=0,
        input_code_hashes=sources(root), frozen_dependency_hashes=dependencies(root), fixture_oracle_hash=digest(expected), fixture_suite_directory=directory.relative_to(root).as_posix())
    generation = [dict(case_id=r["case_id"], candidate_requests=r["candidate_requests"], native_object=r["candidate_native_object"],
        candidate_hash=r["candidate_hash"], context_hashes=r["context_hashes"], correction_requests=0, fallback_used=False) for r in rows]
    validations = [dict(case_id=r["case_id"], validator=r["initial_validator"], execution_status=r["status"],
        raw_audit_hash=r["audit_sha256"], rolling_updates=r["rolling_updates"]) for r in rows]
    pairs = [{"fixture": name, "isolation": p["isolation"], "binding": p["binding"],
        "branches": [{**{k: r.get(k) for k in ("action", "status", "y", "initial_hashes", "baseline_next_input_hash",
            "actual_first_model_input_hash", "expected_first_model_input_hash", "intervention_prompt_hash", "action_delta_hash",
            "paired_budget_hash", "initial_budget", "initial_model_calls", "model_requests", "tool_attempts")},
            "cost": r["budget"]["branch_cost"] if r["action"] == "EPR" else r["branch_cost"]} for r in p["branches"]]}
        for name, p in (("dual", pair), ("prospective_readonly_fault", future_pair))]
    result = dict(
        generation=dict(common, document_type="candidate_generation", cases=generation, sdk_mock=sdk),
        validation=dict(common, document_type="validator_integration", cases=validations, oracles=expected),
        execution=dict(common, document_type="execution", cases=rows, oracle_matches=len(rows), original_verifier_unchanged=True,
            real_EPR_success_rate=None, no_effectiveness_claim=True),
        isolation=dict(common, document_type="branch_isolation", pairs=pairs, historical_integrity=after),
        budget=dict(common, document_type="budget", native_protocol_limits=PROTOCOL_LIMITS, outer_limits=LIMITS,
            source_subcap=SOURCE_LIMITS, cases=[dict(case_id=r["case_id"], ledger=r["budget"], phase_costs_ns=r["phase_costs_ns"],
                synthetic_clock=r["synthetic_clock"]) for r in rows], source_counted_once=True, extra_EPR_budget_granted=False))
    return result


def validate_documents(root, documents):
    common_docs = [documents[k] for k in FILES if k != "manifest" and k in documents]
    if len(common_docs) != 5:
        raise ValueError("five_fake_acceptance_documents_required")
    for doc in common_docs:
        if doc["input_code_hashes"] != sources(root) or doc["frozen_dependency_hashes"] != dependencies(root):
            raise ValueError("integration_receipt_source_or_dependency_changed")
        if doc["real_network_operations"] or doc["real_model_calls"] or doc["research_dataset_eligible"]:
            raise ValueError("offline_or_research_boundary_changed")
    rows = documents["execution"]["cases"]
    expected = documents["validation"]["oracles"]
    if digest(expected) != documents["execution"]["fixture_oracle_hash"]:
        raise ValueError("fixture_oracle_hash_changed")
    by_id = {r["case_id"]: r for r in rows}
    if len(by_id) != len(rows) or any(by_id[e["case_id"]]["status"] != e["expected_status"] for e in expected):
        raise ValueError("fixture_ids_or_oracles_mismatch")
    for key in ("generation", "validation", "budget"):
        if {r["case_id"] for r in documents[key]["cases"]} != set(by_id):
            raise ValueError("cross_artifact_case_coverage_changed")
    for row in rows:
        if row["actual_model_requests"] != row["candidate_requests"]+row["final_answer_requests"]:
            raise ValueError("unrecorded_model_request")
        if not row["source_unchanged"] or not row["client_closed"] or row["cleanup_errors"] or not row["no_correction"] or not row["no_fallback"]:
            raise ValueError("resource_or_execution_policy_failed")
        if row["original_verifier"] is not None and row["synthetic_y"] != int(row["original_verifier"]["passed"]):
            raise ValueError("original_verifier_label_changed")
    if "manifest" in documents:
        m = documents["manifest"]
        if m != proposed_manifest(root, frozen_code_commit=m["code_freeze_commit"]):
            raise ValueError("prospective_manifest_not_exact_candidate")
        if m["run_created"] or m["approval_received"] or m["nonce"] is not None:
            raise ValueError("proposal_self_activated")
    return dict(status="PASS", synthetic_cases=len(rows), independent_real_trials=0, production_authority_minted=False)
