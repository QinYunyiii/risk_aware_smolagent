"""Reproduce D8 design documents only. No provider, runner or task rendering.

This is deliberately separate from production admission. All instances remain
unrendered proposals, even when design consistency checks pass.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import itertools
import json
from pathlib import Path
import random
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
BASE = "02a811a718a2de77a37f93c785ab543f25319cf3"
STATUS = "PROPOSED_NOT_APPROVED_NOT_EXECUTABLE"
SEED = 20261208
ACTIONS = ("CONTINUE", "RETRY", "REPLAN")
DOC = "docs/phase2/"
MANIFEST = DOC + "audits/p2_d8_task_cohort_manifest_v1.json"
SAMPLING = "configs/p2_d8_checkpoint_sampling_plan_v1.yaml"
FEATURES = DOC + "audits/p2_d8_feature_label_schema_v1.json"
BUDGET = "configs/p2_d8_budget_plan_v1.yaml"
REGISTRY = "configs/answer_contracts_v1.json"
DOMAINS: dict[str, list[str]] = {
    "data_analysis": ["data_crossledger_balance", "data_groupmean_count_gate",
        "data_twostage_threshold_total", "data_crossfile_unit_reconcile",
        "data_dualpredicate_groupmean", "data_groupcount_mean_consistency"],
    "file_retrieval": ["file_manifest_report_crosscheck", "file_version_conflict_evidence",
        "file_owner_scope_reconcile", "file_reference_chain_endpoints",
        "file_twoquery_evidence_intersection", "file_casefold_reference_verify"],
    "calculation_logic": ["logic_two_conversion_reconcile", "logic_piecewise_unit_budget",
        "logic_scaled_piecewise_chain", "logic_dimensioned_total_chain",
        "logic_equivalent_expression_reconcile", "logic_conservation_split_chain"],
    "api_workflow": ["api_inventory_order_route", "api_order_dependency_readback",
        "api_dispatch_ack_readback", "api_cancel_conflict_readback",
        "api_unacknowledged_transition_audit", "api_no_progress_state_compare"],
}
FAULTS = ("F0_NO_FAULT", "F1_TIMEOUT", "F2_API_503", "F3_INVALID_ARGUMENT",
          "F4_STALE_OBSERVATION", "F5_REPEATED_ACTION", "F6_PARTIAL_FAILURE")
# The target is a scheduled injection site, NOT a prescribed model plan.
TARGETS = {
    "data_crossledger_balance": "read_csv", "data_groupmean_count_gate": "read_csv",
    "data_twostage_threshold_total": "read_csv", "data_crossfile_unit_reconcile": "read_csv",
    "data_dualpredicate_groupmean": "filter_data", "data_groupcount_mean_consistency": "read_csv",
    "file_manifest_report_crosscheck": "read_file", "file_version_conflict_evidence": "read_file",
    "file_owner_scope_reconcile": "read_file", "file_reference_chain_endpoints": "read_file",
    "file_twoquery_evidence_intersection": "search_paths", "file_casefold_reference_verify": "list_files",
    "logic_two_conversion_reconcile": "unit_converter", "logic_piecewise_unit_budget": "unit_converter",
    "logic_scaled_piecewise_chain": "calculator", "logic_dimensioned_total_chain": "unit_converter",
    "logic_equivalent_expression_reconcile": "calculator", "logic_conservation_split_chain": "calculator",
    "api_inventory_order_route": "get_order", "api_order_dependency_readback": "get_order",
    "api_dispatch_ack_readback": "update_order", "api_cancel_conflict_readback": "get_order",
    "api_unacknowledged_transition_audit": "update_order", "api_no_progress_state_compare": "get_order",
}
PILOT = [
    ("data_crossledger_balance", 0), ("data_twostage_threshold_total", 1),
    ("data_dualpredicate_groupmean", 3), ("file_manifest_report_crosscheck", 0),
    ("file_reference_chain_endpoints", 2), ("file_casefold_reference_verify", 5),
    ("logic_two_conversion_reconcile", 0), ("logic_scaled_piecewise_chain", 1),
    ("logic_equivalent_expression_reconcile", 3), ("api_inventory_order_route", 0),
    ("api_cancel_conflict_readback", 4), ("api_unacknowledged_transition_audit", 6),
]
TOTAL = {"model_requests": 10, "joint_tokens": 50000, "tool_attempts": 12,
         "agent_steps": 10, "wall_seconds": 900}
SOURCE = {"model_requests": 3, "joint_tokens": 27648, "tool_attempts": 6,
          "agent_steps": 3, "wall_seconds": 180}
HISTORY = [
    DOC + "daily_reports/p2_d7_separated_single_positive_20261207_001_report.md",
    DOC + "audits/p2_d7_separated_single_positive_20261207_001_results.json",
    DOC + "daily_reports/p2_d6_b2_retry_20261205_01_report.md",
    DOC + "audits/p2_d6_b2_retry_20261205_01_results.json",
    DOC + "audits/exploratory_expansion48_20261207_001_results.json",
    DOC + "audits/p2_d7_failure_taxonomy.json",
    DOC + "daily_reports/p2_d5_day_1_checkpoint_applicability_audit.md",
]
SOURCES = [REGISTRY, "configs/formal_intervention_expansion_v1.yaml",
    "src/risk_agent/benchmark/intervention_expansion_generator.py",
    "src/risk_agent/benchmark/intervention_expansion_verifier.py",
    "src/risk_agent/collection/formal_faults.py",
    "src/risk_agent/intervention/model_backed_actions.py",
    "src/risk_agent/intervention/model_backed_safety.py",
    "src/risk_agent/intervention/model_backed_runner.py",
    "src/risk_agent/faults/safety.py", "scripts/collect_worker1_identity.py",
    "src/risk_agent/collection/separated_identity_preflight.py",
    DOC + "audits/p2_d7_separated_identity_manifest.json"]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def common() -> dict[str, Any]:
    return {"status": STATUS, "approved": False, "executable": False,
        "execution_entrypoint": None, "run_id": None, "research_dataset_eligible": False}


def slot(kind: str, fault: int, ordinal: int, index: int, cohort: str,
         registry: dict[str, Any]) -> dict[str, Any]:
    domain = next(d for d, kinds in DOMAINS.items() if kind in kinds)
    template = "iexp_" + kind
    evidence = registry["templates"][template]
    if evidence["public_evidence"]["domain"] != domain:
        raise ValueError("tool_evidence_domain_mismatch")
    mode = None
    target = TARGETS[kind]
    if kind == "api_cancel_conflict_readback" and fault == 6:
        target, mode = "update_order", "committed"
    elif fault == 6:
        mode = "not_committed" if ordinal in (3, 4) else "unknown"
    public_sources = evidence["public_evidence"]["tool_sources"]
    if target not in {s["function"] for s in public_sources}:
        raise ValueError("target_without_public_tool_evidence")
    return {
        "task_id": f"d8{'p' if cohort == 'pilot12' else 'e'}_{kind}_{ordinal:03}",
        "template_id": template, "domain": domain, "cohort_id": "p2_d8_" + cohort + "_v1",
        "split_role": "train_development_exploratory", "instance_ordinal": ordinal,
        "instance_seed": SEED * 1000 + (index if cohort == "pilot12" else 100 + index),
        "instance_parameter_n": (1000 if cohort == "pilot12" else 2000) + index,
        "instance_rendering": "PENDING_EXPLICIT_N_RENDERER_NOT_LEGACY_SEED_MOD_100",
        "planned_fault": {"fault_type": FAULTS[fault], "target_tool": target,
            "call_indices": [] if fault == 0 else [1],
            "f6_internal_mode_audit_only": mode,
            "f5_variant": "visible_no_progress_without_execution" if fault == 5 else None,
            "f4_stale_row_source": "public_initial_fixture_not_expected" if fault == 4 else None,
            "concrete_parameters_sha256": None},
        "timeout_503_retry_candidate_only": fault in (1, 2),
        "actual_retry_applicable": None, "actual_retry_safe": None,
        "tool_evidence": public_sources, "existing_answer_schema_sha256": hashlib.sha256(
            json.dumps(evidence["schema"], sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "rendered_task_sha256": None, "public_prompt_sha256": None,
        "fixture_sha256": None, "actual_checkpoint_id": None,
        "source_attempts_max": 1, "primary_checkpoints_max": 1,
        "rollouts_per_applicable_action": 1, "automatic_retries": 0,
    }


def schedule(rows: list[dict[str, Any]], cohort: str) -> None:
    """Freeze orders without labels. Equal six-permutation counts globally."""
    rng = random.Random(SEED + (0 if cohort == "pilot12" else 1))
    permutations = list(itertools.permutations(ACTIONS))
    if cohort == "pilot12":
        orders = permutations * 2
        rng.shuffle(orders)
        # 6/6 workers; each domain has representation on each worker.
        for index, row in enumerate(rows):
            row["branch_order"] = list(orders[index])
            row["worker_id"] = f"worker-{index % 2}"
    else:
        for domain in DOMAINS:
            group = [r for r in rows if r["domain"] == domain]
            orders = permutations * 2
            rng.shuffle(orders)
            for index, row in enumerate(group):
                row["branch_order"] = list(orders[index])
                row["worker_id"] = f"worker-{index % 2}"
    epochs = []
    for worker in ("worker-0", "worker-1"):
        group = [r for r in rows if r["worker_id"] == worker]
        rng.shuffle(group)
        for offset in range(0, len(group), 6):
            block = group[offset:offset + 6]
            epoch = f"{cohort}_{worker}_epoch_{offset // 6 + 1:02}"
            epochs.append((epoch, block))
    rng.shuffle(epochs)
    position = 0
    for epoch, block in epochs:
        for row in block:
            position += 1
            row["source_order"] = position
            row["identity_epoch"] = epoch


def cohorts(registry: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    pilot = [slot(k, f, 3, i, "pilot12", registry) for i, (k, f) in enumerate(PILOT, 1)]
    extension = []
    index = 0
    matrix = [(0, 0), (0, 1), (1, 1), (2, 2), (3, 3), (5, 5)]
    api_matrix = [(0, 0), (0, 1), (2, 3), (4, 6), (6, 6), (5, 5)]
    for domain, kinds in DOMAINS.items():
        for kind, faults in zip(kinds, api_matrix if domain == "api_workflow" else matrix, strict=True):
            for ordinal, fault in zip((4, 5), faults, strict=True):
                index += 1
                extension.append(slot(kind, fault, ordinal, index, "extension48", registry))
    result = {"pilot12": pilot, "extension48": extension}
    for cohort, rows in result.items():
        schedule(rows, cohort)
    fold_rng = random.Random(SEED + 2)
    folds = {}
    for kinds in DOMAINS.values():
        shuffled = list(kinds)
        fold_rng.shuffle(shuffled)
        folds.update({"iexp_" + kind: fold for fold, kind in enumerate(shuffled)})
    for row in pilot:
        row["template_cv_fold"] = None
    for row in extension:
        row["template_cv_fold"] = folds[row["template_id"]]
    return result


def cap(tasks: int, branches: int) -> dict[str, int]:
    # Every captured task has >=1 model request, tool attempt and agent step.
    # No defensible positive lower bound for tokens or wall time is assumed.
    duplicate_prefixes = branches - tasks
    return {"source_attempts": tasks, "branch_slots": branches,
        "model_requests": 10 * branches - duplicate_prefixes,
        "joint_tokens": 50000 * branches, "tool_attempts": 12 * branches - duplicate_prefixes,
        "agent_steps": 10 * branches - duplicate_prefixes, "agent_wall_seconds": 900 * branches}


def budgets(groups: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    plans = {}
    for name, rows in groups.items():
        n = len(rows)
        candidates = sum(r["timeout_503_retry_candidate_only"] for r in rows)
        epochs = n // 6
        hard = cap(n, 3 * n)
        hard.update(completion_tokens_upper=hard["model_requests"] * 1024,
            prompt_tokens_upper=hard["joint_tokens"])
        plans[name] = {"hard_authorization_ceiling": hard,
            "conditional_only_if_retry_at_planned_transients": cap(n, 2 * n + candidates),
            "empirical_expected_cost": "UNKNOWN",
            "actual_retry_applicable": None, "planned_timeout_503_candidates": candidates,
            "identity_epochs": epochs, "max_cp_per_identity_epoch": 6,
            "readonly_ssh_max": epochs + n, "authenticated_get_max": n,
            "identity_preparation_seconds_max": epochs * 14400,
            "fresh_cp_preflight_seconds_max": n * 150,
            "cp_control_seconds_max": n * 3000,
            "cohort_wall_seconds_max": epochs * 14400 + n * 3000,
            "weight_hash_read_bytes_max": epochs * 16381550382,
            "metadata_qualification_ssh_included": False,
        }
    return {**common(), "schema_version": 1, "derived_from_original_task_limits": TOTAL,
        "source_phase_subcap": SOURCE, "minimum_remaining_per_branch":
            {key: TOTAL[key] - SOURCE[key] for key in TOTAL},
        "per_request": {"max_context_tokens": 8192, "max_completion_tokens": 1024,
            "timeout_seconds": 120, "seed": 20261118, "temperature": 0.0,
            "enable_thinking": False, "model_id": "Qwen/Qwen3-8B"},
        "physical_cost_formula": "source + sum(branch_delta) <= a*B - (a-1)*source",
        "source_cost_counted_once": True, "runtime_counters_reset_on_restore": False,
        "equal_initial_remaining_for_all_actions": True, "child_ledgers_independent": True,
        "cohort_physical_ledger_required": True, "unknown_usage_conservative_reservation": True,
        "unused_reservation_authorizes_extra_rollouts": False,
        "identity_epoch_proposal": {"implemented_and_accepted": False,
            "receipt_cp_allowlist_required": True, "per_cp_persistent_nonce_required": True,
            "cp_admission_max_receipt_age_seconds": 600, "receipt_lifetime_seconds": 3600,
            "minimum_validity_remaining_at_admission_seconds": 3000,
            "automatic_refresh_on_expiry": False, "automatic_retry": False,
            "expiry_policy": "STOP_PRESERVE_PARTIAL_NO_REPLACEMENT"},
        "plans": plans,
        "additional_metadata_probe_proposal": {"ssh_max": 1, "timeout_seconds": 20,
            "weight_reads": 0, "http_requests": 0, "separate_authorization_required": True}}


def sampling() -> dict[str, Any]:
    return {**common(), "protocol_id": "p2-d8-public-primary-cp-v1", "seed": SEED,
        "scope": "new_D8_instances_only_no_historical_rewrites", "primary_cp_max": 1,
        "source_stops_after_capture": True, "future_labels_for_selection": False,
        "boundary": "settled_nonterminal_ActionStep_tool_batch_before_next_model_request",
        "priority": ["first_public_tool_error", "first_public_repeat_or_visible_no_progress",
            "first_boundary_with_at_least_3_completed_business_tool_attempts"],
        "repeat_definition": "same_tool_and_canonical_public_args_and_observation_hash_seen_twice",
        "source_cap": SOURCE, "source_total_cap": TOTAL,
        "all_boundary_triggers_recorded_before_priority_tie_break": True,
        "batch_partial_capture_allowed": False, "parallel_tool_batch_fully_reserved_first": True,
        "missing_cp": "NO_CP_WITH_REASON_NO_REPLACEMENT",
        "source_final_before_cp": "SOURCE_TERMINAL_NO_CP_NOT_A_CONTINUE_LABEL",
        "branch_order_manifest_field": "branch_order", "order_randomization_seed": SEED,
        "skipped_action_preserves_relative_order": True,
        "branch_order_six_permutations_balanced_globally": True,
        "independent_restore_for_each_applicable_action": True,
        "pin_source_worker_for_all_branches": True,
        "retry_public_predicate": "model_backed_actions.public_retry_target",
        "retry_scope": ["unambiguous_latest_single_timeout", "unambiguous_latest_single_503"],
        "f6_internal_not_committed_is_not_public_retry_applicability": True,
        "feature_cutoff": "immutable_checkpoint_event_sequence_before_action_delta"}


def features() -> dict[str, Any]:
    specs = [
        ("completed_agent_steps", "integer", "public ActionStep prefix", "count completed ActionSteps"),
        ("business_tool_attempts", "integer", "public tool-call prefix", "count attempted business calls"),
        ("distinct_tools", "integer", "public tool-call prefix", "number of distinct tool names"),
        ("public_error_count", "integer", "public errors prefix", "count visible errors"),
        ("timeout_count", "integer", "public errors prefix", "count exact public Timeout markers"),
        ("http503_count", "integer", "public errors prefix", "count exact public 503 markers"),
        ("invalid_argument_count", "integer", "public errors prefix", "count public invalid-argument messages"),
        ("visible_no_progress_count", "integer", "public observations prefix", "count visible No progress markers"),
        ("same_argument_repeats", "integer", "public call arguments prefix", "count duplicates of canonical tool+args"),
        ("same_observation_repeats", "integer", "public observation prefix", "count duplicate tool+args+observation hashes"),
        ("steps_since_public_error", "integer", "public ActionSteps prefix", "distance to last visible error; null if absent"),
        ("last_tool", "string", "public last tool-call", "tool name; null when absent"),
        ("last_tool_readonly", "boolean", "public tool schema", "registered public operation class"),
        ("last_batch_call_count", "integer", "public last ActionStep", "number of tool calls in latest settled batch"),
        ("unique_failed_call", "boolean", "public history", "single uniquely identified latest failed call"),
        ("public_retry_applicable", "boolean", "public predicate", "existing Timeout/503 predicate, no internal safety data"),
        ("requests_used", "integer", "prefix request ledger", "observed requests consumed before checkpoint"),
        ("joint_tokens_used", "integer", "prefix provider usage ledger", "prefix prompt+completion usage only"),
        ("requests_remaining", "integer", "public configured limits and prefix ledger", "10 minus prefix requests"),
        ("joint_tokens_remaining", "integer", "public configured limits and prefix ledger", "50000 minus prefix joint tokens"),
        ("tool_attempts_remaining", "integer", "public configured limits and prefix ledger", "12 minus prefix attempts"),
        ("baseline_input_tokens", "integer", "baseline canonical model input", "same pinned tokenizer estimate; null if unavailable"),
        ("public_history_chars", "integer", "public message prefix", "canonical public message character count"),
        ("capture_reason", "string", "public capture event", "registered public trigger category"),
        ("domain", "string", "public task domain", "domain category; preregistered ablation without domain"),
    ]
    outcome = {"type": "object", "required": ["applicability", "safety", "outcome_type", "y", "cost", "budget_exhaustion_kind"],
        "additionalProperties": False, "properties": {
            "applicability": {"enum": ["APPLICABLE", "NOT_APPLICABLE", "UNKNOWN"]},
            "safety": {"enum": ["ALLOWED", "VETO", "NOT_EVALUATED", "UNKNOWN"]},
            "outcome_type": {"enum": ["SUCCESS", "MODEL_PLANNING_FAILURE", "TOOL_EXECUTION_FAILURE",
                "VERIFICATION_FAILURE", "BUDGET_EXHAUSTION", "NOT_APPLICABLE", "SAFETY_VETO",
                "INFRASTRUCTURE_CENSORING", "INTEGRITY_STOP", "NOT_RUN"]},
            "y": {"type": ["integer", "null"], "enum": [0, 1, None]},
            "budget_exhaustion_kind": {"enum": [None, "MODEL_REQUEST_LIMIT_EXHAUSTION",
                "JOINT_TOKEN_LIMIT", "TOOL_ATTEMPT_LIMIT", "AGENT_STEP_LIMIT", "TASK_WALL_LIMIT", "CONTEXT_LIMIT"]},
            "cost": {"type": ["object", "null"], "required": ["prompt_tokens", "completion_tokens", "joint_tokens",
                "model_requests", "tool_attempts", "recovery_latency_seconds"], "additionalProperties": False,
                "properties": {k: {"type": [t, "null"], "minimum": 0} for k, t in [
                    ("prompt_tokens", "integer"), ("completion_tokens", "integer"), ("joint_tokens", "integer"),
                    ("model_requests", "integer"), ("tool_attempts", "integer"), ("recovery_latency_seconds", "number")]}}},
        "allOf": [
            {"if": {"properties": {"outcome_type": {"const": "SUCCESS"}}},
                "then": {"properties": {"y": {"const": 1}, "applicability": {"const": "APPLICABLE"}, "safety": {"const": "ALLOWED"}}}},
            {"if": {"properties": {"outcome_type": {"enum": ["MODEL_PLANNING_FAILURE", "TOOL_EXECUTION_FAILURE", "VERIFICATION_FAILURE", "BUDGET_EXHAUSTION"]}}},
                "then": {"properties": {"y": {"const": 0}, "applicability": {"const": "APPLICABLE"}, "safety": {"const": "ALLOWED"}}}},
            {"if": {"properties": {"outcome_type": {"enum": ["NOT_APPLICABLE", "SAFETY_VETO", "INFRASTRUCTURE_CENSORING", "INTEGRITY_STOP", "NOT_RUN"]}}},
                "then": {"properties": {"y": {"type": "null"}}}},
            {"if": {"properties": {"outcome_type": {"const": "SAFETY_VETO"}}},
                "then": {"properties": {"safety": {"const": "VETO"}}}},
            {"if": {"properties": {"outcome_type": {"const": "NOT_APPLICABLE"}}},
                "then": {"properties": {"applicability": {"const": "NOT_APPLICABLE"}}}},
            {"if": {"properties": {"outcome_type": {"const": "BUDGET_EXHAUSTION"}}},
                "then": {"properties": {"budget_exhaustion_kind": {"type": "string"}}},
                "else": {"properties": {"budget_exhaustion_kind": {"type": "null"}}}},
        ]}
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **common(),
        "title": "D8 checkpoint feature provenance and paired outcome design",
        "type": "object", "required": ["checkpoint_id", "prefix_end_sequence", "X_t", "actions"],
        "additionalProperties": False,
        "properties": {"checkpoint_id": {"type": "string"}, "prefix_end_sequence": {"type": "integer", "minimum": 0},
            "X_t": {"type": "object", "additionalProperties": False,
                "required": [s[0] for s in specs],
                "properties": {name: {"type": [typ, "null"]} for name, typ, _, _ in specs}},
            "actions": {"type": "object", "required": list(ACTIONS), "additionalProperties": False,
                "properties": {a: {"$ref": "#/$defs/action_outcome"} for a in ACTIONS}}},
        "$defs": {"action_outcome": outcome},
        "feature_provenance": {name: {"source": source, "definition": definition,
            "availability": "PROPOSED_EXTRACTION_NOT_ACCEPTED", "cutoff": "<= prefix_end_sequence"}
            for name, _, source, definition in specs},
        "provenance_sidecar_required": ["task_id", "template_id", "cohort_id", "event_ids", "source_artifact_hashes",
            "feature_extractor_commit", "feature_extractor_hash", "checkpoint_six_hashes"],
        "provenance_sidecar_is_not_X": True,
        "forbidden_predictors": ["expected", "reference_steps", "verifier_result", "future_trajectory",
            "hidden_fault_type", "hidden_commit_status", "internal_safety_receipt", "worker_id", "gpu_id",
            "task_id", "template_id", "instance_seed", "wall_timestamp", "future_rescue_or_harm"],
        "paired_derived_labels": {"Y_continue": "actions.CONTINUE.y", "Y_retry": "actions.RETRY.y",
            "Y_replan": "actions.REPLAN.y", "Rescue_a": "C.y == 0 and a.y == 1 on complete eligible pairs only",
            "Harm_a": "C.y == 1 and a.y == 0 on complete eligible pairs only",
            "Token_Cost_a": "branch delta only, source separate", "Recovery_Latency_a": "restore start to verifier end"},
        "missing_is_zero": False, "fit_or_training_authorized": False}


def build(root: Path = ROOT) -> dict[str, dict[str, Any]]:
    registry = json.loads((root / REGISTRY).read_text())
    groups = cohorts(registry)
    sampling_doc, feature_doc, budget_doc = sampling(), features(), budgets(groups)
    outputs = {SAMPLING: sampling_doc, FEATURES: feature_doc, BUDGET: budget_doc}
    generated_hashes = {name: hashlib.sha256(serialize(name, value)).hexdigest() for name, value in outputs.items()}
    deps = HISTORY + SOURCES + ["scripts/design_p2_d8.py",
        DOC + "p2_d8_experiment_protocol_v1.md", DOC + "p2_d8_statistical_analysis_plan_v1.md"]
    manifest = {**common(), "schema_version": 1, "baseline_commit": BASE,
        "design_date": "2026-12-08", "timezone": "Asia/Shanghai", "seed": SEED,
        "scope": "12_new_engineering_pilot_attempts_PLUS_48_new_extension_attempts",
        "shared_historical_template_clusters": 24, "planned_source_attempts_total": 60,
        "pilot_pooled_into_extension_primary_analysis": False,
        "validation_summary_exposure_disclosure_retained": True,
        "validation_test_labels_used_for_this_design": False,
        "current_vllm_version": "UNKNOWN", "worker_gpu_mapping": None,
        "dependencies_sha256": {path: digest(root / path) for path in deps},
        "generated_dependencies_sha256": generated_hashes,
        "cohorts": {name: {"planned_source_attempts": len(rows),
            "target_cp_not_guaranteed": len(rows), "actual_cp": None,
            "templates": len({r['template_id'] for r in rows}),
            "domain_counts": dict(Counter(r["domain"] for r in rows)),
            "fault_counts": dict(Counter(r["planned_fault"]["fault_type"] for r in rows)),
            "worker_counts": dict(Counter(r["worker_id"] for r in rows)),
            "planned_timeout_503_candidates_not_observed_retry": sum(r["timeout_503_retry_candidate_only"] for r in rows),
            "actual_retry_applicable": None, "tasks": rows} for name, rows in groups.items()},
        "stage_readiness": "BLOCKED_FOR_LIVE_EXECUTION",
        "unbound_until_acceptance": ["new_task_prompt_fixture_and_instance_hashes", "D8_production_batch_admission",
            "typed_contract_three_action_offline_E2E", "identity_epoch_allowlist_and_nonce_E2E",
            "budget_child_and_parent_accounting_E2E", "fresh_worker_identity_and_TLS", "explicit_cohort_authorization"],
        "report_binding": "preflight report is a post-check narrative bound by delivery commit; no circular hash"}
    outputs[MANIFEST] = manifest
    return outputs


def serialize(path: str, value: dict[str, Any]) -> bytes:
    if path.endswith(".json"):
        return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    return ("# DESIGN ONLY; this is not an execution authorization.\n" +
        yaml.safe_dump(value, sort_keys=False, allow_unicode=True)).encode()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="read-only reproducibility check")
    args = parser.parse_args()
    for name, value in build().items():
        path, data = ROOT / name, serialize(name, value)
        if args.check:
            if not path.exists() or path.read_bytes() != data:
                raise SystemExit(f"design_document_drift: {name}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    print("D8_DESIGN_CONSISTENT; NOT_EXECUTABLE; live operations=0")


if __name__ == "__main__":
    main()
