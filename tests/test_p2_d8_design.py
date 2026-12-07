"""Offline consistency checks of a proposal, not acceptance of a live runner."""
from collections import Counter
import hashlib
import importlib.util
import itertools
import json
from pathlib import Path
import random
import socket
import subprocess

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("d8_design", ROOT / "scripts/design_p2_d8.py")
design = importlib.util.module_from_spec(spec)
spec.loader.exec_module(design)


@pytest.fixture(autouse=True)
def forbid_network_and_processes(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("OFFLINE_DESIGN_ONLY")
    monkeypatch.setattr(socket, "getaddrinfo", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect_ex", deny)
    monkeypatch.setattr(subprocess, "Popen", deny)


@pytest.fixture(scope="module")
def documents():
    return design.build(ROOT)


@pytest.fixture(scope="module")
def groups(documents):
    return documents[design.MANIFEST]["cohorts"]


def test_delivered_design_exactly_reproducible(documents):
    assert documents == design.build(ROOT)
    for name, value in documents.items():
        assert (ROOT / name).read_bytes() == design.serialize(name, value)


def test_hash_bindings_and_no_stale_contracts(documents):
    manifest = documents[design.MANIFEST]
    for name, sha in manifest["dependencies_sha256"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == sha
    for name, sha in manifest["generated_dependencies_sha256"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == sha


@pytest.mark.parametrize("cohort,attempts,templates,per_domain,per_worker", [
    ("pilot12", 12, 12, 3, 6), ("extension48", 48, 24, 12, 24)])
def test_cohort_structure(groups, cohort, attempts, templates, per_domain, per_worker):
    rows = groups[cohort]["tasks"]
    assert len(rows) == attempts
    assert len({r["template_id"] for r in rows}) == templates
    assert Counter(r["domain"] for r in rows) == dict.fromkeys(design.DOMAINS, per_domain)
    assert Counter(r["worker_id"] for r in rows) == {"worker-0": per_worker, "worker-1": per_worker}
    assert {r["source_order"] for r in rows} == set(range(1, attempts + 1))
    assert all(r["source_attempts_max"] == r["primary_checkpoints_max"] ==
        r["rollouts_per_applicable_action"] == 1 and r["automatic_retries"] == 0 for r in rows)


def test_instances_are_disjoint_proposals_not_historical_resamples(groups):
    rows = [r for g in groups.values() for r in g["tasks"]]
    registry = json.loads((ROOT / design.REGISTRY).read_text())
    assert len({r["task_id"] for r in rows}) == 60
    assert not {r["task_id"] for r in rows} & registry["task_bindings"].keys()
    assert len({r["instance_seed"] for r in rows}) == 60
    assert len({r["instance_parameter_n"] for r in rows}) == 60
    assert min(r["instance_parameter_n"] for r in rows) > 1000
    assert all(r["template_id"] in registry["templates"] for r in rows)
    assert all(r["instance_ordinal"] == 3 for r in groups["pilot12"]["tasks"])
    assert all(r["instance_ordinal"] in (4, 5) for r in groups["extension48"]["tasks"])
    for row in rows:
        for key in ("rendered_task_sha256", "public_prompt_sha256", "fixture_sha256", "actual_checkpoint_id",
                    "actual_retry_applicable", "actual_retry_safe"):
            assert row[key] is None


def test_extension_has_two_instances_per_actual_template_and_grouped_folds(groups):
    rows = groups["extension48"]["tasks"]
    assert set(Counter(r["template_id"] for r in rows).values()) == {2}
    for template in {r["template_id"] for r in rows}:
        pair = [r for r in rows if r["template_id"] == template]
        assert len({r["template_cv_fold"] for r in pair}) == 1
        assert {r["worker_id"] for r in pair} == {"worker-0", "worker-1"}
    for fold in range(6):
        heldout = [r for r in rows if r["template_cv_fold"] == fold]
        assert len(heldout) == 8
        assert Counter(r["domain"] for r in heldout) == dict.fromkeys(design.DOMAINS, 2)


@pytest.mark.parametrize("cohort,expected", [
    ("pilot12", [4, 2, 1, 2, 1, 1, 1]), ("extension48", [12, 10, 7, 7, 1, 8, 3])])
def test_fault_allocation(groups, cohort, expected):
    actual = Counter(r["planned_fault"]["fault_type"] for r in groups[cohort]["tasks"])
    assert actual == dict(zip(design.FAULTS, expected, strict=True))


@pytest.mark.parametrize("cohort", ["pilot12", "extension48"])
def test_real_tool_domain_bindings_and_restricted_faults(groups, cohort):
    for row in groups[cohort]["tasks"]:
        fault = row["planned_fault"]
        sources = row["tool_evidence"]
        assert all(s["path"] == f"src/risk_agent/tools/{ {'data_analysis':'data_analysis_tools', 'file_retrieval':'file_retrieval_tools', 'calculation_logic':'logic_tools', 'api_workflow':'api_workflow_tools'}[row['domain']] }.py" for s in sources)
        assert fault["target_tool"] in {s["function"] for s in sources}
        for source in sources:
            assert hashlib.sha256((ROOT / source["path"]).read_bytes()).hexdigest() == source["source_sha256"]
        if fault["fault_type"] in ("F4_STALE_OBSERVATION", "F6_PARTIAL_FAILURE"):
            assert row["domain"] == "api_workflow"
            assert fault["target_tool"] == ("get_order" if fault["fault_type"].startswith("F4") else "update_order")
        if fault["fault_type"] == "F5_REPEATED_ACTION":
            assert fault["call_indices"] == [1]
            assert fault["f5_variant"] == "visible_no_progress_without_execution"
            assert fault["target_tool"] != "update_order"


def test_f6_modes_audit_only_and_not_retry_enlargement(documents, groups):
    rows = [r for r in groups["extension48"]["tasks"] if r["planned_fault"]["fault_type"].startswith("F6")]
    assert Counter(r["planned_fault"]["f6_internal_mode_audit_only"] for r in rows) == {
        "committed": 1, "not_committed": 1, "unknown": 1}
    assert not any(r["timeout_503_retry_candidate_only"] for r in rows)
    assert documents[design.SAMPLING]["f6_internal_not_committed_is_not_public_retry_applicability"]
    assert groups["pilot12"]["planned_timeout_503_candidates_not_observed_retry"] == 3
    assert groups["extension48"]["planned_timeout_503_candidates_not_observed_retry"] == 17
    assert all(g["actual_retry_applicable"] is None for g in groups.values())


@pytest.mark.parametrize("cohort,multiplier", [("pilot12", 2), ("extension48", 8)])
def test_balanced_action_permutations_and_identity_allowlists(groups, cohort, multiplier):
    rows = groups[cohort]["tasks"]
    assert Counter(tuple(r["branch_order"]) for r in rows) == dict.fromkeys(itertools.permutations(design.ACTIONS), multiplier)
    for epoch in {r["identity_epoch"] for r in rows}:
        group = [r for r in rows if r["identity_epoch"] == epoch]
        assert len(group) == 6
        assert len({r["worker_id"] for r in group}) == 1
        positions = sorted(r["source_order"] for r in group)
        assert positions == list(range(positions[0], positions[0] + 6))


@pytest.mark.parametrize("name,hard,conditional", [
    ("pilot12", (336, 1800000, 408, 32400), (255, 1350000, 309, 24300)),
    ("extension48", (1344, 7200000, 1632, 129600), (1065, 5650000, 1291, 101700))])
def test_budget_arithmetic_against_independent_review(documents, name, hard, conditional):
    plan = documents[design.BUDGET]["plans"][name]
    keys = ("model_requests", "joint_tokens", "tool_attempts", "agent_wall_seconds")
    assert tuple(plan["hard_authorization_ceiling"][k] for k in keys) == hard
    assert tuple(plan["conditional_only_if_retry_at_planned_transients"][k] for k in keys) == conditional
    assert plan["empirical_expected_cost"] == "UNKNOWN"


def test_source_reserve_and_physical_budget_bound_for_feasible_paths(documents):
    budget = documents[design.BUDGET]
    assert budget["minimum_remaining_per_branch"] == {
        "model_requests": 7, "joint_tokens": 22352, "tool_attempts": 6, "agent_steps": 7, "wall_seconds": 720}
    rng = random.Random(7)
    # Every path spends source once. Independent residuals must all fit the parent
    # reservation; do not assume NA from assigned faults when authorizing branches.
    for _ in range(100):
        source_calls = rng.randint(1, 3)
        source_tools = rng.randint(1, 6)
        source_tokens = rng.randint(1, min(27648, source_calls * 9216))
        source_wall = rng.uniform(0, 180)
        actions = rng.randint(1, 3)
        spent = [source_calls + sum(rng.randint(0, 10-source_calls) for _ in range(actions)),
            source_tokens + sum(rng.randint(0, 50000-source_tokens) for _ in range(actions)),
            source_tools + sum(rng.randint(0, 12-source_tools) for _ in range(actions)),
            source_wall + sum(rng.uniform(0, 900-source_wall) for _ in range(actions))]
        assert all(x <= bound for x, bound in zip(spent, (28, 150000, 34, 2700), strict=True))
    assert budget["runtime_counters_reset_on_restore"] is False
    assert budget["equal_initial_remaining_for_all_actions"] is True


@pytest.mark.parametrize("name,ssh,gets,wall,weight", [
    ("pilot12", 14, 12, 64800, 32763100764),
    ("extension48", 56, 48, 259200, 131052403056)])
def test_preflight_counts_and_bounded_epochs(documents, name, ssh, gets, wall, weight):
    b = documents[design.BUDGET]
    p = b["plans"][name]
    assert (p["readonly_ssh_max"], p["authenticated_get_max"], p["cohort_wall_seconds_max"],
        p["weight_hash_read_bytes_max"]) == (ssh, gets, wall, weight)
    epoch = b["identity_epoch_proposal"]
    assert not epoch["implemented_and_accepted"] and not epoch["automatic_refresh_on_expiry"]
    assert epoch["receipt_lifetime_seconds"] - epoch["cp_admission_max_receipt_age_seconds"] >= 3000


def test_feature_sources_exclude_leakage_and_identity_predictors(documents):
    schema = documents[design.FEATURES]
    x = schema["properties"]["X_t"]
    assert not x["additionalProperties"]
    assert not set(x["properties"]) & set(schema["forbidden_predictors"])
    assert set(x["properties"]) == set(schema["feature_provenance"])
    assert all(p["cutoff"] == "<= prefix_end_sequence" for p in schema["feature_provenance"].values())
    assert schema["missing_is_zero"] is False
    assert schema["fit_or_training_authorized"] is False


def test_label_schema_separates_censor_veto_na_and_exhaustion(documents):
    outcome = documents[design.FEATURES]["$defs"]["action_outcome"]
    rules = outcome["allOf"]
    null_rule = next(r for r in rules if r["then"]["properties"].get("y") == {"type": "null"})
    assert set(null_rule["if"]["properties"]["outcome_type"]["enum"]) == {
        "NOT_APPLICABLE", "SAFETY_VETO", "INFRASTRUCTURE_CENSORING", "INTEGRITY_STOP", "NOT_RUN"}
    zero_rule = next(r for r in rules if r["then"]["properties"].get("y") == {"const": 0})
    assert "BUDGET_EXHAUSTION" in zero_rule["if"]["properties"]["outcome_type"]["enum"]
    assert "MODEL_REQUEST_LIMIT_EXHAUSTION" in outcome["properties"]["budget_exhaustion_kind"]["enum"]
    assert "cost" in outcome["required"]


def test_sampling_never_uses_future_or_requires_multiple_cp(documents):
    sampling = documents[design.SAMPLING]
    assert sampling["primary_cp_max"] == 1
    assert not sampling["future_labels_for_selection"]
    assert sampling["source_stops_after_capture"]
    assert not sampling["batch_partial_capture_allowed"]
    assert len(sampling["priority"]) == 3


def test_nothing_is_executable_or_qualified(documents):
    for value in documents.values():
        assert value["status"] == "PROPOSED_NOT_APPROVED_NOT_EXECUTABLE"
        assert value["approved"] is False and value["executable"] is False
        assert value["execution_entrypoint"] is None and value["run_id"] is None
        assert value["research_dataset_eligible"] is False
    assert documents[design.MANIFEST]["stage_readiness"] == "BLOCKED_FOR_LIVE_EXECUTION"


def test_original_d7_dependencies_still_match_existing_freeze():
    frozen = json.loads((ROOT / "docs/phase2/audits/p2_d7_separated_identity_manifest.json").read_text())
    for path, sha in frozen["dependencies"].items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == sha, path
