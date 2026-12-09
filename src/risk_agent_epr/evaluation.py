"""Isolated evaluation: read historical Y only AFTER predictions are frozen."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from time import perf_counter_ns
from dataclasses import asdict

from .fixtures import Fixture, fixture_suite, materialize
from .ledger import ObligationLedger
from .models import canonical, digest
from .validator import validate


def oracle_table(fixtures: tuple[Fixture, ...]) -> list[dict]:
    return [dict(fixture_id=f.fixture_id, category=f.category, decision=f.oracle,
                 violation_codes=list(f.oracle_codes), reason=f.oracle_reason) for f in fixtures]


def evaluate_synthetic(fixtures: tuple[Fixture, ...]) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    evidence, obligations, candidates, predictions = [], [], [], []
    for fixture in fixtures:
        ledger = materialize(fixture)
        obligation = ObligationLedger(fixture.view)
        snapshot = obligation.update(ledger)
        start = perf_counter_ns()
        result = validate(fixture.view, ledger, fixture.plan, fixture.budget,
                          at_step=fixture.at_step, obligations=obligation)
        elapsed = perf_counter_ns()-start
        evidence.append(dict(fixture_id=fixture.fixture_id, public_view=fixture.view.summary(), evidence=ledger.export()))
        obligations.append(dict(fixture_id=fixture.fixture_id, snapshot=list(snapshot)))
        # Only invented synthetic input values are exportable. Historical paths
        # have their own hash/shape-only projection in history.py.
        candidates.append(dict(fixture_id=fixture.fixture_id, fixture_type="SYNTHETIC_NOT_EXPERIMENTAL",
            public_input=dict(task_id=fixture.view.task_id, template_id=fixture.view.template_id, domain=fixture.view.domain,
                public_goal=fixture.view.public_goal, public_tool_contracts=json.loads(fixture.view.public_tool_contracts_json),
                public_definition_ref=fixture.view.public_definition_ref, answer_contract_ref=fixture.view.answer_contract_ref),
            synthetic_events=[asdict(event) for event in fixture.events], at_step=fixture.at_step,
            candidate=fixture.plan.summary(), budget=asdict(fixture.budget), oracle=oracle_table((fixture,))[0]))
        predictions.append(dict(fixture_id=fixture.fixture_id, category=fixture.category,
            result=result.to_dict(), latency_ns=elapsed,
            ledger_serialized_bytes=len(canonical([asdict(e) for e in ledger.history]).encode()),
            observation_input_bytes=len(canonical([asdict(e) for e in ledger.events]).encode()),
            ledger_summary_bytes=len(canonical(ledger.export()).encode()),
            constraint_count=sum(o.required_semantics != "UNKNOWN" for o in fixture.view.obligations),
            oracle_match=result.decision == fixture.oracle and set(fixture.oracle_codes) <= {i.violation_code for i in result.issues}))
    return evidence, obligations, candidates, predictions


def evaluate_historical(root: Path, predictions: list[dict], frozen_prediction_hash: str) -> dict:
    if digest(predictions) != frozen_prediction_hash:
        raise ValueError("Predictions changed before label access")
    audit = root/"docs/phase2/audits"
    # These files may contain outcome fields. They never enter the algorithm.
    matrix = json.loads((audit/"p2_d10a_harm_case_matrix.json").read_text())
    controls = json.loads((audit/"p2_d10a_control_comparison.json").read_text())
    summary = json.loads((audit/"p2_d10a_failure_mechanism_summary.json").read_text())
    index = {r["path_id"]: r for r in predictions}
    def selected(cp, action):
        row = index.get(cp+":"+action)
        return dict(path_id=cp+":"+action, decision=row["result"]["decision"] if row else "UNKNOWN",
                    detected_codes=row["detected_codes"] if row else ["UNKNOWN_NO_OBSERVED_PATH"])
    harm = [dict(checkpoint_id=c["checkpoint_id"], action=c["action"], historical_y=c["intervention_outcome"],
                 check=selected(c["checkpoint_id"], c["action"])) for c in matrix["cases"]]
    matches = [dict(match_index=i, harm_checkpoint_id=c["harm_checkpoint_id"], action=c["action"],
                    stratum=c["stratum"], control_checkpoint_id=c["control_checkpoint_id"],
                    baseline_check=selected(c["control_checkpoint_id"], "CONTINUE"),
                    action_check=selected(c["control_checkpoint_id"], c["action"]),
                    historical_outcomes=c["baseline_and_action_outcomes"],
                    original_match_hash=digest({k: c[k] for k in ("harm_checkpoint_id", "action", "stratum", "control_checkpoint_id", "match_rank")}))
               for i, c in enumerate(controls["selections"], 1)]
    shortcuts = [dict(**s, check=selected(s["checkpoint_id"], s["action"]),
                     interpretation="Source-incomplete path rejected even though the original numeric Verifier passed; historical Y unchanged")
                 for s in summary["source_provenance_shortcuts"]]
    return dict(prediction_hash_before_labels=frozen_prediction_hash, original_labels_unchanged=True,
        harm_comparisons=harm, unique_harm_checkpoints=len({c["checkpoint_id"] for c in harm}),
        frozen_control_matches=matches, control_match_count=len(matches),
        unique_control_checkpoints=len({c["control_checkpoint_id"] for c in matches}),
        source_coincidence_negatives=shortcuts,
        harm_decisions=dict(Counter(c["check"]["decision"] for c in harm)),
        matched_control_action_decisions=dict(Counter(c["action_check"]["decision"] for c in matches)),
        inferential_scope="Descriptive observed-path checks, not 9/18 independent samples, not prospective validation or EPR rollouts",
        historical_success_is_not_fixture_validity_oracle=True)


def fraction(numerator: int, denominator: int, unit: str, note: str) -> dict:
    return dict(numerator=numerator, denominator=denominator,
                value=numerator/denominator if denominator else None, unit=unit, note=note)


def metrics(fixtures: tuple[Fixture, ...], results: list[dict], historical: dict) -> dict:
    by_id = {r["fixture_id"]: r for r in results}
    valid = [f for f in fixtures if f.oracle == "ACCEPT"]
    invalid = [f for f in fixtures if f.oracle == "REJECT"]
    def detection(category):
        group = [f for f in fixtures if f.category == category]
        return fraction(sum(by_id[f.fixture_id]["oracle_match"] for f in group), len(group), "synthetic_fixture",
                        "Predeclared structural oracle, not Agent success")
    covered = sum(len(by_id[f.fixture_id]["result"]["covered_obligation_ids"]) for f in valid)
    required = sum(by_id[f.fixture_id]["constraint_count"] for f in valid)
    total_ledger = sum(r["ledger_serialized_bytes"] for r in results)
    total_input = sum(r["observation_input_bytes"] for r in results)
    return dict(
        constraint_coverage=fraction(covered, required, "obligation_in_valid_fixture", "Micro coverage of known hard constraints in structurally valid candidates"),
        unfinished_obligation_omission_detection=detection("omission"), provenance_violation_detection=detection("provenance"),
        semantic_type_violation_detection=detection("semantic_type"),
        invalid_candidate_rejection_rate=fraction(sum(by_id[f.fixture_id]["result"]["decision"] == "REJECT" for f in invalid), len(invalid), "invalid_synthetic_candidate", "UNKNOWN/NEEDS_REFRESH are separately counted"),
        valid_alternative_acceptance_rate=fraction(sum(by_id[f.fixture_id]["result"]["decision"] == "ACCEPT" for f in fixtures if f.category == "valid_alternative"), sum(f.category == "valid_alternative" for f in fixtures), "valid_synthetic_alternative", "Alternative tools, order, rereads and justified checks"),
        evidence_invalidation_correctness=detection("invalidation"), unknown_handling_accuracy=detection("unknown"),
        false_positive_rate=fraction(sum(by_id[f.fixture_id]["result"]["decision"] in ("REJECT", "BLOCKED_BUDGET") for f in valid), len(valid), "valid_synthetic_candidate", "Strict rejection false positives; abstentions reported separately"),
        false_negative_rate=fraction(sum(by_id[f.fixture_id]["result"]["decision"] == "ACCEPT" for f in invalid), len(invalid), "invalid_synthetic_candidate", "Only inappropriate ACCEPT is a false negative"),
        valid_fixture_abstentions=sum(by_id[f.fixture_id]["result"]["decision"] in ("UNKNOWN", "NEEDS_REFRESH") for f in valid),
        average_validation_latency_ms=sum(r["latency_ns"] for r in results)/max(1, len(results))/1e6,
        latency_scope="One perf_counter_ns measurement per invented fixture; excludes ledger construction and historical I/O; no performance guarantee",
        ledger_storage_overhead=dict(ledger_bytes=total_ledger, public_event_input_bytes=total_input,
            additional_bytes=total_ledger-total_input, ledger_to_input_ratio=total_ledger/total_input if total_input else None,
            hash_summary_bytes=sum(r["ledger_summary_bytes"] for r in results), scope="UTF-8 canonical JSON, synthetic fixtures only; no compression or model token estimate"),
        fixture_count=len(results), fixture_oracle_matches=sum(r["oracle_match"] for r in results),
        fixture_decisions=dict(Counter(r["result"]["decision"] for r in results)),
        historical_harm_comparisons=len(historical["harm_comparisons"]),
        historical_harm_checkpoints=historical["unique_harm_checkpoints"],
        historical_control_matches=historical["control_match_count"],
        historical_control_checkpoints=historical["unique_control_checkpoints"],
        real_EPR_rollouts=0, EPR_recovery_success_rate=None,
        no_model_effectiveness_claim=True, research_dataset_eligible=False)
