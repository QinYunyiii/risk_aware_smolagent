"""Private append-only integration audit. Public reports export hashes/counts."""
from pathlib import Path
import json
import os
from risk_agent.monitoring.provider_response_audit import sanitize_audit_value
from risk_agent_epr.models import digest
from risk_agent.intervention.model_backed_schema import EvidenceWriteFailure


class ResultRecorder:
    def __init__(self, directory: Path):
        self.directory = directory
        self.rows = []

    def append(self, kind: str, value: dict) -> None:
        try:
            row = dict(index=len(self.rows)+1, kind=kind, value=value, value_hash=digest(value))
            path = self.directory/"epr_audit.jsonl"
            encoded = json.dumps(row, ensure_ascii=False, allow_nan=False)+"\n"
            with path.open("a", encoding="utf-8") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
        except Exception as exc:
            raise EvidenceWriteFailure("d10c_audit_failed_closed") from exc
        self.rows.append(row)


class CandidateFailure(ValueError):
    def __init__(self, status: str, reason: str):
        self.status = status
        super().__init__(reason)


class CandidateAuditFailure(EvidenceWriteFailure):
    def __init__(self, primary: BaseException | None = None, errors: list[dict] | None = None):
        self.original = None
        self.primary = None
        self.audit_errors = list(errors or [])
        self.operations = {}
        if primary is not None:
            self.set_primary(primary)
        super().__init__("candidate_audit_persistence_failure")

    def set_primary(self, exc: BaseException, phase: str | None = None) -> None:
        if self.original is not None:
            return
        if isinstance(exc, CandidateAuditFailure):
            self.original = exc.original
            self.primary = exc.primary
            self.audit_errors.extend(exc.audit_errors)
            self.operations.update(exc.operations)
        else:
            self.original = exc
            self.primary = error_detail(exc)
            if phase is not None:
                self.primary["phase"] = phase

    def attempt(self, phase: str, operation):
        """Attempt one independent finalizer without replacing the execution error."""
        try:
            value = operation()
        except BaseException as exc:
            if isinstance(exc, CandidateAuditFailure):
                previous = self.original
                self.set_primary(exc)
                if previous is not None and exc is not self:
                    # A failed finalizer may carry the very same execution error.
                    # Preserve its phase without counting that error twice.
                    if exc.primary is not None and exc.original is previous:
                        if "phase" in exc.primary:
                            self.primary.setdefault("phase", exc.primary["phase"])
                    elif exc.primary is not None:
                        detail = dict(exc.primary)
                        if "phase" in detail:
                            detail["nested_phase"] = detail["phase"]
                        detail["phase"] = phase
                        self.audit_errors.append(detail)
                    self.audit_errors.extend(exc.audit_errors)
            else:
                self.set_primary(exc, phase)
                detail = dict(phase=phase, **error_detail(exc))
                if phase.startswith("persist:"):
                    detail["artifact"] = phase.split(":", 1)[1]
                self.audit_errors.append(detail)
            self.operations[phase] = "failed"
            return None
        self.operations[phase] = "succeeded"
        return value

    def raise_if_failed(self) -> None:
        if self.audit_errors:
            raise self from self.original


def error_detail(exc: BaseException) -> dict:
    detail = {"type": type(exc).__name__, "message": sanitize_audit_value(str(exc))}
    chain, seen = [], {id(exc)}
    cause = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    while cause is not None and id(cause) not in seen:
        seen.add(id(cause))
        chain.append({"type": type(cause).__name__, "message": sanitize_audit_value(str(cause))})
        cause = cause.__cause__ or (None if cause.__suppress_context__ else cause.__context__)
    if chain:
        detail["exception_chain"] = chain
    if exc.__cause__ is not None:
        detail["cause_type"] = type(exc.__cause__).__name__
    return detail
