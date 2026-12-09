"""Immutable public boundary types. JSON strings keep nested inputs immutable."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
import math
from typing import Any


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


@dataclass(frozen=True)
class Predicate:
    column: str
    operator: str
    value: str


@dataclass(frozen=True)
class Obligation:
    obligation_id: str
    public_constraint_ref: str
    predicate: str
    required_source: tuple[str, ...] = ()
    required_scope: tuple[Predicate, ...] = ()
    required_semantics: str = "UNKNOWN"
    column: str | None = None
    group_by: str | None = None
    dependencies: tuple[str, ...] = ()
    completion_criteria: str = "UNKNOWN"
    unit: str | None = None


@dataclass(frozen=True)
class PublicEvent:
    event_id: str
    sequence: int
    step: int
    tool: str
    arguments_json: str
    result_json: str
    source_ref: str
    source_hash: str
    error: bool = False
    file_version: str | None = None

    @classmethod
    def create(cls, event_id: str, sequence: int, step: int, tool: str, arguments: dict,
               result: Any, *, source_ref: str = "synthetic://fixture", error: bool = False,
               file_version: str | None = None) -> PublicEvent:
        body = dict(event_id=event_id, sequence=sequence, step=step, tool=tool,
                    arguments=arguments, result=result, error=error, file_version=file_version)
        return cls(event_id, sequence, step, tool, canonical(arguments), canonical(result),
                   source_ref, digest(body), error, file_version)

    @property
    def arguments(self) -> dict:
        return json.loads(self.arguments_json)

    @property
    def result(self) -> Any:
        return json.loads(self.result_json)


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    revision: int
    source_event_ref: str
    source_hash: str
    available_at_step: int
    event_sequence: int
    data_owner: str
    file_version: str | None
    source_scope: tuple[Predicate, ...]
    columns: tuple[str, ...]
    unit: str | None
    metric_semantics: str
    column: str | None
    group_by: str | None
    transformation_lineage: tuple[str, ...]
    status: str
    lock_eligibility: str
    verification_scope: str | None
    valid_since: int
    invalidation_ref: str | None
    payload_json: str = field(repr=False)
    operation_fingerprint: str = ""
    selection_completeness: str = "UNKNOWN"

    @property
    def payload(self) -> Any:
        return json.loads(self.payload_json)

    def summary(self) -> dict:
        result = asdict(self)
        result.pop("payload_json")
        result["payload_sha256"] = digest(self.payload)
        result["file_version"] = self.file_version or "UNKNOWN"
        return result


@dataclass(frozen=True)
class Budget:
    """One cumulative Source+branch ledger. No reset on checkpoint restoration."""
    ledger_id: str
    limits_json: str
    consumed_json: str
    reserved_json: str = "{}"
    minimum_followup_json: str = "{}"
    inherited_consumed_json: str = "{}"

    @classmethod
    def create(cls, ledger_id: str, limits: dict, consumed: dict, *, reserved: dict | None = None,
               minimum_followup: dict | None = None, inherited: dict | None = None) -> Budget:
        fields = [limits, consumed, reserved or {}, minimum_followup or {}, inherited or consumed]
        if not limits or any(k not in limits for values in fields[1:] for k in values):
            raise ValueError("Unknown budget dimension")
        for values in fields:
            if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in values.values()):
                raise ValueError("Budget values must be finite nonnegative numbers")
        return cls(ledger_id, *(canonical(x) for x in fields))

    @property
    def remaining(self) -> dict:
        limits, used, reserved = map(json.loads, (self.limits_json, self.consumed_json, self.reserved_json))
        return {k: v-used.get(k, 0)-reserved.get(k, 0) for k, v in limits.items()}


@dataclass(frozen=True)
class PlanStep:
    step_id: str
    operation: str
    source: str = "UNKNOWN"
    depends_on: tuple[str, ...] = ()
    predicates: tuple[Predicate, ...] = ()
    metric_semantics: str = "UNKNOWN"
    column: str | None = None
    group_by: str | None = None
    unit: str | None = None
    obligation_ids: tuple[str, ...] = ()
    expected_output_type: str = "UNKNOWN"
    reason: str | None = None
    reason_evidence_ids: tuple[str, ...] = ()
    input_payload_hash: str | None = None


@dataclass(frozen=True)
class CandidatePlan:
    plan_id: str
    checkpoint_id: str
    public_view_hash: str
    preserved_evidence_ids: tuple[str, ...]
    addressed_obligation_ids: tuple[str, ...]
    steps: tuple[PlanStep, ...]
    budget_ledger_id: str
    consumed_budget_json: str
    budget_estimate_json: str
    phase: str = "PROPOSED"
    final_output_json: str | None = None

    def summary(self) -> dict:
        result = asdict(self)
        result.pop("final_output_json")
        result["consumed_budget"] = json.loads(result.pop("consumed_budget_json"))
        result["budget_estimate"] = json.loads(result.pop("budget_estimate_json"))
        result["final_output_sha256"] = digest(json.loads(self.final_output_json)) if self.final_output_json else None
        return result


@dataclass(frozen=True)
class Issue:
    violation_code: str
    explanation: str
    affected_evidence_ids: tuple[str, ...] = ()
    affected_obligation_ids: tuple[str, ...] = ()
    affected_step_ids: tuple[str, ...] = ()
    source_refs: tuple[str, ...] = ()
    uncertainty: str | None = None
    severity: str = "ERROR"


@dataclass(frozen=True)
class ValidationResult:
    decision: str
    issues: tuple[Issue, ...]
    covered_obligation_ids: tuple[str, ...]
    ledger_revision_hash: str

    def to_dict(self) -> dict:
        return asdict(self)
