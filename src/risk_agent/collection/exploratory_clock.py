"""Audited, process-local authorization time for the v3 collection profile.

Anchor UTC once, advance by monotonic elapsed time, and accept forward UTC
corrections conservatively. A backward wall-clock correction cannot renew a
grant or put its current time before issuance. This is not an external time
attestation and must never be used to resurrect a persisted session.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import time
from typing import Callable

from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied

PROFILE = 'utc-monotonic-high-water-v1'


class AuthorizationClock:
    def __init__(self, path: Path, *, monotonic: Callable[[], float] = time.monotonic,
                 utc: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 on_failure: Callable[[], None] = lambda: None) -> None:
        self.monotonic, self.utc, self.on_failure = monotonic, utc, on_failure
        path.parent.mkdir(parents=True, exist_ok=True)
        # Never append a new grant's clock to an earlier grant's evidence.
        with path.open('x', encoding='utf-8'):
            pass
        self.path = path
        self._last_mono: float | None = None
        self._last_time: datetime | None = None
        self.sequence = 0
        self._audit_size = 0

    def __call__(self) -> datetime:
        try:
            mono, raw = self.monotonic(), self.utc()
            if (not math.isfinite(mono) or raw.tzinfo is None
                    or (self._last_mono is not None and mono < self._last_mono)):
                raise ValueError('invalid_authorization_clock_sample')
            raw = raw.astimezone(timezone.utc)
            projected = (raw if self._last_time is None else
                         self._last_time + timedelta(seconds=mono-self._last_mono))
            effective = max(raw, projected)
            row = dict(profile=PROFILE, sequence=self.sequence, monotonic=mono,
                raw_utc=raw.isoformat(), projected_utc=projected.isoformat(),
                effective_utc=effective.isoformat(),
                wall_correction_seconds=(raw-projected).total_seconds())
            with self.path.open('r+', encoding='utf-8') as stream:
                if os.fstat(stream.fileno()).st_size != self._audit_size:
                    raise ValueError('authorization_clock_evidence_size_changed')
                stream.seek(0, os.SEEK_END)
                stream.write(json.dumps(row, sort_keys=True)+'\n')
                stream.flush()
                os.fsync(stream.fileno())
                self._audit_size = os.fstat(stream.fileno()).st_size
            self._last_mono, self._last_time = mono, effective
            self.sequence += 1
            return effective
        except Exception as exc:
            self.on_failure()
            raise LiveAdmissionDenied('authorization_clock_or_audit_failed_closed') from exc
