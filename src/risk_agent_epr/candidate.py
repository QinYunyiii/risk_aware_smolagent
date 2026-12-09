"""Strict untrusted candidate interface for a future harness (offline only).

The trusted historical replayer uses internal OBSERVED_* dataclasses. A caller
cannot select that diagnostic mode to bypass proposed-plan coverage checks.
"""
from __future__ import annotations

from dataclasses import fields
from typing import Any

from .ledger import EvidenceLedger, ObligationLedger
from .models import Budget, CandidatePlan, Issue, PlanStep, Predicate, ValidationResult, canonical
from .public import PublicTaskView
from .validator import validate


def _strings(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(v, str) or not v for v in value):
        raise ValueError("Expected an array of nonempty IDs")
    return tuple(value)


def parse_candidate(payload: dict) -> CandidatePlan:
    required = {"plan_id", "checkpoint_id", "public_view_hash", "preserved_evidence_ids", "addressed_obligation_ids",
                "steps", "budget_ledger_id", "consumed_budget", "budget_estimate"}
    if not isinstance(payload, dict) or not required <= payload.keys() or payload.keys()-required-{"phase", "final_output"}:
        raise ValueError("Candidate interface fields do not match the public schema")
    if payload.get("phase", "PROPOSED") != "PROPOSED":
        raise ValueError("Historical diagnostic mode is not an admission interface")
    for key in ("plan_id", "checkpoint_id", "public_view_hash", "budget_ledger_id"):
        if not isinstance(payload[key], str) or not payload[key]:
            raise ValueError("Missing candidate identity")
    if not isinstance(payload["steps"], list) or len(payload["steps"]) > 512:
        raise ValueError("Invalid step array")
    allowed = {f.name for f in fields(PlanStep)}
    steps = []
    for raw in payload["steps"]:
        if not isinstance(raw, dict) or raw.keys()-allowed or not {"step_id", "operation"} <= raw.keys():
            raise ValueError("Invalid step schema")
        data = raw.copy()
        for name in ("step_id", "operation", "source", "metric_semantics", "expected_output_type"):
            if name in data and (not isinstance(data[name], str) or not data[name]):
                raise ValueError("Step fields must be nonempty strings")
        if data["step_id"].startswith("E"):
            raise ValueError("Step IDs cannot shadow evidence IDs")
        for name in ("column", "group_by", "unit", "reason", "input_payload_hash"):
            if name in data and data[name] is not None and not isinstance(data[name], str):
                raise ValueError("Invalid nullable step field")
        for name in ("depends_on", "obligation_ids", "reason_evidence_ids"):
            if name in data:
                data[name] = _strings(data[name])
        if "predicates" in data:
            if not isinstance(data["predicates"], list):
                raise ValueError("Invalid predicates")
            predicates = []
            for p in data["predicates"]:
                if not isinstance(p, dict) or set(p) != {"column", "operator", "value"} or any(not isinstance(v, str) for v in p.values()):
                    raise ValueError("Invalid predicate")
                predicates.append(Predicate(**p))
            data["predicates"] = tuple(predicates)
        steps.append(PlanStep(**data))
    if not isinstance(payload["consumed_budget"], dict) or not isinstance(payload["budget_estimate"], dict):
        raise ValueError("Budget must be a structured mapping")
    return CandidatePlan(payload["plan_id"], payload["checkpoint_id"], payload["public_view_hash"],
        _strings(payload["preserved_evidence_ids"]), _strings(payload["addressed_obligation_ids"]), tuple(steps),
        payload["budget_ledger_id"], canonical(payload["consumed_budget"]), canonical(payload["budget_estimate"]),
        "PROPOSED", canonical(payload["final_output"]) if "final_output" in payload else None)


def validate_candidate(view: PublicTaskView, ledger: EvidenceLedger, payload: dict, budget: Budget,
                       *, at_step: int, obligations: ObligationLedger | None = None) -> ValidationResult:
    try:
        plan = parse_candidate(payload)
    except (ValueError, TypeError, KeyError):
        return ValidationResult("REJECT", (Issue("INVALID_CANDIDATE_SCHEMA", "Candidate cannot be parsed under the public interface; no repair attempted",
            source_refs=(view.public_definition_ref,)),), (), ledger.revision_hash)
    return validate(view, ledger, plan, budget, at_step=at_step, obligations=obligations)
