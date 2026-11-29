"""Typed controller RETRY and explicit, independently checked public input deltas."""
from __future__ import annotations

import copy
import hashlib
import time
import uuid
from dataclasses import replace
from typing import Any

from smolagents.agents import AgentError
from smolagents.memory import ActionStep, TaskStep
from smolagents.monitoring import Timing

from risk_agent.agent.agent_state_adapter import AgentStateAdapter, canonical_hash, serialize_memory_step
from .model_backed_schema import Action, InputContractViolation
from .offline_provider import tool_message


def public_retry_target(agent: Any, runtime: Any) -> tuple[Any, int] | None:
    """Applicability has no access to fault plans, truth, verifier or labels."""
    actions = [s for s in agent.memory.steps if isinstance(s, ActionStep)]
    if not actions:
        return None
    last = actions[-1]
    calls = last.tool_calls or []
    text = str(last.error) if last.error else ""
    if len(calls) != 1 or not last.error or not (
            "Timeout: tool request timed out" in text or "503 Service Unavailable: operation was not started" in text):
        return None
    call = calls[0]
    # Last execution, not an arbitrary older failure selected to suit an action.
    if not runtime.tool_history:
        return None
    entry = runtime.tool_history[-1]
    if (entry.tool_name != call.name or entry.tool_arguments != call.arguments
            or entry.error_type is None or sum(c.id == call.id for a in actions for c in a.tool_calls or []) != 1):
        return None
    return call, len(runtime.tool_history) - 1


class ActionInputContract:
    """Protect the original Memory prefix and allow one typed registered suffix.

    Contract construction checks the prefix against the verified checkpoint, not
    an arbitrary modified live snapshot. RecordingModel then checks the exact
    canonical request, schema, identity and all live counters before delegation.
    """

    def __init__(self, agent: Any, baseline: Any, action: Action, prompt: str | None) -> None:
        self.prefix = [serialize_memory_step(s) for s in agent.memory.steps]
        self.prefix_messages_hash = canonical_hash(AgentStateAdapter.capture(agent).payload["canonical_next_model_input"])
        if self.prefix_messages_hash != baseline.next_model_input_hash:
            raise InputContractViolation("baseline_next_input_mismatch")
        self.baseline = baseline
        self.action = action
        self.prompt = prompt
        self.original_task = agent.task
        self.suffix: list[Any] = []

    def register(self, step: Any) -> None:
        if self.suffix:
            raise InputContractViolation("only_one_registered_action_delta")
        if self.action is Action.REPLAN:
            if type(step) is not TaskStep or step.task != self.prompt:
                raise InputContractViolation("replan_instruction_differs_from_frozen_instruction")
        elif self.action is Action.RETRY:
            if type(step) is not ActionStep or len(step.tool_calls or []) != 1:
                raise InputContractViolation("retry_requires_real_typed_action_step")
        else:
            raise InputContractViolation("continue_must_not_add_memory")
        self.suffix = [serialize_memory_step(step)]

    def bind(self, agent: Any, runtime: Any, model: Any) -> tuple[Any, dict[str, Any]]:
        actual_steps = [serialize_memory_step(s) for s in agent.memory.steps]
        if actual_steps != self.prefix + self.suffix or agent.task != self.original_task:
            raise InputContractViolation("unregistered_or_hidden_memory_delta")
        if (self.action is Action.CONTINUE) != (not self.suffix):
            raise InputContractViolation("missing_or_extra_action_delta")
        snapshot = AgentStateAdapter.capture(agent)
        messages = snapshot.payload["canonical_next_model_input"]
        digest = canonical_hash(messages)
        if self.action is Action.CONTINUE and digest != self.baseline.next_model_input_hash:
            raise InputContractViolation("continue_input_must_be_identical")
        b = runtime.budget
        extra_tool = int(self.action is Action.RETRY)
        extra_step = int(self.action is Action.RETRY)
        if (model.model_calls_used != self.baseline.model_calls_used
                or b.tool_calls_used != self.baseline.tool_calls_used+extra_tool
                or b.tokens_used != self.baseline.tokens_used
                or agent.step_number != self.baseline.step_number-1+extra_step
                or agent.max_steps != self.baseline.step_number-1+self.baseline.remaining_steps
                or (b.max_tokens, b.max_tool_calls, b.max_latency_seconds) != (
                    self.baseline.max_tokens, self.baseline.max_tool_calls, self.baseline.max_latency_seconds)):
            raise InputContractViolation("unregistered_action_budget_or_step_delta")
        expected = replace(self.baseline, messages=copy.deepcopy(messages), next_model_input_hash=digest,
            step_number=agent.step_number + 1, remaining_steps=agent.max_steps-agent.step_number,
            model_calls_used=model.model_calls_used, tool_calls_used=b.tool_calls_used,
            tokens_used=b.tokens_used, latency_seconds_used=b.latency_seconds_used)
        model.expect(expected)
        return snapshot, {
            "baseline_next_input_hash": self.baseline.next_model_input_hash,
            "intervention_prompt_hash": hashlib.sha256(self.prompt.encode()).hexdigest() if self.prompt else None,
            "action_delta_hash": canonical_hash(self.suffix),
            "expected_first_model_input_hash": digest,
            "actual_first_model_input_hash": None,
            "registered_action_delta": copy.deepcopy(self.suffix),
        }


def execute_controller_retry(agent: Any, runtime: Any, call: Any, guard: Any) -> tuple[Any, dict]:
    """One actual normal tool-dispatch step, without a free Provider request."""
    index = len(runtime.tool_history) - 1
    guard.require_retry(call.name, call.arguments, index)
    agent.model.require_task_tool_execution_allowed()
    agent.model.preflight_tool_call_batch(1)
    if agent.max_steps-agent.step_number < 2:
        raise InputContractViolation("retry_requires_step_for_tool_and_subsequent_model")
    before_steps = agent.max_steps-agent.step_number
    before_tools = runtime.budget.tool_calls_used
    new_id = f"controller_retry_{uuid.uuid4().hex}"
    message = tool_message(call.name, copy.deepcopy(call.arguments), new_id)
    message.token_usage = None  # Controller is not a model request; no synthetic token charge.
    step = ActionStep(step_number=agent.step_number+1, timing=Timing(start_time=time.time()),
        model_input_messages=agent.write_memory_to_messages(), model_output_message=message,
        model_output=None)
    agent.step_number += 1
    stream = agent.process_tool_calls(message, step)
    try:
        for _ in stream:
            pass
    except AgentError as exc:
        step.error = exc
    finally:
        stream.close()
        agent._finalize_step(step)
        agent.memory.steps.append(step)
        runtime.agent_memory = copy.deepcopy(AgentStateAdapter.capture(agent).payload["memory"]["steps"])
    if runtime.budget.tool_calls_used != before_tools+1 or agent.max_steps-agent.step_number != before_steps-1:
        raise InputContractViolation("controller_retry_accounting_inconsistent")
    return step, {"source_call_id": call.id, "tool_name": call.name,
        "original_arguments_hash": canonical_hash(call.arguments),
        "retry_arguments_hash": canonical_hash(step.tool_calls[0].arguments),
        "new_attempt_id": new_id, "tool_invocation_origin": "controller_retry",
        "controller_attempts": 1, "remaining_steps_before": before_steps,
        "remaining_steps_after": before_steps-1,
        "tool_calls_before": before_tools, "tool_calls_after": runtime.budget.tool_calls_used,
        "failed": step.error is not None}
