"""Inherited five-dimensional accounting, with planning/final-answer reserves."""
from __future__ import annotations

from dataclasses import dataclass, field
import time

from smolagents.memory import ActionStep
from .context_budget import ContextMeter, ContextBlocked, wire_input

from risk_agent.agent import ModelRequestRejected
from risk_agent_epr.models import Budget

# Derived from the supported five-tool reread path, not copied from D9.
PROTOCOL_LIMITS = dict(model_requests=10, joint_tokens=50000, tool_attempts=12, agent_steps=10, wall_seconds=900)
LIMITS = dict(model_requests=9, joint_tokens=50000, tool_attempts=8, agent_steps=10, wall_seconds=300)
SOURCE_LIMITS = dict(model_requests=3, joint_tokens=27648, tool_attempts=3, agent_steps=3, wall_seconds=90)
REQUEST_JOINT_CAP = 9216  # reserve public context 8192 + completion 1024
MODEL_REQUEST_SECONDS = 30
MAX_CONTROLLED_TOOLS = 5
FINAL_RESERVE = dict(model_requests=1, joint_tokens=9216, tool_attempts=0, agent_steps=1, wall_seconds=30)
PLANNING_RESERVE = dict(FINAL_RESERVE)


@dataclass
class BranchBudget:
    agent: object
    model: object
    runtime: object
    checkpoint_id: str
    source_consumed: dict
    branch_started: float
    clock: object = time.monotonic
    highwater: dict = field(default_factory=dict)
    integrity_violation: str | None = None

    steps: list[dict] = field(default_factory=list)
    meter: ContextMeter = field(default_factory=lambda: ContextMeter("UNBOUND_TOKENIZER", None))
    contract: object = None
    wire_hash: str | None = None
    final_dispatch_completed: bool = False

    def check_input(self, messages, tools, choice, role, recorder) -> None:
        wire = wire_input(messages, tools, self.contract, self.model.underlying, choice)
        try:
            receipt = self.meter.inspect(wire)
        except ContextBlocked as exc:
            recorder.append("context_budget_blocked", {"role": role, **exc.receipt})
            raise
        recorder.append("context_budget", {"role": role, **receipt})
        self.wire_hash = receipt["wire_hash"]

    def record_step(self, role: str, reference: str) -> None:
        self.steps.append(dict(number=self.agent.step_number, role=role, reference=reference))

    def generate(self, role: str, messages, tools, choice):
        before = self.model.model_calls_used
        previous = self.agent.step_number
        self.agent.step_number += 1
        try:
            return self.model.generate(messages, tools_to_call_from=tools, tool_choice=choice)
        finally:
            if self.model.model_calls_used == before:
                self.agent.step_number = previous
            else:
                self.record_step(role, str(before + 1))

    def steps_verified(self) -> bool:
        floor = self.source_consumed["agent_steps"]
        numbers = [r["number"] for r in self.steps]
        if numbers != list(range(floor+1, self.agent.step_number+1)):
            return False
        requests = [r for r in self.model.requests if r.model_calls_used_after > r.model_calls_used_before]
        turns = [r for r in self.steps if r["role"] in ("planning", "final")]
        if [r["reference"] for r in turns] != [str(r.model_calls_used_after) for r in requests]:
            return False
        if [r["role"] for r in turns] != ["planning", "final"][:len(turns)]:
            return False
        events = {r["number"]: r for r in self.steps}
        actions = [s for s in self.agent.memory.steps if isinstance(s, ActionStep) and s.step_number > floor]
        seen = set()
        for step in actions:
            row = events.get(step.step_number)
            if not row or row["role"] not in ("controlled", "final") or step.step_number in seen:
                return False
            if row["role"] == "controlled" and step.tool_calls:
                if [c.id for c in step.tool_calls] != [row["reference"]]:
                    return False
            if row["role"] == "final" and self.final_dispatch_completed:
                if not step.is_final_answer or [c.name for c in step.tool_calls or []] != ["final_answer"]:
                    return False
            seen.add(step.step_number)
        required = {r["number"] for r in self.steps if r["role"] == "controlled" or
                    (r["role"] == "final" and self.final_dispatch_completed)}
        return required <= seen

    def sync(self) -> None:
        floor = max(self.source_consumed["wall_seconds"], self.highwater.get("wall_seconds", 0))
        if self.runtime.budget.latency_seconds_used < floor:
            self.integrity_violation = "d10c_cumulative_counter_decreased:wall_seconds"
        self.runtime.budget.latency_seconds_used = max(self.runtime.budget.latency_seconds_used,
            self.source_consumed["wall_seconds"]+self.clock()-self.branch_started)

    def spent(self, *, check=True) -> dict:
        b = self.runtime.budget
        accounted_steps = self.source_consumed["agent_steps"] + len(self.steps)
        if self.agent.step_number != accounted_steps:
            self.integrity_violation = "d10c_step_counter_mismatch"
        value = dict(model_requests=self.model.model_calls_used, joint_tokens=b.tokens_used,
                    tool_attempts=b.tool_calls_used, agent_steps=accounted_steps, wall_seconds=b.latency_seconds_used)
        floors = {k: max(v, self.highwater.get(k, v)) for k, v in self.source_consumed.items()}
        regressed = [k for k, v in floors.items() if value[k] < v]
        if regressed:
            self.integrity_violation = "d10c_cumulative_counter_decreased:"+",".join(regressed)
            if check:
                raise ModelRequestRejected(self.integrity_violation)
        if self.integrity_violation and check:
            raise ModelRequestRejected(self.integrity_violation)
        self.highwater = {k: max(v, self.highwater.get(k, v)) for k, v in value.items()}
        return value

    def frame(self, *, planning=False, final=True, sync=True) -> Budget:
        if sync:
            self.sync()
        return Budget.create(self.checkpoint_id+":EPR", LIMITS, self.spent(), inherited=self.source_consumed,
            reserved=PLANNING_RESERVE if planning else {}, minimum_followup=FINAL_RESERVE if final else {})

    def require(self, *, tools=0, steps=0, models=0, tokens=0) -> None:
        frame = self.frame(final=False)
        needed = dict(tool_attempts=tools, agent_steps=steps, model_requests=models, joint_tokens=tokens)
        if any(v > frame.remaining[k] for k, v in needed.items()) or frame.remaining["wall_seconds"] <= 0:
            raise ModelRequestRejected("d10c_shared_budget_exhaustion")
        if any(self.spent()[k] < v for k, v in self.source_consumed.items()):
            raise ModelRequestRejected("d10c_source_budget_reset")

    def receipt(self) -> dict:
        self.sync()
        raw = self.spent(check=False)
        charged = {k: max(v, self.highwater.get(k, v)) for k, v in raw.items()}
        unknown = sum(r.model_calls_used_after > r.model_calls_used_before and
            (r.prompt_tokens is None or r.completion_tokens is None) for r in self.model.requests)
        branch = {k: charged[k]-self.source_consumed[k] for k in LIMITS}
        remaining = {k: LIMITS[k]-charged[k] for k in LIMITS}
        if unknown:
            charged["joint_tokens"] = None
            branch["joint_tokens"] = None
            remaining["joint_tokens"] -= unknown*REQUEST_JOINT_CAP
        return dict(step_events=list(self.steps), steps_verified=self.steps_verified(),
                    final_dispatch_completed=self.final_dispatch_completed,
                    source_consumed=self.source_consumed, cumulative=charged, observed_counters=raw, limits=LIMITS,
                    branch_cost=branch, remaining=remaining, budget_reset=False,
                    actual_usage_complete=not unknown, reserved_unknown_usage={"joint_tokens": unknown*REQUEST_JOINT_CAP},
                    integrity_violation=self.integrity_violation, conservative_highwater_charge=bool(self.integrity_violation))
