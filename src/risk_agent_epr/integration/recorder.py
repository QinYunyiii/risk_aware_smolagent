"""Private append-only integration audit. Public reports export hashes/counts."""
from pathlib import Path
import json
from risk_agent_epr.models import digest
from risk_agent.intervention.model_backed_schema import EvidenceWriteFailure


class ResultRecorder:
    def __init__(self, directory: Path):
        self.directory = directory
        self.rows = []

    def append(self, kind: str, value: dict) -> None:
        row = dict(index=len(self.rows)+1, kind=kind, value=value, value_hash=digest(value))
        try:
            path = self.directory/"epr_audit.jsonl"
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False)+"\n")
                handle.flush()
        except OSError as exc:
            raise EvidenceWriteFailure("d10c_audit_failed_closed") from exc
        self.rows.append(row)
