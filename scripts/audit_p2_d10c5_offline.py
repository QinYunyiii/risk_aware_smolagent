"""Read-only C5 evidence verification. Historical SSH observations have no independent signature."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import sys
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from risk_agent.intervention.operator_trust_store import unique_object
from risk_agent_epr.integration.c4_replay import RUN, historical_inputs, measure_options, verify_inventory, meter_from_profile
from risk_agent_epr.integration.context_budget import ContextMeter, ContextBlocked, render_hash
from risk_agent_epr.models import digest
from risk_agent_epr.integration.budget import BranchBudget
from risk_agent.agent.agent_state_adapter import deserialize_memory_step
from risk_agent_epr.integration.outcomes import summarize, verified_label

BASE = "57dbb7924035003111d918daa13f422c1cf27310"
MAIN_FILES = ["tests/test_"+name+".py" for name in (
    "p2_d10c4_admission", "p2_d10b_epr", "p2_d10c_epr_integration", "model_backed_intervention",
    "model_backed_branch_isolation", "model_backed_safety", "live_gate_authorization",
    "user_confirmed_admission", "separated_identity", "checkpoint_v2_isolation",
    "p2_d10c5_context_budget", "p2_d10c5_response_replay", "p2_d10c5_runner")]
SUITES = dict(main=MAIN_FILES, provider=["tests/agent/test_provider_response_audit.py"],
              new=["tests/test_p2_d10c5_followup.py", "tests/test_p2_d10c5_acceptance.py",
                   "tests/test_p2_d10c5_identity_observation.py", "tests/test_p2_d10c5_cpu_calibration.py"])
# status, candidate requests, final requests, tool attempts, native steps, parent steps, replan
SCENARIOS = {
    "valid": ("VERIFIED", 1, 1, 5, 7, 7, True),
    "reject": ("REJECT", 1, 0, 0, 1, 1, True),
    "truncated": ("TRUNCATED_OUTPUT", 1, 0, 0, 1, 1, True),
    "over_budget": ("BLOCKED_CONTEXT_BUDGET", 0, 0, 0, 0, 0, True),
    "audit_failure": ("INFRASTRUCTURE_CENSORING", 1, 0, 0, 1, None, False),
    "cleanup_failure": ("INFRASTRUCTURE_CENSORING", 1, 0, 0, 1, None, False),
    "count_failure": ("INFRASTRUCTURE_CENSORING", 1, 0, 0, 0, None, False),
}


def read(path: Path):
    def invalid(value):
        raise ValueError("nonfinite_audit_json")
    try:
        value = json.loads(path.read_text(), object_pairs_hook=unique_object, parse_constant=invalid)
        if not isinstance(value, (dict, list)):
            raise ValueError("audit_json_container_required")
        return value
    except Exception as exc:
        raise ValueError("invalid_audit_json:"+str(path)) from exc


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code_hashes(root: Path = ROOT) -> dict:
    paths = set(root.glob("src/**/*.py")) | set(root.glob("tests/**/*.py")) | set(root.glob("schemas/*epr*.json"))
    paths.update(root.glob("scripts/*.py"))
    paths.update(p for p in root.glob("tests/fixtures/**/*") if p.is_file())
    paths.update(root.glob("schemas/*.json"))
    paths.update(p for p in root.glob("configs/*") if p.is_file())
    paths.add(root / "configs/remote_model_continue_v2_2.yaml")
    paths.add(root / "docs/phase2/audits/p2_d10c5_followup_baseline_tests.json")
    paths.add(root / "docs/phase2/audits/p2_d10c5_worker0_identity_20261211.json")
    paths.add(root / "docs/phase2/audits/p2_d10c5_cpu_measurement_20261211.json")
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(paths)}


def junit_identity(nodeid: str) -> tuple[str, str]:
    from _pytest.junitxml import mangle_test_address
    parts = mangle_test_address(nodeid)
    return ".".join(parts[:-1]), parts[-1]


def validate_junit(raw: bytes, expected_nodeids: list[str], expected_sha: str) -> dict:
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise ValueError("junit_hash_mismatch")
    root = ElementTree.fromstring(raw)
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError("invalid_junit_root")
    if not list(root.iter("testsuite")):
        raise ValueError("junit_suite_missing")
    cases = list(root.iter("testcase"))
    actual = [(c.attrib.get("classname"), c.attrib.get("name")) for c in cases]
    expected = [junit_identity(n) for n in expected_nodeids]
    if not cases or len(set(actual)) != len(actual) or Counter(actual) != Counter(expected):
        raise ValueError("junit_test_set_mismatch")
    for suite in root.iter():
        if suite.tag not in ("testsuite", "testsuites"):
            continue
        children = list(suite.iter("testcase"))
        measured = {"tests":len(children), **{k:sum(c.find(tag) is not None for c in children)
                    for k, tag in (("failures","failure"),("errors","error"),("skipped","skipped"))}}
        for field, number in measured.items():
            if field not in suite.attrib and suite.tag == "testsuites":
                continue
            value = suite.attrib.get(field, "")
            if not value.isdecimal() or int(value) != number:
                raise ValueError("junit_statistics_mismatch:"+field)
        if any(measured[k] for k in ("failures", "errors", "skipped")):
            raise ValueError("junit_unsuccessful_tests")
    return dict(tests=len(cases), failures=0, errors=0, skipped=0, junit_sha256=expected_sha)


def checked_file(base: Path, spec: dict) -> Path:
    relative = Path(spec["path"])
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise ValueError("evidence_path_escape")
    path = base / relative
    if any(p.is_symlink() for p in [path, *path.parents] if p != base.parent):
        raise ValueError("evidence_symlink")
    if not path.resolve().is_relative_to(base.resolve()) or sha(path) != spec["sha256"]:
        raise ValueError("evidence_hash_mismatch:"+str(relative))
    return path


def verify_scenario(path: Path) -> dict:
    row = read(path)
    name = row["scenario"]
    if name not in SCENARIOS:
        raise ValueError("unexpected_scenario")
    keys = ("branch_status", "candidate_requests", "final_requests", "tool_attempts", "native_steps", "parent_steps", "replan_executed")
    if (tuple(row[k] for k in keys) != SCENARIOS[name] or
            any(type(row[k]) is not type(expected) for k, expected in zip(keys, SCENARIOS[name]))):
        raise ValueError("scenario_oracle_mismatch:"+name)
    if type(row["source_count"]) is not int or type(row["sdk_fixture_sends"]) is not int or type(row["pairing_valid"]) is not bool:
        raise ValueError("scenario_count_types")
    if row["label"] is not None and type(row["label"]) is not int:
        raise ValueError("scenario_label_type")
    artifacts = {key:checked_file(path.parent, spec) for key,spec in row["artifacts"].items()}
    required = {"transport", "epr", "requests", "state", "runtime", "context", "checkpoint_binding", "quota", "source", "CONTINUE", "CONTINUE_RESULT"}
    if not required <= set(artifacts):
        raise ValueError("scenario_evidence_missing")
    epr, requests, transport = (read(artifacts[k]) for k in ("epr", "requests", "transport"))
    if epr["correction_requests"] != 0 or epr["fallback_used"] is not False:
        raise ValueError("scenario_retry_or_fallback")
    native = epr["budget"]
    state = read(artifacts["state"])["payload"]
    runtime = read(artifacts["runtime"])
    recovered = BranchBudget(agent=SimpleNamespace(step_number=state["agent"]["step_number"],
        memory=SimpleNamespace(steps=[deserialize_memory_step(s) for s in state["memory"]["steps"]])),
        model=SimpleNamespace(requests=[SimpleNamespace(**r) for r in requests]), runtime=None,
        checkpoint_id=epr["checkpoint_id"],source_consumed=native["source_consumed"],branch_started=0,
        steps=native["step_events"],final_dispatch_completed=native["final_dispatch_completed"])
    if recovered.steps_verified() != native["steps_verified"]:
        raise ValueError("claimed_step_integrity_mismatch")
    actual_tools = runtime["budget"]["tool_calls_used"]-epr["initial_budget"]["tool_calls_used"]
    if actual_tools != epr["tool_attempts"] or actual_tools != len(runtime["tool_history"])-native["source_consumed"]["tool_attempts"]:
        raise ValueError("scenario_runtime_tool_count_mismatch")
    if (epr["status"],epr["y"],epr["candidate_requests"],epr["final_answer_requests"],epr["tool_attempts"],native["branch_cost"]["agent_steps"]) != (
            row["branch_status"],row["label"],row["candidate_requests"],row["final_requests"],row["tool_attempts"],row["native_steps"]):
        raise ValueError("scenario_result_mismatch")
    counts = {phase:len(records) for phase,records in transport.items()}
    delegated = [r for r in requests if r["model_calls_used_after"] > r["model_calls_used_before"]]
    if row["source_count"] != 1 or counts.get("source") != 1 or counts.get("EPR",0) != len(delegated) or len(delegated) != row["candidate_requests"]+row["final_requests"]:
        raise ValueError("scenario_request_mismatch")
    if bool(counts.get("REPLAN")) != row["replan_executed"] or row["sdk_fixture_sends"] != counts.get("EPR",0):
        raise ValueError("scenario_replan_mismatch")
    binding = read(artifacts["checkpoint_binding"])
    if epr["baseline_next_input_hash"] != binding["source_prefix_hash"]:
        raise ValueError("scenario_source_prefix_mismatch")
    if verified_label(read(artifacts["CONTINUE_RESULT"])) != 1:
        raise ValueError("continue_verification_missing")
    if epr["source_unchanged"] is not True or epr["initial_hashes"] != binding["six_hashes"]:
        raise ValueError("scenario_checkpoint_mismatch")
    if read(artifacts["source"])["cost"]["model_requests"] != 1:
        raise ValueError("source_repeated")
    fatal = name in ("audit_failure", "cleanup_failure", "count_failure")
    expected_gate = "PAIRED_SINGLE_TASK_COMPLETE" if name == "valid" else "BLOCKED"
    if row["gate"] != expected_gate or row["pairing_valid"] != (name == "valid") or row["label"] != (1 if name == "valid" else None):
        raise ValueError("scenario_pairing_mismatch")
    if fatal:
        quota = read(artifacts["quota"])
        if "EPR" in artifacts or "REPLAN" in artifacts or not quota["stopped"] or "actual" in quota["claims"]["EPR"]:
            raise ValueError("fatal_scenario_settled_or_continued")
    else:
        if not {"EPR", "REPLAN", "REPLAN_RESULT"} <= set(artifacts):
            raise ValueError("phase_receipt_missing")
        receipt = read(artifacts["EPR"])
        if receipt["step_events"] != native["step_events"]:
            raise ValueError("scenario_parent_step_events_mismatch")
        branches = [read(artifacts["CONTINUE_RESULT"]),epr,read(artifacts["REPLAN_RESULT"])]
        if (len({r["workspace"] for r in branches}) != 3 or len({r["sqlite_inode"] for r in branches}) != 3
                or any(r["initial_hashes"] != binding["six_hashes"] or r["source_unchanged"] is not True
                       or r["initial_budget"] != epr["initial_budget"] or not r["resource_release"]["closed"]
                       or r["resource_release"]["cleanup_errors"] for r in branches)):
            raise ValueError("scenario_branch_isolation_mismatch")
        recomputed = summarize(branches,integrity=True)
        if recomputed["status"] != row["gate"] or recomputed["paired_analysis"] != row["paired_analysis"]:
            raise ValueError("scenario_outcome_mismatch")
        costs = receipt["cost"]
        observed_tokens = sum(r["prompt_tokens"]+r["completion_tokens"] for r in delegated)
        for dimension, actual in (("model_requests",len(delegated)),("tool_attempts",epr["tool_attempts"]),("joint_tokens",observed_tokens)):
            if (type(costs[dimension]) is not int or type(native["branch_cost"][dimension]) is not int
                    or costs[dimension] != actual or native["branch_cost"][dimension] != actual):
                raise ValueError("scenario_native_parent_cost_mismatch:"+dimension)
        actual_steps = len(delegated)+epr["tool_attempts"]
        if receipt["cost"]["agent_steps"] != row["parent_steps"] or actual_steps != row["native_steps"] or not native["steps_verified"]:
            raise ValueError("scenario_step_mismatch")
        for phase in ("source", "CONTINUE", "EPR", "REPLAN"):
            session = read(artifacts[phase])["session"]
            if not session["closed"] or session["failed"]:
                raise ValueError("scenario_session_not_closed")
        if row["paired_analysis"]["REPLAN"] != dict(binary_pair_count=1,rescue=0,harm=0):
            raise ValueError("independent_replan_pair_missing")
        expected_pair = dict(binary_pair_count=int(name=="valid"),rescue=0 if name=="valid" else None,harm=0 if name=="valid" else None)
        if row["paired_analysis"]["EPR"] != expected_pair:
            raise ValueError("invalid_epr_binary_pair")
    if name == "count_failure" and (native["steps_verified"] or len(delegated) != 1 or not epr.get("accounting_error")):
        raise ValueError("corrupt_step_not_detected")
    if name == "cleanup_failure":
        if not epr["resource_release"]["cleanup_errors"]:
            raise ValueError("cleanup_failure_not_observed")
    elif not epr["resource_release"]["closed"] or epr["resource_release"]["cleanup_errors"]:
        raise ValueError("scenario_resources_unreleased")
    if name == "audit_failure" and (epr["failure_category"] != "AUDIT_PERSISTENCE_FAILURE" or not epr.get("primary_exception")):
        raise ValueError("audit_primary_missing")
    if name == "valid":
        state = read(artifacts["state"])["payload"]
        turns = [r for r in native["step_events"] if r["role"] == "final"]
        memory = [s for s in state["memory"]["steps"] if s["type"] == "action" and s["is_final_answer"]]
        if not epr["verifier"]["passed"] or len(turns) != 1 or len(memory) != 1 or turns[0]["number"] != memory[0]["step_number"]:
            raise ValueError("final_answer_step_mismatch")
    if name in ("truncated", "over_budget") and "validator" in epr:
        raise ValueError("invalid_candidate_validated")
    if name == "truncated":
        if not {"provider","parsing"} <= set(artifacts):
            raise ValueError("truncation_audit_missing")
        provider = read(artifacts["provider"])
        parsing = read(artifacts["parsing"])
        if provider["finish_reason"] != "length" or provider["provider_usage"] != dict(prompt_tokens=7232,completion_tokens=960,total_tokens=8192) or provider["audit_request_id"] != parsing["audit_request_id"]:
            raise ValueError("truncation_usage_mismatch")
        events = [json.loads(line) for line in artifacts["context"].read_text().splitlines()]
        if not any(e["kind"]=="candidate_parse_failed" for e in events):
            raise ValueError("candidate_failure_event_missing")
    return row


def test_evidence(directory: Path, frozen: dict, freeze_sha: str) -> dict:
    if frozen["baseline"] != BASE or frozen["code_hashes"] != code_hashes():
        raise ValueError("test_code_binding_mismatch")
    if set(frozen["suites"]) != set(SUITES):
        raise ValueError("test_suite_membership_mismatch")
    suites = {}
    baseline = read(ROOT / "docs/phase2/audits/p2_d10c5_followup_baseline_tests.json")
    for name, files in SUITES.items():
        spec = frozen["suites"][name]
        if spec["files"] != files or spec["count"] != len(spec["nodeids"]) or digest(spec["nodeids"]) != spec["nodeids_sha256"]:
            raise ValueError("test_collection_binding_mismatch")
        if name in ("main", "provider") and spec["count"] != {"main":481,"provider":16}[name]:
            raise ValueError("baseline_suite_count_mismatch")
        if name in ("main", "provider") and spec["nodeids"] != baseline[name]["nodeids"]:
            raise ValueError("baseline_nodeids_mismatch")
        receipt = read(directory/name/"test_receipt.json")
        if name == "new" and receipt.get("main_receipt_sha256") != sha(directory/"main/test_receipt.json"):
            raise ValueError("new_suite_input_receipt_mismatch")
        if receipt["freeze_sha256"] != freeze_sha or receipt["exit_code"] != 0 or receipt["suite"] != name or receipt["code_hashes_sha256"] != digest(frozen["code_hashes"]) or receipt["nodeids_sha256"] != spec["nodeids_sha256"]:
            raise ValueError("test_receipt_binding_mismatch")
        suites[name] = validate_junit((directory/name/"junit.xml").read_bytes(),spec["nodeids"],receipt["junit_sha256"])
    summaries = sorted((directory/"main/pytest").glob("*/c5_scenario.json"))
    summaries = [p for p in summaries if not p.parent.is_symlink()]
    receipt = read(directory/"main/test_receipt.json")
    hashes = {p.relative_to(directory/"main").as_posix():sha(p) for p in summaries}
    if hashes != receipt["scenario_sha256"]:
        raise ValueError("scenario_summary_hash_mismatch")
    rows = [verify_scenario(p) for p in summaries]
    if Counter(r["scenario"] for r in rows) != Counter(SCENARIOS.keys()):
        raise ValueError("seven_scenario_membership_mismatch")
    return dict(suites=suites, scenarios=rows, freeze_sha256=freeze_sha, engineering_checks="PASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tests",type=Path)
    parser.add_argument("--freeze",type=Path)
    parser.add_argument("--bundle",type=Path)
    parser.add_argument("--profile",type=Path)
    parser.add_argument("--profile-sha256",help="optional transfer-integrity check; does not establish worker identity")
    parser.add_argument("--identity-observation",type=Path,help="explicitly use the code-pinned SSH continuity observation")
    parser.add_argument("--cpu-measurement",type=Path,help="pinned CPU observation for the frozen historical wires only")
    args = parser.parse_args()
    reasons, tests = [], None
    try:
        inventory = verify_inventory(ROOT/RUN)
        inputs = historical_inputs(ROOT)
    except (ValueError,OSError,KeyError) as exc:
        print(json.dumps(dict(status="BLOCKED",reasons=[str(exc)],research_dataset_eligible=False)))
        return
    if args.tests is None or args.freeze is None:
        reasons.append("frozen_test_evidence_required")
    else:
        try:
            tests = test_evidence(args.tests,read(args.freeze),sha(args.freeze))
        except (ValueError,OSError,KeyError,TypeError,ElementTree.ParseError) as exc:
            reasons.append("test_evidence:"+str(exc))
    meter = ContextMeter("UNBOUND_HISTORICAL_TOKENIZER",None)
    if getattr(args,"cpu_measurement",None) is not None:
        try:
            if args.bundle is not None or args.profile is not None:
                raise ValueError("ambiguous_context_measurement_backend")
            from risk_agent_epr.integration.cpu_calibration import load_cpu_meter
            meter = load_cpu_meter(ROOT,args.cpu_measurement)
        except (ValueError,OSError,KeyError,TypeError,ImportError) as exc:
            reasons.append("CPU_measurement:"+str(exc))
    elif args.bundle is not None and args.profile is not None:
        try:
            meter = meter_from_profile(ROOT,args.bundle,args.profile,args.profile_sha256,
                                        identity_observation=getattr(args,"identity_observation",None))
        except (ValueError,OSError,KeyError,ImportError) as exc:
            reasons.append("tokenizer_identity:"+str(exc))
    else:
        reasons.append("historical_tokenizer_identity_unavailable")
    try:
        measured = measure_options(inputs,meter)
        window = meter.inspect(inputs.option_b)
    except ContextBlocked as exc:
        window = exc.receipt
        measured = measure_options(inputs,ContextMeter("unavailable",None))
        reasons.append("context_budget:"+str(exc))
    except Exception as exc:
        measured,window = None,None
        reasons.append("context_render:"+type(exc).__name__)
    if not meter.historical_identity_verified or not meter.calibration_verified:
        reasons.append("historical_identity_and_12_request_calibration_required")
    expected_calibration = tuple((render_hash(wire), count) for wire, count in inputs.calibration)
    if (tuple((h,e) for h,e,_ in meter.calibration_records) != expected_calibration
            or any(e != actual for _,e,actual in meter.calibration_records)):
        reasons.append("historical_request_calibration_binding_required")
    try:
        if verify_inventory(ROOT/RUN) != inventory:
            reasons.append("C4_changed_during_audit")
    except (ValueError, OSError) as exc:
        reasons.append("C4_inventory_after:"+str(exc))
    report = dict(stage="P2-D10-C5_FOLLOWUP",baseline=BASE,
        status="BLOCKED" if reasons else "C5_OFFLINE_REPAIR_PASS_AWAITING_NEW_LIVE_AUTHORIZATION",
        reasons=reasons,tests=tests,c4_inventory=inventory,reconstructed_requests=len(inputs.calibration),
        context_options=measured,option_b_window=window,source_prefix_hash=inputs.compact["source_prefix_hash"],
        planning_projection_hash=digest(inputs.compact),historical_wire_schema_hash=digest(inputs.legacy["tools"]),
        tokenizer_calibration=[dict(request_index=i,wire_hash=h,expected_prompt_tokens=e,actual_prompt_tokens=a)
                               for i,(h,e,a) in enumerate(meter.calibration_records,1)],
        context_measurement_evidence=meter.measurement_evidence,
        identity_binding="C4_WITH_PINNED_SSH_CONTINUITY_OBSERVATION" if getattr(args,"identity_observation",None) or meter.measurement_evidence else "C4_ARCHIVE",
        identity_evidence_role="AUDITED_HISTORICAL_SSH_OBSERVATION",independent_server_attestation=False,
        calibration_scope="HISTORICAL_ENVIRONMENT_ONLY",future_live_worker_preflight_required=True,
        research_dataset_eligible=False,real_model_calls=0,real_http_requests=0,
        audit_performed_network_requests=0,real_network_requests=(meter.measurement_evidence or {}).get("ssh_connections",0),
        production_nonce_claims=0)
    print(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False))


if __name__ == "__main__":
    main()
