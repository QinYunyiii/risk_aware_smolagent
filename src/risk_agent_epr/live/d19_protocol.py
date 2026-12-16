"""D19 offline design checks. Nothing here can authorize a live session."""
from __future__ import annotations

from dataclasses import dataclass
import math

from risk_agent_epr.integration.budget import LIMITS, SOURCE_LIMITS
from risk_agent_epr.models import digest
from .d19_tasks import schedule

DIMENSIONS = ("model_requests","joint_tokens","tool_attempts","agent_steps","wall_seconds")
CONTROL = dict(zip(DIMENSIONS,(2,18432,5,7,300)))
PARENT = {"ABC":dict(zip(DIMENSIONS,(19,118432,20,26,900))),
          "CDE":dict(zip(DIMENSIONS,(9,82944,18,24,900)))}
BATCH = dict(model_requests=376,joint_tokens=2558464,tool_attempts=464,agent_steps=608,
             http_requests=400,ssh_connections=73,cpu_rpc=864)
WINDOW, GUARD, PREFLIGHT, TASK, CLEANUP, BATCH_CLOSE = 18000,8,900,900,120,60


def cost_valid(cost, limit):
    return (set(cost) == set(limit) and all((type(v) is int or k == "wall_seconds" and type(v) is float)
            and math.isfinite(v) and 0 <= v <= limit[k] for k,v in cost.items()))


def branch_limit(source, arm):
    if not cost_valid(source,SOURCE_LIMITS) or arm not in ("A","B","C","D","E","F"):
        raise ValueError("invalid phase or source cost")
    return {k:min(v-source[k], CONTROL[k] if arm not in ("A","B") else v) for k,v in LIMITS.items()}


def budget():
    count = len(schedule())
    sums = {k:sum(PARENT[r.arms][k] for r in schedule()) for k in DIMENSIONS[:-1]}
    result = dict(**sums,http_requests=sums["model_requests"]+count,ssh_connections=3*count+1,
                  cpu_rpc=17*count+sums["model_requests"]+2*sum(len(r.arms.strip("AB")) for r in schedule()))
    if result != BATCH or count != 24:
        raise ValueError("unapproved batch budget")
    return result


def remaining(*, utc_elapsed, monotonic_elapsed):
    if any(type(v) not in (float,int) or not math.isfinite(v) or v<0 for v in (utc_elapsed,monotonic_elapsed)):
        raise ValueError("clock regression or malformed clock")
    return min(WINDOW-utc_elapsed,WINDOW-GUARD-monotonic_elapsed)


def can_start(available, *, preflight=True):
    return (type(available) in (float,int) and math.isfinite(available) and
            available > (PREFLIGHT if preflight else 0)+TASK+CLEANUP+BATCH_CLOSE)


@dataclass(frozen=True)
class Phase:
    slot: int
    cohort: str
    arm: str
    checkpoint: str
    ceiling: dict
    prefix: str

    @property
    def binding(self):
        return digest(vars(self))


class OfflineParent:
    """Finite accounting state machine for scripted branches, no network or trust-store methods."""
    def __init__(self,slot):
        if type(slot) is not int or not 1 <= slot <= 24:
            raise ValueError("unassigned slot")
        self.spec = schedule()[slot-1]
        self.phases = ["source",*self.spec.arms]
        self.receipts = []
        self.active = None
        self.cp = None
        self.closed = False

    def begin(self, arm):
        if self.active or self.closed or not self.phases or self.phases[0] != arm:
            raise PermissionError("bad phase, duplicate or out of order")
        limit = SOURCE_LIMITS.copy() if arm=="source" else branch_limit(self.receipts[0]["cost"],arm)
        phase = Phase(self.spec.slot,self.spec.arms,arm,self.cp or "source",limit,digest(self.receipts))
        self.active = phase.binding
        return phase

    def finish(self,phase,cost,*,cp=None,clean=True):
        if (self.closed or self.active != phase.binding or clean is not True or not cost_valid(cost,phase.ceiling)
                or phase.prefix != digest(self.receipts) or (phase.arm!="source" and self.cp != cp)):
            self.closed = True
            raise PermissionError("failed settlement")
        total = {k:sum(row["cost"][k] for row in self.receipts)+cost[k] for k in DIMENSIONS}
        if not cost_valid(total,PARENT[self.spec.arms]):
            self.closed = True
            raise PermissionError("parent exhausted")
        self.receipts.append(dict(arm=phase.arm,phase=phase.binding,cost=cost.copy(),checkpoint=cp))
        self.active = None
        self.phases.pop(0)
        if phase.arm=="source":
            self.cp = cp
            if cp is None:
                self.phases.clear()
        self.closed = not self.phases
