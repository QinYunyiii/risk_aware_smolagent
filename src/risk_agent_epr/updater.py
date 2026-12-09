"""Canonical rolling boundary: append one public event, then version obligations."""
from __future__ import annotations

from .ledger import EvidenceLedger, ObligationLedger
from .models import Evidence, PublicEvent


class RollingEvidenceUpdater:
    """Consumes observed bytes only. It has no tool execution or model client."""
    def __init__(self, prefix: EvidenceLedger):
        self.evidence = prefix.clone()
        self.obligations = ObligationLedger(prefix.view)
        self.obligations.update(self.evidence)

    def observe(self, event: PublicEvent) -> Evidence:
        appended = self.evidence.append(event)
        self.obligations.update(self.evidence)
        return appended
