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
    def __init__(self, primary: BaseException, errors: list[dict]):
        self.primary = error_detail(primary)
        self.audit_errors = errors
        super().__init__("candidate_audit_persistence_failure")


def error_detail(exc: BaseException) -> dict:
    detail = {"type": type(exc).__name__, "message": sanitize_audit_value(str(exc))}
    if exc.__cause__ is not None:
        detail["cause_type"] = type(exc.__cause__).__name__
    return detail
