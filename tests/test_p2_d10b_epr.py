"""Offline structural oracles, rolling state, leakage and historical regression."""
from __future__ import annotations

import ast
from dataclasses import asdict, replace
import json
from pathlib import Path
import socket
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))

from risk_agent_epr import EvidenceLedger, ObligationLedger, PublicTaskView, validate
from risk_agent_epr.candidate import parse_candidate, validate_candidate
from risk_agent_epr.fixtures import (ROWS_A, ROWS_B, REGION, THRESHOLD, dual_steps,
    fixture_suite, gate_steps, make_budget, make_plan, make_view, materialize)
from risk_agent_epr.history import PublicHistoryReader, replay
from risk_agent_epr.models import Budget, CandidatePlan, PlanStep, Predicate, PublicEvent, canonical, digest
from risk_agent_epr.offline import FILENAMES, check_consistency, schema_validate
from risk_agent_epr.updater import RollingEvidenceUpdater


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("External network access forbidden in EPR tests")
    monkeypatch.setattr(socket, "create_connection", denied)
    monkeypatch.setattr(socket, "getaddrinfo", denied)
    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket.socket, "connect_ex", denied)


def wire(plan):
    payload = plan.summary()
    payload.pop("final_output_sha256")
    return json.loads(canonical(payload))


@pytest.mark.parametrize("fixture", fixture_suite(), ids=lambda f: f.fixture_id)
def test_predeclared_structural_oracle(fixture):
    ledger = materialize(fixture)
    before = ledger.revision_hash
    result = validate(fixture.view, ledger, fixture.plan, fixture.budget,
                      at_step=fixture.at_step, obligations=ObligationLedger(fixture.view))
    assert result.decision == fixture.oracle
    assert set(fixture.oracle_codes) <= {i.violation_code for i in result.issues}
    assert ledger.revision_hash == before, "Validation cannot silently repair a ledger"


@pytest.mark.parametrize("field", ["expected", "reference_steps", "hidden_fault", "fault_type", "verifier", "y", "future_tools", "other_branch", "outcome"])
def test_public_task_rejects_private_envelope(field):
    view = make_view("dual")
    fields = dict(task_id=view.task_id, template_id=view.template_id, domain=view.domain,
        public_goal=view.public_goal, public_tool_contracts=json.loads(view.public_tool_contracts_json),
        answer_contract_ref=view.answer_contract_ref, public_definition_ref=view.public_definition_ref)
    fields[field] = {"secret": True}
    with pytest.raises(ValueError):
        PublicTaskView.from_public(fields)


def test_public_dynamic_schema_y_is_not_a_hidden_label():
    # calculator's public y argument is legitimate. Do not keyword-ban public
    # data/schema properties just because evaluation also uses a y label.
    fields = dict(task_id="synthetic_logic", template_id="synthetic_logic", domain="calculation_logic",
        public_goal="Compute x plus y.", public_tool_contracts={"calculator": {"description": "public", "inputs": {"y": {"type": "number"}}, "output_type": "number", "output_schema": None}},
        answer_contract_ref="synthetic://number", public_definition_ref="synthetic://goal")
    assert PublicTaskView.from_public(fields).extraction_status == "UNKNOWN"
    fields["public_tool_contracts"]["calculator"]["expected"] = {"result": 2}
    with pytest.raises(ValueError):
        PublicTaskView.from_public(fields)


def test_domain_tool_mismatch_rejected():
    view = make_view("dual")
    with pytest.raises(ValueError):
        PublicTaskView.from_public(dict(task_id="x", template_id="x", domain="data_analysis",
            public_goal=view.public_goal, public_tool_contracts={"get_order": {}},
            answer_contract_ref="synthetic://contract", public_definition_ref="synthetic://goal"))


def test_unsupported_prompt_never_guesses_constraints_from_template():
    view = make_view("dual", goal="Do something appropriate with the inputs.")
    assert view.goal_kind == "UNKNOWN"
    assert view.obligations[0].required_semantics == "UNKNOWN"
    assert view.obligations[0].completion_criteria == "UNKNOWN"


def test_unknown_goal_remains_unknown_even_if_template_name_changes():
    view = make_view("unknown")
    replaced = replace(view, template_id="iexp_data_dualpredicate_groupmean")
    assert replaced.obligations == view.obligations
    assert replaced.extraction_status == "UNKNOWN"


def test_tool_report_is_not_truth_or_lock():
    ledger = EvidenceLedger(make_view("dual"))
    read = ledger.append(PublicEvent.create("read", 1, 1, "read_csv", {"path": "data/a.csv"}, ROWS_A))
    assert read.status == "TOOL_REPORTED"
    assert read.lock_eligibility == "NOT_LOCKABLE"
    assert read.verification_scope is None


def test_error_can_be_preserved_as_history_without_becoming_data():
    fixture = next(f for f in fixture_suite() if f.fixture_id == "error_only_refresh_plan")
    ledger = materialize(fixture)
    plan = replace(fixture.plan, preserved_evidence_ids=("E0001",))
    result = validate(fixture.view, ledger, plan, fixture.budget, at_step=1)
    assert result.decision == "ACCEPT"
    assert ledger.current["E0001"].lock_eligibility == "NOT_LOCKABLE"


def test_local_filter_proof_and_unfinished_obligation_are_distinct():
    fixture = next(f for f in fixture_suite() if f.fixture_id == "legal_existing_subset")
    ledger = materialize(fixture)
    local = ledger.current["E0002"]
    assert local.status == "PUBLIC_RELATION_CHECKED" and local.lock_eligibility == "VERIFIED_PRESERVE"
    states = ObligationLedger(fixture.view).update(ledger)
    assert states[0]["status"] == "PUBLICLY_SUPPORTED"
    assert states[1]["status"] == "UNRESOLVED" and states[2]["status"] == "UNRESOLVED"


def test_wrong_filter_output_is_conflicted_not_locked():
    ledger = EvidenceLedger(make_view("dual"))
    ledger.append(PublicEvent.create("read", 1, 1, "read_csv", {"path": "data/a.csv"}, ROWS_A))
    bad = ledger.append(PublicEvent.create("bad", 2, 2, "filter_records",
        {"records": ROWS_A, "column": "region", "operator": "eq", "value": "north"}, ROWS_A))
    assert bad.status == "CONFLICTED" and bad.lock_eligibility == "NOT_LOCKABLE"
    assert ObligationLedger(ledger.view).update(ledger)[0]["status"] == "CONFLICTED"


def test_duplicate_values_do_not_merge_distinct_sources():
    ledger = EvidenceLedger(make_view("gate"))
    ledger.append(PublicEvent.create("A", 1, 1, "read_csv", {"path": "data/a.csv"}, ROWS_A))
    ledger.append(PublicEvent.create("B", 2, 2, "read_csv", {"path": "data/b.csv"}, ROWS_A))
    assert len(ledger.current) == 2
    parent, reason = ledger.resolve_records(ROWS_A)
    assert parent is None and "AMBIGUOUS" in reason


def test_multiset_matching_preserves_duplicate_row_multiplicity():
    ledger = EvidenceLedger(make_view("dual"))
    ledger.append(PublicEvent.create("read", 1, 1, "read_csv", {"path": "data/a.csv"}, ROWS_A[:1]))
    assert ledger.resolve_records([ROWS_A[0], ROWS_A[0]])[0] is None


def test_empty_records_from_two_sources_are_ambiguous():
    ledger = EvidenceLedger(make_view("gate"))
    for i, source in enumerate(("data/a.csv", "data/b.csv"), 1):
        ledger.append(PublicEvent.create(source, i, i, "read_csv", {"path": source}, []))
    assert ledger.resolve_records([])[0] is None


def test_arbitrary_subset_is_not_silently_a_complete_task_population():
    ledger = EvidenceLedger(make_view("dual"))
    ledger.append(PublicEvent.create("A", 1, 1, "read_csv", {"path": "data/a.csv"}, ROWS_A))
    selected = ROWS_A[:1]
    local = ledger.append(PublicEvent.create("unproved_selection", 2, 2, "filter_records",
        {"records": selected, "column": "region", "operator": "eq", "value": "north"}, selected))
    assert local.status == "PUBLIC_RELATION_CHECKED"
    assert local.selection_completeness == "UNKNOWN" and local.lock_eligibility == "NOT_LOCKABLE"
    assert ObligationLedger(ledger.view).update(ledger)[0]["status"] == "UNKNOWN"


def test_verified_scopes_are_not_global_freshness_or_truth_claims():
    fixture = next(f for f in fixture_suite() if f.fixture_id == "legal_existing_subset")
    ledger = materialize(fixture)
    assert ledger.current["E0002"].selection_completeness == "PUBLIC_TRANSFORM_COMPLETE"
    assert "local only" in ledger.current["E0002"].verification_scope


def test_rolling_version_change_invalidates_descendants_without_overwrite():
    fixture = next(f for f in fixture_suite() if f.fixture_id == "version_invalidation")
    ledger = EvidenceLedger(fixture.view)
    for event in fixture.events[:2]:
        ledger.append(event)
    saved = ledger.history
    ledger.append(fixture.events[-1])
    assert ledger.history[:2] == saved
    assert ledger.current["E0001"].status == ledger.current["E0002"].status == "INVALIDATED"
    assert ledger.current["E0002"].invalidation_ref == fixture.events[-1].source_ref
    assert ledger.current["E0003"].status == "TOOL_REPORTED"
    assert ledger.current["E0003"].lock_eligibility == "NOT_LOCKABLE"


def test_rolling_error_does_not_invalidate_good_data():
    fixture = next(f for f in fixture_suite() if f.fixture_id == "legal_existing_subset")
    ledger = materialize(fixture)
    snapshot = ledger.current["E0002"]
    ledger.append(PublicEvent.create("timeout", 3, 3, "read_csv", {"path": "data/a.csv"}, None, error=True))
    assert ledger.current["E0002"] == snapshot
    assert ledger.current["E0003"].status == "ERROR_ONLY"


def test_branch_clones_do_not_share_mutable_ledger_state():
    fixture = next(f for f in fixture_suite() if f.fixture_id == "legal_existing_subset")
    source = materialize(fixture)
    a, b = source.clone(), source.clone()
    a.append(PublicEvent.create("later_A", 3, 3, "read_csv", {"path": "data/a.csv"}, ROWS_A[:1], file_version="v2"))
    assert b.history == source.history
    assert a.revision_hash != b.revision_hash
    copied = source.current
    copied.clear()
    assert len(source.current) == 2


def test_rolling_updater_versions_both_ledgers_without_touching_prefix():
    fixture = next(f for f in fixture_suite() if f.fixture_id == "version_invalidation")
    prefix = EvidenceLedger(fixture.view)
    for event in fixture.events[:2]:
        prefix.append(event)
    original = prefix.revision_hash
    updater = RollingEvidenceUpdater(prefix)
    updater.observe(fixture.events[-1])
    assert len(updater.obligations.history) == 2
    assert updater.obligations.history[0]["obligations"][0]["status"] == "PUBLICLY_SUPPORTED"
    assert updater.obligations.history[1]["obligations"][0]["status"] == "UNRESOLVED"
    assert prefix.revision_hash == original


def test_validation_does_not_mutate_obligation_history_or_repair_candidate():
    fixture = next(f for f in fixture_suite() if f.fixture_id == "subset_regression")
    ledger = materialize(fixture)
    obligations = ObligationLedger(fixture.view)
    obligations.update(ledger)
    before = digest(obligations.history)
    assert validate(fixture.view, ledger, fixture.plan, fixture.budget, at_step=2, obligations=obligations).decision == "REJECT"
    assert digest(obligations.history) == before


@pytest.mark.parametrize("kind", ["repeat_id", "sequence_backwards", "step_backwards"])
def test_append_order_and_event_identity_fail_closed(kind):
    ledger = EvidenceLedger(make_view("dual"))
    first = PublicEvent.create("first", 1, 2, "read_csv", {"path": "data/a.csv"}, ROWS_A)
    ledger.append(first)
    event = (replace(first, sequence=2, step=3) if kind == "repeat_id" else
             replace(first, event_id="second", sequence=1, step=3) if kind == "sequence_backwards" else
             replace(first, event_id="second", sequence=2, step=1))
    with pytest.raises(ValueError):
        ledger.append(event)
    assert len(ledger.history) == 1


def test_unknown_freshness_requires_refresh_when_current_version_requested():
    fixture = next(f for f in fixture_suite() if f.fixture_id == "legal_existing_subset")
    events = tuple(replace(e, file_version=None) for e in fixture.events)
    ledger = materialize(replace(fixture, events=events))
    plan = replace(fixture.plan, steps=(replace(fixture.plan.steps[0], reason="requires_current_version"),)+fixture.plan.steps[1:])
    result = validate(fixture.view, ledger, plan, fixture.budget, at_step=2)
    assert result.decision == "NEEDS_REFRESH"


def test_explicit_record_argument_hash_mismatch_is_rejected():
    fixture = next(f for f in fixture_suite() if f.fixture_id == "legal_existing_subset")
    plan = replace(fixture.plan, steps=(replace(fixture.plan.steps[0], input_payload_hash=digest(ROWS_A)),)+fixture.plan.steps[1:])
    result = validate(fixture.view, materialize(fixture), plan, fixture.budget, at_step=2)
    assert "INPUT_PAYLOAD_LINEAGE_MISMATCH" in {i.violation_code for i in result.issues}


def test_no_implicit_record_source_can_be_invented_in_empty_ledger():
    view, budget = make_view("dual"), make_budget()
    steps = (PlanStep("X", "filter_records", "data/a.csv", predicates=(REGION, THRESHOLD)),
             PlanStep("M", "aggregate_records", "data/a.csv", ("X",), metric_semantics="mean", column="value", group_by="region"))
    result = validate(view, EvidenceLedger(view), make_plan(view, steps, budget), budget, at_step=0)
    assert result.decision == "REJECT" and "UNBOUND_RECORD_INPUT" in {i.violation_code for i in result.issues}


@pytest.mark.parametrize("condition", [(), (Predicate("B.row_count", "gte", "3"),)])
def test_gate_name_alone_does_not_prove_the_correct_public_threshold(condition):
    view, budget = make_view("gate"), make_budget()
    steps = gate_steps()[:-1]+(replace(gate_steps()[-1], predicates=condition),)
    result = validate(view, EvidenceLedger(view), make_plan(view, steps, budget), budget, at_step=0)
    assert result.decision == "REJECT" and "RELATIONAL_PREDICATE_CHANGED" in {i.violation_code for i in result.issues}


def test_count_operation_does_not_accept_a_category_as_its_numeric_tool_column():
    view, budget = make_view("gate"), make_budget()
    steps = tuple(replace(s, column="group") if s.step_id == "BC" else s for s in gate_steps())
    result = validate(view, EvidenceLedger(view), make_plan(view, steps, budget), budget, at_step=0)
    assert result.decision == "REJECT" and "CATEGORY_AS_MEASURE" in {i.violation_code for i in result.issues}


@pytest.mark.parametrize("output_type", ["array", "number"])
def test_public_tool_output_shape_annotation_is_checked(output_type):
    view, budget = make_view("dual"), make_budget()
    steps = (replace(dual_steps()[0], expected_output_type=output_type),)+dual_steps()[1:]
    result = validate(view, EvidenceLedger(view), make_plan(view, steps, budget), budget, at_step=0)
    assert (result.decision == "ACCEPT") == (output_type == "array")


def test_future_ledger_rejected_even_without_explicit_evidence_references():
    view, budget = make_view("dual"), make_budget()
    ledger = EvidenceLedger(view)
    ledger.append(PublicEvent.create("future", 1, 5, "read_csv", {"path": "data/a.csv"}, ROWS_A))
    result = validate(view, ledger, make_plan(view, dual_steps(), budget), budget, at_step=2)
    assert result.decision == "REJECT" and result.issues[0].violation_code == "FUTURE_EVIDENCE"


@pytest.mark.parametrize("mode", ["self_cycle", "forward_dependency", "unknown_evidence", "duplicate_step"])
def test_dependency_graph_invalid_references_are_rejected(mode):
    view, budget = make_view("dual"), make_budget()
    steps = dual_steps()
    if mode == "self_cycle":
        steps = (replace(steps[0], depends_on=(steps[0].step_id,)),)+steps[1:]
    elif mode == "forward_dependency":
        steps = (replace(steps[0], depends_on=(steps[2].step_id,)),)+steps[1:]
    elif mode == "unknown_evidence":
        steps = (replace(steps[0], depends_on=("E9999",)),)+steps[1:]
    else:
        steps = (steps[0], replace(steps[1], step_id=steps[0].step_id), steps[2])
    result = validate(view, EvidenceLedger(view), make_plan(view, steps, budget), budget, at_step=1)
    assert result.decision == "REJECT"


@pytest.mark.parametrize("field", ["checkpoint_id", "public_view_hash", "budget_ledger_id"])
def test_candidate_binding_cannot_cross_checkpoint_task_or_budget(field):
    view, budget = make_view("dual"), make_budget()
    plan = replace(make_plan(view, dual_steps(), budget), **{field: "wrong_binding"})
    assert validate(view, EvidenceLedger(view), plan, budget, at_step=0).decision in ("REJECT", "BLOCKED_BUDGET")


def test_all_budget_dimensions_inherited_and_restore_reset_blocked():
    view = make_view("dual")
    inherited = dict(model_requests=2, joint_tokens=4000, tool_attempts=2, wall_seconds=10, agent_steps=2)
    budget = make_budget(consumed={k: 0 for k in inherited}, inherited=inherited)
    result = validate(view, EvidenceLedger(view), make_plan(view, dual_steps(), budget), budget, at_step=0)
    assert result.decision == "BLOCKED_BUDGET"


@pytest.mark.parametrize("dimension", ["model_requests", "joint_tokens", "tool_attempts", "wall_seconds", "agent_steps"])
def test_each_budget_dimension_exhaustion_is_independent(dimension):
    view, budget = make_view("dual"), make_budget()
    estimate = json.loads(make_plan(view, dual_steps(), budget).budget_estimate_json)
    estimate[dimension] = budget.remaining[dimension]+1
    plan = make_plan(view, dual_steps(), budget, estimate=estimate)
    assert validate(view, EvidenceLedger(view), plan, budget, at_step=0).decision == "BLOCKED_BUDGET"


def test_reserved_budget_is_not_released_or_counted_as_actual():
    budget = make_budget(reserved=dict(joint_tokens=48000))
    view = make_view("dual")
    consumed_before = budget.consumed_json
    result = validate(view, EvidenceLedger(view), make_plan(view, dual_steps(), budget), budget, at_step=0)
    assert result.decision == "BLOCKED_BUDGET" and budget.consumed_json == consumed_before


@pytest.mark.parametrize("estimate", [{"joint_tokens": -1}, {"joint_tokens": True}, {"made_up_dimension": 2}, {}])
def test_bad_or_incomplete_estimate_fails_closed(estimate):
    view, budget = make_view("dual"), make_budget()
    plan = make_plan(view, dual_steps(), budget, estimate=estimate)
    assert validate(view, EvidenceLedger(view), plan, budget, at_step=0).decision == "BLOCKED_BUDGET"


def test_candidate_wire_roundtrip_and_no_automatic_correction():
    view, budget = make_view("dual"), make_budget()
    plan = make_plan(view, dual_steps(), budget)
    payload = wire(plan)
    assert parse_candidate(payload) == plan
    before = canonical(payload)
    assert validate_candidate(view, EvidenceLedger(view), payload, budget, at_step=0).decision == "ACCEPT"
    assert canonical(payload) == before


@pytest.mark.parametrize("damage", ["diagnostic_mode", "hidden_answer", "bad_steps", "bad_predicate", "evidence_alias"])
def test_untrusted_wire_cannot_bypass_admission(damage):
    view, budget = make_view("dual"), make_budget()
    payload = wire(make_plan(view, dual_steps(), budget))
    if damage == "diagnostic_mode":
        payload["phase"] = "OBSERVED_IN_PROGRESS"
    elif damage == "hidden_answer":
        payload["expected"] = {"result": 42}
    elif damage == "bad_steps":
        payload["steps"] = "run_something"
    elif damage == "bad_predicate":
        payload["steps"][0]["predicates"][0]["value"] = {"unknown": True}
    else:
        payload["steps"][0]["step_id"] = "E0001"
    result = validate_candidate(view, EvidenceLedger(view), payload, budget, at_step=0)
    assert result.decision == "REJECT" and result.issues[0].violation_code == "INVALID_CANDIDATE_SCHEMA"


def test_schema_is_reproducible_from_versioned_definition():
    import importlib.util
    spec = importlib.util.spec_from_file_location("epr_schema", ROOT/"scripts/build_p2_d10b_schema.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.build_schema() == json.loads((ROOT/"schemas/p2_d10b_epr_schema_v1.json").read_text())


@pytest.mark.parametrize("phase", ["PROPOSED", "OBSERVED_IN_PROGRESS"])
def test_public_candidate_json_schema_matches_admission_boundary(phase):
    schema = json.loads((ROOT/"schemas/p2_d10b_epr_schema_v1.json").read_text())
    schema["oneOf"] = [{"$ref": "#/$defs/candidate_input"}]
    view, budget = make_view("dual"), make_budget()
    payload = wire(make_plan(view, dual_steps(), budget))
    payload["phase"] = phase
    child = subprocess.run(["/usr/bin/python3", str(ROOT/"scripts/validate_p2_d10b_json.py")],
        input=canonical(dict(schema=schema, documents=[payload])), capture_output=True, text=True, check=False)
    assert (child.returncode == 0) == (phase == "PROPOSED")


def load_documents():
    return {k: json.loads((ROOT/"docs/phase2/audits"/n).read_text()) for k, n in FILENAMES.items()}


def test_all_five_artifacts_schema_consistency_and_no_recovery_claim():
    docs = load_documents()
    assert schema_validate(ROOT, list(docs.values()))["documents"] == 5
    assert check_consistency(ROOT, docs)["synthetic_fixtures"] == len(fixture_suite())
    scores = docs["metrics"]["metrics"]
    assert scores["EPR_recovery_success_rate"] is None and scores["real_EPR_rollouts"] == 0


@pytest.mark.parametrize("damage", ["extra_evaluation_field", "unknown_status", "fake_research_qualification", "invented_recovery_rate"])
def test_artifact_schema_rejects_untracked_claims(damage):
    docs = load_documents()
    if damage == "extra_evaluation_field":
        docs["evidence"]["historical_prefixes"][0]["public_view"]["expected"] = {"result": 1}
    elif damage == "unknown_status":
        docs["evidence"]["synthetic"][0]["evidence"]["current"][0]["status"] = "TRUE_BECAUSE_TOOL_SUCCEEDED"
    elif damage == "fake_research_qualification":
        docs["results"]["research_dataset_eligible"] = True
    else:
        docs["metrics"]["metrics"]["EPR_recovery_success_rate"] = 1.0
    with pytest.raises(ValueError):
        schema_validate(ROOT, list(docs.values()))


def test_no_production_or_live_dependency_in_algorithm():
    for name in ("public.py", "models.py", "ledger.py", "candidate.py", "validator.py", "relations.py"):
        module = ast.parse((ROOT/"src/risk_agent_epr"/name).read_text())
        for node in ast.walk(module):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith(("risk_agent.", "risk_agent_d10a", "openai", "httpx", "socket", "subprocess"))
            elif isinstance(node, ast.Import):
                assert not any(a.name.startswith(("openai", "httpx", "socket", "subprocess")) for a in node.names)


@pytest.mark.parametrize("operation", ["socket", "dns", "ssh_subprocess"])
def test_offline_entry_guard_denies_network_and_remote_process_before_io(operation):
    # A local child isolates the permanent Python audit hook. Every forbidden
    # operation is intercepted BEFORE any socket or SSH process is created.
    action = {"socket": "import socket; socket.socket()", "dns": "import socket; socket.getaddrinfo('localhost', 1)",
              "ssh_subprocess": "import subprocess; subprocess.run(['ssh', 'synthetic-host'])"}[operation]
    code = ("import sys; from pathlib import Path; sys.path.insert(0, 'src'); "
            "from risk_agent_epr.offline import install_offline_guard; install_offline_guard(Path.cwd()); "+action)
    child = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=False)
    assert child.returncode != 0 and "D10B" in child.stderr


@pytest.fixture(scope="module")
def historical():
    root = ROOT/"runs/phase2_p2_d9_expansion/p2_d9_expansion48_20261208_001/artifact_manifest.json"
    if not root.exists():
        pytest.skip("Private immutable D9 corpus unavailable in this clone")
    return replay(ROOT)


def test_real_history_hashes_and_unique_checkpoints(historical):
    prefixes, paths, results, integrity = historical
    assert integrity["all_match"] and integrity["members"] == 5552
    assert len(prefixes) == len({p["checkpoint_id"] for p in prefixes}) == 16
    assert len(paths) == len(results) == 37


def test_nine_harm_comparisons_share_seven_source_prefixes(historical):
    prefixes, paths, results, _ = historical
    docs = load_documents()
    comparisons = docs["results"]["historical_evaluation"]["harm_comparisons"]
    assert len(comparisons) == 9 and len({c["checkpoint_id"] for c in comparisons}) == 7
    prefix_hashes = {p["checkpoint_id"]: p["source_prefix_hash"] for p in prefixes}
    for path in paths:
        assert path["source_prefix_hash"] == prefix_hashes[path["checkpoint_id"]]
    harm = {c["checkpoint_id"] for c in comparisons}
    error_only = [p for p in prefixes if p["checkpoint_id"] in harm
                  and all(e["status"] == "ERROR_ONLY" for e in p["evidence"]["current"])]
    assert len(error_only) == 4
    assert all(e["lock_eligibility"] == "NOT_LOCKABLE" for p in error_only for e in p["evidence"]["current"])


def test_frozen_controls_not_rematched_and_coincidence_not_counted_as_correct_provenance():
    docs = load_documents()
    evaluation = docs["results"]["historical_evaluation"]
    original = json.loads((ROOT/"docs/phase2/audits/p2_d10a_control_comparison.json").read_text())["selections"]
    current = evaluation["frozen_control_matches"]
    assert len(current) == 18 and len({c["control_checkpoint_id"] for c in current}) == 10
    for new, old in zip(current, original, strict=True):
        assert all(new[k] == old[k] for k in ("harm_checkpoint_id", "action", "stratum", "control_checkpoint_id"))
    assert len(evaluation["source_coincidence_negatives"]) == 2
    assert all(r["check"]["decision"] == "REJECT" for r in evaluation["source_coincidence_negatives"])
    assert evaluation["original_labels_unchanged"]


def test_prefix_projection_ignores_posthoc_labels_and_other_branch_observations(historical):
    reader = PublicHistoryReader(ROOT)
    inventory = reader.document["checkpoints"][0]
    view, ledger, obligation, budget = reader.prefix(inventory)
    before = digest([view.summary(), ledger.export(), obligation.history, budget.consumed_json])
    # Poison only the in-memory analysis envelope. Original files stay intact.
    reader.document["event_timelines"] = {"future": "must not be consulted"}
    reader.document["preaction_features"][0]["exploratory_targets"] = {"CONTINUE_RISK": "FLIPPED"}
    after_view, after_ledger, after_obligation, after_budget = reader.prefix(inventory)
    assert before == digest([after_view.summary(), after_ledger.export(), after_obligation.history, after_budget.consumed_json])


def test_answer_contract_reference_resolves_to_the_real_public_schema(historical):
    reader = PublicHistoryReader(ROOT)
    view, _, _, _ = reader.prefix(reader.document["checkpoints"][0])
    ref_id, pointer = view.answer_contract_ref.split("#", 1)
    fragment = reader.fragment(ref_id)
    for component in pointer[1:].split("/"):
        fragment = fragment[int(component)] if isinstance(fragment, list) else fragment[component]
    assert fragment["type"] == "object"
    assert isinstance(fragment["additionalProperties"], dict)


def test_historical_exports_do_not_contain_raw_payloads():
    docs = load_documents()
    def inspect(value):
        if isinstance(value, dict):
            assert not {"tool_result", "tool_arguments", "messages", "payload_json", "final_output_json"} & value.keys()
            for child in value.values():
                inspect(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                inspect(child)
    inspect(docs["evidence"]["historical_prefixes"])
    inspect(docs["candidates"]["historical_paths"])
    inspect(docs["results"]["historical_predictions"])
