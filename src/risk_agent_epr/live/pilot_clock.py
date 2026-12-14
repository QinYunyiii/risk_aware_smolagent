"""One local observation before D12-R1 opens its forward. Never adjust UTC."""
from __future__ import annotations

from datetime import datetime, timezone
import time

from risk_agent.agent.agent_state_adapter import canonical_hash
from .contracts import require

WAIT_SECONDS = 8
MIN_AGE_SECONDS = 4
NS = 1_000_000_000


def clock_policy() -> dict:
    return dict(wait_seconds=WAIT_SECONDS, minimum_utc_age_seconds=MIN_AGE_SECONDS, attempts=1)


def observe_clock(scope: dict) -> dict:
    before = time.monotonic_ns()
    time.sleep(WAIT_SECONDS)
    after = time.monotonic_ns()
    return dict(scope_sha256=canonical_hash(scope), before_ns=before, after_ns=after,
                raw_utc=datetime.now(timezone.utc).isoformat())


def check_clock(scope: dict, observation: dict) -> None:
    """Apply the same bounds live and in read-only replay, without moving either deadline."""
    require(set(observation) == {"scope_sha256", "before_ns", "after_ns", "raw_utc"}
            and observation["scope_sha256"] == canonical_hash(scope), "pilot_clock_binding")
    origin = scope["issued_monotonic_ns"]
    before, after = observation["before_ns"], observation["after_ns"]
    issued, end, now = (datetime.fromisoformat(s) for s in
                         (scope["issued_at"], scope["expires_at"], observation["raw_utc"]))
    require(all(t.tzinfo == timezone.utc for t in (issued, end, now)), "pilot_clock_timezone")
    lifetime = (end - issued).total_seconds()
    require(all(type(n) is int for n in (origin, before, after))
            and 0 <= origin <= before and after - before >= WAIT_SECONDS * NS
            and after - origin < lifetime * NS, "pilot_clock_elapsed")
    require(0 < lifetime <= 18000 and (now - issued).total_seconds() >= MIN_AGE_SECONDS
            and now < end, "pilot_clock_utc")
