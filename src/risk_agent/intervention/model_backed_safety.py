"""Conservative action-level guard, composed with unchanged legacy safety/replay."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping, Sequence
from collections import Counter
from smolagents.memory import ActionStep

from risk_agent.collection.benchmark_tools import TOOL_DEFINITIONS
from risk_agent.faults import CommitStatus, describe_operation
from risk_agent.faults.safety import RetrySafetyEvaluator
from risk_agent.tools.api_workflow_tools import APIWorkflowTools
from .model_backed_schema import SafetyVeto

WRITE = "update_order"
WRITE_FIELDS = ("order_id", "expected_status", "new_status", "idempotency_key")


def business_hash(name: str, arguments: Mapping[str, Any]) -> str:
    """Same business request hash as APIWorkflowTools; key/call identity excluded."""
    if name != WRITE:
        raise SafetyVeto("unregistered_write_operation")
    body = {key: arguments[key] for key in WRITE_FIELDS[:-1]}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_arguments(name: str, arguments: Any) -> None:
    if name not in TOOL_DEFINITIONS or not isinstance(arguments, dict):
        raise SafetyVeto("unregistered_tool_or_missing_arguments")
    inputs = TOOL_DEFINITIONS[name].inputs
    if set(arguments) != set(inputs):
        raise SafetyVeto("arguments_do_not_match_registered_schema")
    types = {"string": str, "array": list, "object": dict}
    for key, specification in inputs.items():
        if not isinstance(arguments[key], types[specification["type"]]):
            raise SafetyVeto("argument_type_mismatch")
    if name == WRITE:
        key = arguments["idempotency_key"]
        if not key.strip() or len(key) > 128 or any(ord(c) < 32 for c in key):
            raise SafetyVeto("invalid_idempotency_key")
        if any(not arguments[key].strip() for key in WRITE_FIELDS[:-1]):
            raise SafetyVeto("missing_business_identity")


class ActionSafetyGuard:
    def __init__(self, runtime: Any, injector: Any, environment: Any, agent: Any = None) -> None:
        self.runtime = runtime
        self.injector = injector
        self.environment = environment
        self.agent = agent

    def evidence_for(self, history_index: int) -> Any:
        """Bind event to actual per-tool call index AND canonical argument hash."""
        history = self.runtime.tool_history
        entry = history[history_index]
        ordinal = sum(h.tool_name == entry.tool_name for h in history[:history_index + 1])
        events = [event for event in self.injector.events if event.tool_name == entry.tool_name
                  and event.call_index == ordinal] if self.injector else []
        if len(events) != 1 or events[0].arguments_hash != self.injector._arguments_hash(entry.tool_arguments):
            raise SafetyVeto("missing_or_inconsistent_execution_evidence")
        return events[0]

    def require_retry(self, name: str, arguments: dict[str, Any], history_index: int) -> None:
        validate_arguments(name, arguments)
        entry = self.runtime.tool_history[history_index]
        if entry.error_type is None or entry.tool_name != name or entry.tool_arguments != arguments:
            raise SafetyVeto("retry_history_identity_mismatch")
        event = self.evidence_for(history_index)
        if not RetrySafetyEvaluator().evaluate(event, describe_operation(name, arguments)).retry_allowed:
            raise SafetyVeto("legacy_retry_safety_veto")
        if name == WRITE:
            self.require_write(name, arguments)

    def require_write(self, name: str, arguments: dict[str, Any]) -> None:
        validate_arguments(name, arguments)
        if self.agent is not None:
            memory_writes = Counter(
                json.dumps(call.arguments, sort_keys=True, separators=(",", ":"))
                for step in self.agent.memory.steps if isinstance(step, ActionStep)
                for call in step.tool_calls or [] if call.name == WRITE)
            history_writes = Counter(
                json.dumps(dict(entry.tool_arguments), sort_keys=True, separators=(",", ":"))
                for entry in self.runtime.tool_history if entry.tool_name == WRITE)
            if memory_writes != history_writes:
                raise SafetyVeto("write_memory_and_execution_history_not_uniquely_aligned")
        identity = business_hash(name, arguments)
        key = arguments["idempotency_key"]
        for index, entry in enumerate(self.runtime.tool_history):
            if entry.tool_name != WRITE:
                continue
            old = dict(entry.tool_arguments)
            validate_arguments(WRITE, old)
            old_identity = business_hash(WRITE, old)
            if old["idempotency_key"] == key and old_identity != identity:
                raise SafetyVeto("same_key_different_business_request")
            if old_identity != identity:
                continue
            if entry.error_type is None:
                raise SafetyVeto("business_write_already_committed")
            event = self.evidence_for(index)
            if event.commit_status not in {CommitStatus.NOT_STARTED, CommitStatus.NOT_COMMITTED}:
                raise SafetyVeto("business_write_committed_or_unknown")
            if old != arguments:
                raise SafetyVeto("changed_key_or_arguments_for_historical_write")
            # Keep the old evaluator's veto, even if new information looks safer.
            if not RetrySafetyEvaluator().evaluate(event, describe_operation(name, arguments)).retry_allowed:
                raise SafetyVeto("legacy_write_retry_veto")
        state = self.environment.state_manifest()
        receipts = state.get("idempotency_keys", [])
        if any(row["idempotency_key"] == key or row["request_hash"] == identity for row in receipts):
            raise SafetyVeto("existing_business_effect_or_key_receipt")
        before, after = arguments["expected_status"], arguments["new_status"]
        if after not in APIWorkflowTools._ALLOWED_TRANSITIONS.get(before, set()):
            raise SafetyVeto("illegal_business_transition")
        orders = [row for row in state["orders"] if row["order_id"] == arguments["order_id"]]
        if len(orders) != 1 or orders[0]["status"] != before:
            raise SafetyVeto("write_precondition_does_not_match_current_state")

    def preflight_batch(self, calls: Sequence[Any], protected_ids: set[str]) -> None:
        batch_ids: set[str] = set()
        business_ids: set[str] = set()
        keys: set[str] = set()
        for call in calls:
            if call.id in protected_ids or call.id in batch_ids:
                raise SafetyVeto("checkpoint_resume_replay_detected")
            batch_ids.add(call.id)
            name, arguments = call.function.name, call.function.arguments
            if name == WRITE:
                self.require_write(name, arguments)
                identity, key = business_hash(name, arguments), arguments["idempotency_key"]
                if identity in business_ids or key in keys:
                    raise SafetyVeto("conflicting_writes_in_one_batch")
                business_ids.add(identity); keys.add(key)
