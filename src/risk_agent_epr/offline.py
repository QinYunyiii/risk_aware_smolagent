"""Offline-only artifact assembly and schema validation, with network disabled."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

from .evaluation import evaluate_historical, evaluate_synthetic, metrics, oracle_table
from .fixtures import fixture_suite
from .history import replay
from .models import canonical, digest

FILENAMES = {
    "evidence": "p2_d10b_evidence_ledger_fixtures.json",
    "obligations": "p2_d10b_obligation_ledger_fixtures.json",
    "candidates": "p2_d10b_candidate_plan_fixtures.json",
    "results": "p2_d10b_validator_results.json",
    "metrics": "p2_d10b_epr_metrics.json",
}
BASE_COMMIT = "1ed8dd56e0dd61b9e06f08c9fc446293030e1594"


def install_offline_guard(root: Path) -> None:
    allowed_validator = (root/"scripts/validate_p2_d10b_json.py").resolve()
    def guard(event, args):
        if event.startswith("socket."):
            raise RuntimeError("D10B forbids every socket/DNS operation")
        if event == "subprocess.Popen":
            argv = args[1]
            if not (isinstance(argv, (list, tuple)) and len(argv) == 2
                    and Path(argv[1]).resolve() == allowed_validator and Path(argv[0]).name.startswith("python")):
                raise RuntimeError("D10B allows only its local JSON Schema validator subprocess")
    sys.addaudithook(guard)


def schema_validate(root: Path, documents: list[dict]) -> dict:
    executable = sys.executable if importlib.util.find_spec("jsonschema") else "/usr/bin/python3"
    payload = dict(schema=json.loads((root/"schemas/p2_d10b_epr_schema_v1.json").read_text()), documents=documents)
    result = subprocess.run([executable, str(root/"scripts/validate_p2_d10b_json.py")], input=canonical(payload),
                            capture_output=True, text=True, check=False)
    if result.returncode:
        raise ValueError("EPR schema validation failed: "+result.stderr[-3000:])
    return dict(json.loads(result.stdout), interpreter=executable)


def bindings(root: Path) -> dict:
    paths = ["docs/phase2/p2_d10a_harm_mechanism_audit.md",
             "docs/phase2/p2_d10a_evidence_preserving_replanning_design.md",
             "schemas/p2_d10a_deliverables_v1.schema.json", "configs/p2_d9_budget_plan_v1.yaml"]
    paths += [f"docs/phase2/audits/p2_d10a_{s}.json" for s in (
        "harm_case_matrix", "control_comparison", "evidence_preservation", "failure_mechanism_summary")]
    return {p: hashlib.sha256((root/p).read_bytes()).hexdigest() for p in paths}


def source_bindings(root: Path) -> dict:
    files = list((root/"src/risk_agent_epr").glob("*.py"))
    files += [root/"scripts"/n for n in ("run_p2_d10b_epr_offline.py", "validate_p2_d10b_json.py", "build_p2_d10b_schema.py")]
    files += [root/"schemas/p2_d10b_epr_schema_v1.json"]
    files += sorted((root/"tests").glob("test_p2_d10b*.py"))
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}


def build(root: Path, private: Path) -> dict[str, dict]:
    fixtures = fixture_suite()
    oracles = oracle_table(fixtures)
    lock = private/"fixture_oracle_lock.json"
    lock.parent.mkdir(parents=True, exist_ok=True)
    if lock.exists():
        if json.loads(lock.read_text())["oracles"] != oracles:
            raise ValueError("Fixture oracles changed after freezing; create a new versioned audit, never rewrite the lock")
    else:
        with lock.open("x") as handle:
            handle.write(json.dumps(dict(oracles=oracles, oracle_sha256=digest(oracles),
                scope="Synthetic structural oracles frozen before this evaluation; not historical outcome labels"), indent=2)+"\n")
    evidence, obligations, candidates, synthetic_predictions = evaluate_synthetic(fixtures)
    prefixes, paths, history_predictions, integrity = replay(root)
    # A persisted hash-bound record exists before Evaluation opens outcomes.
    frozen = dict(history_predictions=history_predictions, prediction_hash=digest(history_predictions),
                  synthetic_oracle_hash=digest(oracles), no_labels_used_by_algorithm=True)
    snapshot = private/("predictions_frozen_"+digest(frozen)[:16]+".json")
    if snapshot.exists():
        if canonical(json.loads(snapshot.read_text())) != canonical(frozen):
            raise ValueError("Prediction freeze collision")
    else:
        with snapshot.open("x") as handle:
            handle.write(json.dumps(frozen, indent=2, ensure_ascii=False)+"\n")
    history_evaluation = evaluate_historical(root, history_predictions, frozen["prediction_hash"])
    scores = metrics(fixtures, synthetic_predictions, history_evaluation)
    if scores["fixture_oracle_matches"] != scores["fixture_count"]:
        raise ValueError("A predefined fixture oracle failed; no PASS artifacts published")
    common = dict(schema_version="p2_d10b_epr_v1", analysis="P2-D10-B", base_commit=BASE_COMMIT,
        status="D10B_COMPLETE_OFFLINE_PASS", research_dataset_eligible=False,
        experiment_operations={k: 0 for k in ("SSH", "authenticated_GET", "Qwen", "Source", "Checkpoint", "Restore", "CONTINUE", "RETRY", "REPLAN", "GPU", "training")},
        GitHub_delivery_separate=True, raw_historical_payloads_exported=False, input_artifact_hashes=bindings(root),
        algorithm_source_hashes=source_bindings(root))
    docs = {
        "evidence": dict(common, document_type="evidence_ledger_fixtures", synthetic=evidence, historical_prefixes=prefixes, protected_history=integrity),
        "obligations": dict(common, document_type="obligation_ledger_fixtures", synthetic=obligations,
            historical_prefixes=[dict(checkpoint_id=p["checkpoint_id"], source_prefix_hash=p["source_prefix_hash"], snapshot=p["obligations"]) for p in prefixes]),
        "candidates": dict(common, document_type="candidate_plan_fixtures", oracle_table_sha256=digest(oracles), synthetic=candidates,
            historical_paths=paths, original_verbal_plans="UNKNOWN_NOT_RECORDED"),
        "results": dict(common, document_type="validator_results", synthetic=synthetic_predictions, historical_predictions=history_predictions,
            prediction_freeze=dict(path=snapshot.relative_to(root).as_posix(), prediction_hash=frozen["prediction_hash"]), historical_evaluation=history_evaluation),
        "metrics": dict(common, document_type="epr_metrics", metrics=scores,
            limitations=["Hand-authored regression fixtures test implemented rules, not unseen Agent recovery",
                "Historical cases selected using already-known outcomes; 9 action comparisons share 7 CP",
                "18 frozen matches reuse 10 control CP; no rematching or independent sample claim",
                "Only exact supported public goal forms are decomposed; unsupported API/logic goals stay UNKNOWN",
                "File checks do not prove exhaustive discovery; final enumeration remains UNKNOWN",
                "Observed recovered tool errors can be rejected path segments despite native task success",
                "No freshness authority or full task truth follows from TOOL_REPORTED/local relation checks",
                "vLLM runtime package version UNKNOWN; research eligibility remains false"]),
    }
    schema_validate(root, list(docs.values()))
    check_consistency(root, docs)
    return docs


def check_consistency(root: Path, docs: dict[str, dict]) -> dict:
    evidence, result, candidates, score = docs["evidence"], docs["results"], docs["candidates"], docs["metrics"]["metrics"]
    assert all(d["input_artifact_hashes"] == bindings(root) for d in docs.values())
    assert all(d["algorithm_source_hashes"] == source_bindings(root) for d in docs.values())
    assert all(not any(d["experiment_operations"].values()) and not d["research_dataset_eligible"] for d in docs.values())
    assert evidence["protected_history"]["all_match"] and evidence["protected_history"]["members"] == 5552
    assert len(evidence["historical_prefixes"]) == 16
    oracles = [r["oracle"] for r in candidates["synthetic"]]
    assert digest(oracles) == candidates["oracle_table_sha256"]
    assert len(result["synthetic"]) == score["fixture_count"] == score["fixture_oracle_matches"]
    assert all(r["oracle_match"] for r in result["synthetic"])
    history = result["historical_evaluation"]
    assert digest(result["historical_predictions"]) == history["prediction_hash_before_labels"]
    assert len(history["harm_comparisons"]) == 9 and history["unique_harm_checkpoints"] == 7
    assert history["control_match_count"] == 18 and history["unique_control_checkpoints"] == 10
    prefixes = {p["checkpoint_id"]: p["source_prefix_hash"] for p in evidence["historical_prefixes"]}
    for path in candidates["historical_paths"]:
        assert path["source_prefix_hash"] == prefixes[path["checkpoint_id"]]
        assert path["candidate_kind"] == "OBSERVED_ACTION_PATH_NOT_A_VERBAL_PLAN"
    assert len(history["source_coincidence_negatives"]) == 2
    assert all(s["check"]["decision"] == "REJECT" for s in history["source_coincidence_negatives"])
    assert score["real_EPR_rollouts"] == 0 and score["EPR_recovery_success_rate"] is None
    return dict(status="PASS", historical_prefixes=16, history_files=5552,
                synthetic_fixtures=score["fixture_count"], no_label_or_future_backfill=True)
