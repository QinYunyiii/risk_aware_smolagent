"""Mechanical plan-to-registry binding through the original Agent dispatcher."""
from __future__ import annotations

from dataclasses import asdict, replace
import copy
import json
import time
import uuid

from smolagents.agents import ToolOutput
from smolagents.memory import ActionStep
from smolagents.monitoring import Timing
from smolagents.utils import AgentError, AgentExecutionError
from risk_agent.agent import AgentStateAdapter, ModelRequestRejected
from risk_agent.intervention.model_backed_safety import ActionSafetyGuard, validate_arguments
from risk_agent.intervention.model_backed_schema import SafetyVeto, InputContractViolation
from risk_agent.monitoring.provider_response_audit import AuditPersistenceError
from risk_agent.intervention.offline_provider import tool_message
from risk_agent.faults import describe_operation
from risk_agent_epr.models import CandidatePlan, PublicEvent, canonical, digest
from risk_agent_epr.validator import validate
from .recorder import CandidateAuditFailure

EXECUTABLE = frozenset({"read_csv", "filter_data", "filter_records", "aggregate_data", "aggregate_records", "read_file", "list_files"})


def validate_binding(step, registered: set[str]) -> None:
    if step.operation not in EXECUTABLE or step.operation not in registered:
        raise ValueError("unmapped_or_unregistered_operation")
    if step.operation in ("filter_data", "filter_records") and len(step.predicates) != 1:
        raise ValueError("one_predicate_per_real_filter_call")
    if step.operation in ("filter_records", "aggregate_records") and len(step.depends_on) != 1:
        raise ValueError("one_real_records_input_required")
    if step.operation in ("aggregate_data", "aggregate_records") and step.metric_semantics not in ("mean", "sum", "row_count"):
        raise ValueError("unsupported_aggregate_binding")
    if step.operation in ("read_csv", "read_file", "filter_data", "aggregate_data", "list_files"):
        from risk_agent.benchmark.schema import validate_relative_path
        validate_relative_path(step.source)


def arguments_for(step, ledger, bindings: dict[str, str]) -> dict:
    name = step.operation
    args = {}
    if name in ("read_csv", "read_file", "filter_data", "aggregate_data"):
        args["path"] = step.source
    if name == "list_files":
        args["directory"] = step.source
    if name in ("filter_records", "aggregate_records"):
        ref = bindings.get(step.depends_on[0], step.depends_on[0])
        if ref not in ledger.current:
            raise ValueError("execution_dependency_missing")
        evidence = ledger.current[ref]
        if evidence.status in ("ERROR_ONLY", "INVALIDATED", "CONFLICTED", "UNKNOWN"):
            raise ValueError("execution_dependency_unusable")
        args["records"] = evidence.payload
        if not isinstance(args["records"], list) or not all(isinstance(r, dict) for r in args["records"]):
            raise ValueError("records_argument_type_mismatch")
        if step.input_payload_hash and digest(args["records"]) != step.input_payload_hash:
            raise ValueError("validated_payload_changed")
    if name in ("filter_data", "filter_records"):
        p = step.predicates[0]
        args.update(column=p.column, operator=p.operator, value=p.value)
    if name in ("aggregate_data", "aggregate_records"):
        args.update(group_by=step.group_by, value_column=step.column,
                    operation="count" if step.metric_semantics == "row_count" else step.metric_semantics)
    if isinstance(args.get("records"), list) and args["records"]:
        columns = set.intersection(*(set(r) for r in args["records"]))
        for key in ("column", "group_by", "value_column"):
            if key in args and args[key] not in columns:
                raise ValueError("argument_column_absent_from_public_records")
    validate_arguments(name, args)
    if not describe_operation(name, args).read_only:
        raise SafetyVeto("d10c_read_only_required")
    return args


def residual(plan, remaining, bindings, updater, budget):
    steps = tuple(replace(s, depends_on=tuple(bindings.get(x, x) for x in s.depends_on)) for s in remaining)
    estimate = json.loads(plan.budget_estimate_json)
    estimate["tool_attempts"] = len(steps)
    estimate["agent_steps"] = len(steps)
    frame = budget.frame()
    preserved = tuple(dict.fromkeys((*plan.preserved_evidence_ids,
        *(e.evidence_id for e in updater.evidence.current.values() if e.lock_eligibility == "VERIFIED_PRESERVE"))))
    return replace(plan, steps=steps, preserved_evidence_ids=preserved,
        consumed_budget_json=frame.consumed_json, budget_estimate_json=canonical(estimate)), frame


def dispatch(agent, model, runtime, guard, name, arguments, call_id, budget):
    message = tool_message(name, arguments, call_id)
    message.token_usage = None
    guard.preflight_batch(message.tool_calls, agent._protected_tool_call_ids or set())
    step = ActionStep(step_number=agent.step_number+1, timing=Timing(start_time=time.time()),
        model_input_messages=agent.write_memory_to_messages(), model_output_message=message, model_output=None)
    agent.step_number += 1
    budget.record_step("controlled", call_id)
    stream = agent.process_tool_calls(message, step)
    outputs = []
    failure = CandidateAuditFailure()
    try:
        for output in stream:
            if isinstance(output, ToolOutput):
                outputs.append(output.output)
    except BaseException as exc:
        # ActionStep serialization requires AgentError.dict(). Keep the original
        # exception as the raised cause; this wrapper is only its memory form.
        failure.set_primary(exc, "dispatch.execution")
        failure.attempt("dispatch.memory_error", lambda: setattr(step, "error", memory_error(agent, exc)))
        raise
    finally:
        finalize_action(agent, runtime, step, stream, failure, "dispatch")
    return outputs[-1] if outputs else None


def finalize_action(agent, runtime, step, stream, failure: CandidateAuditFailure, phase: str) -> None:
    failure.attempt(phase+".stream.close", stream.close)
    failure.attempt(phase+"._finalize_step", lambda: agent._finalize_step(step))
    failure.attempt(phase+".memory.append", lambda: agent.memory.steps.append(step))
    if all(failure.operations[phase+suffix] == "succeeded" for suffix in ("._finalize_step", ".memory.append")):
        snapshot = failure.attempt(phase+".snapshot", lambda: AgentStateAdapter.capture(agent))
        if snapshot is not None:
            failure.attempt(phase+".runtime_snapshot", lambda: setattr(runtime, "agent_memory",
                copy.deepcopy(snapshot.payload["memory"]["steps"])))
    else:
        failure.operations[phase+".snapshot"] = "unavailable"
    failure.raise_if_failed()


def memory_error(agent, exc: Exception) -> AgentError:
    return exc if isinstance(exc, AgentError) else AgentExecutionError(f"{type(exc).__name__}: {exc}", agent.logger)


class ControlledExecutor:
    def __init__(self, *, agent, model, runtime, environment, injector, updater, budget, recorder):
        self.agent, self.model, self.runtime = agent, model, runtime
        self.updater, self.budget, self.recorder = updater, budget, recorder
        self.guard = ActionSafetyGuard(runtime, injector, environment, agent)
        self.bindings = {}

    def execute(self, plan, *, admission_decision, before_dispatch=None):
        if admission_decision.decision != "ACCEPT":
            raise PermissionError("validator_accept_required_before_execution")
        sealed = digest(plan.summary())
        for step in plan.steps:
            validate_binding(step, set(self.agent.tools))
        for index, step in enumerate(plan.steps):
            if digest(plan.summary()) != sealed:
                raise InputContractViolation("accepted_candidate_changed")
            proposed, frame = residual(plan, plan.steps[index:], self.bindings, self.updater, self.budget)
            validation_start = time.perf_counter_ns()
            verdict = validate(self.updater.evidence.view, self.updater.evidence, proposed, frame,
                at_step=self.agent.step_number, obligations=self.updater.obligations)
            self.recorder.append("residual_validation", dict(candidate_hash=sealed, projection_hash=digest(proposed.summary()),
                latency_ns=time.perf_counter_ns()-validation_start,
                remaining_step_ids=[s.step_id for s in proposed.steps], result=verdict.to_dict(), actual_budget=self.budget.spent()))
            if verdict.decision != "ACCEPT":
                return verdict.decision
            self.budget.require(tools=1, steps=1)
            arguments = arguments_for(step, self.updater.evidence, self.bindings)
            expected = canonical(arguments)
            if before_dispatch is not None:
                before_dispatch(step, arguments)
            if canonical(arguments) != expected:
                raise InputContractViolation("actual_arguments_differ_from_validated_binding")
            self.budget.require(tools=1, steps=1)
            call_id = "epr_"+uuid.uuid4().hex
            before = len(self.runtime.tool_history)
            self.recorder.append("dispatch", dict(candidate_hash=sealed, step_id=step.step_id,
                binding_hash=digest([asdict(step), arguments]), arguments_hash=digest(arguments), call_id=call_id))
            error = None
            try:
                dispatch(self.agent, self.model, self.runtime, self.guard, step.operation, arguments, call_id, self.budget)
            except (ModelRequestRejected, AuditPersistenceError):
                # A boundary refusal before dispatch legitimately has no tool
                # receipt; do not replace it with a misleading schema error.
                raise
            except Exception as exc:
                error = exc
            if len(self.runtime.tool_history) != before+1:
                raise InputContractViolation("executed_tool_receipt_missing_or_duplicated")
            entry = self.runtime.tool_history[-1]
            if entry.tool_name != step.operation or dict(entry.tool_arguments) != arguments:
                raise InputContractViolation("actual_dispatch_differs_from_candidate")
            event = PublicEvent.create(call_id, len(self.updater.evidence.events)+1, self.agent.step_number,
                entry.tool_name, dict(entry.tool_arguments), entry.tool_result, error=entry.error_type is not None,
                source_ref="epr_execution:"+step.step_id)
            evidence = self.updater.observe(event)
            self.bindings[step.step_id] = evidence.evidence_id
            self.budget.sync()
            self.recorder.append("observation", dict(event_hash=event.source_hash, evidence=evidence.summary(),
                obligation_ledger=self.updater.obligations.history[-1], cumulative_budget=self.budget.spent()))
            if evidence.status in ("CONFLICTED", "INVALIDATED"):
                return "NEEDS_REFRESH"
            if error is not None:
                return "TOOL_EXECUTION_FAILURE"
        return "EXECUTED"
