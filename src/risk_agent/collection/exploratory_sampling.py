"""Public, outcome-blind boundary selection; no checkpoint schema changes."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from risk_agent.agent.agent_state_adapter import canonical_hash


@dataclass(frozen=True)
class PublicBoundary:
    step: int
    calls: tuple[tuple[str, dict[str, Any]], ...]
    tool_error: bool = False
    explicit_no_progress: bool = False
    terminal: bool = False


class PublicDecisionSampler:
    """Observe each settled ActionStep once, commit triggers only after capture.

    Failed captures consume the first error/repetition/fixed event: there is no
    retrospective replacement. The first-eligible trigger remains pending until
    an actually eligible capture. Repeated reads are not labelled no-progress.
    """
    def __init__(self) -> None:
        self.batches = 0
        self.captures = 0
        self.seen: set[str] = set()
        self.observed: set[str] = set()
        self.last_step = 0

    def observe(self, boundary: PublicBoundary) -> tuple[str, ...]:
        if boundary.step <= self.last_step:
            raise ValueError('boundary_replayed_or_out_of_order')
        self.last_step = boundary.step
        if boundary.terminal or not boundary.calls:
            return ()
        self.batches += 1
        signatures = [canonical_hash({'name': n, 'arguments': a}) for n, a in boundary.calls]
        repeated = any(s in self.seen for s in signatures) or len(set(signatures)) < len(signatures)
        self.seen.update(signatures)
        reasons = []
        if not self.captures:
            reasons.append('first_eligible')
        candidates = [('first_public_tool_error', boundary.tool_error),
                      ('fixed_tool_batch', self.batches == 3),
                      ('first_repeat_or_no_progress', repeated or boundary.explicit_no_progress)]
        for name, present in candidates:
            if present and name not in self.observed:
                self.observed.add(name)
                reasons.append(name)
        return tuple(reasons) if self.captures < 4 else ()

    def captured(self) -> None:
        if self.captures >= 4:
            raise ValueError('checkpoint_limit')
        self.captures += 1
