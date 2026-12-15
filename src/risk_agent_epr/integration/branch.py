"""One independent EPR branch on the existing Checkpoint/Agent/tool machinery."""
from __future__ import annotations

import copy
from dataclasses import asdict
import json
from pathlib import Path
import time

from smolagents.memory import ActionStep, TaskStep
from smolagents.monitoring import Timing
from smolagents.agents import ToolOutput
from risk_agent.agent import AgentStateAdapter, ModelRequestRejected
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.collection.day5_gate import checkpoint_inventory
from risk_agent.intervention.production_adapter import ResourceLease
from risk_agent.intervention.model_backed_safety import ActionSafetyGuard
from risk_agent.intervention.model_backed_schema import SafetyVeto, EvidenceWriteFailure, InputContractViolation
from risk_agent.intervention.model_backed_runner import write_json, exception_chain, budget_rejection
from risk_agent_epr.models import digest
from risk_agent_epr.validator import validate
from risk_agent_epr.updater import RollingEvidenceUpdater

from .harness import restore_branch, admit_offline
from .context import build_context
from .path_evidence import PathEvidenceLedger
from .planner import PlanGenerator, decode_tool_envelope, FINAL_PROMPT
from .executor import ControlledExecutor, validate_binding, memory_error, finalize_action
from risk_agent.monitoring.provider_response_audit import AuditPersistenceError, ProviderResponseAudit, sanitize_audit_value
from .context_budget import ContextBlocked, fixture_meter
from .recorder import ResultRecorder, CandidateFailure, CandidateAuditFailure, error_detail
from .budget import MAX_CONTROLLED_TOOLS


def final_answer(state, tools, recorder, *, request=None):
    agent, model = state.agent, state.model
    state.budget.require(models=1, tokens=9216, steps=1)
    agent.memory.steps.append(TaskStep(task=FINAL_PROMPT))
    if request is None:
        messages = agent.write_memory_to_messages()
    else:
        messages, tools = request
    choice = {"type": "function", "function": {"name": "final_answer"}}
    state.budget.check_input(messages, tools, choice, "final", recorder)
    response = state.budget.generate("final", messages, tools, choice)
    if ProviderResponseAudit.response_summary(response)["finish_reason"] == "length":
        model.record_parsing_outcome(response, parsing_status="failed", reason="truncated_final_answer")
        raise CandidateFailure("TRUNCATED_OUTPUT", "final_answer_finish_reason_length")
    response = decode_tool_envelope(response)
    calls = response.tool_calls or []
    if len(calls) != 1 or calls[0].function.name != "final_answer":
        model.record_parsing_outcome(response, parsing_status="failed", reason="unexpected_tool_after_EPR_plan")
        raise ValueError("only_original_final_answer_after_execution")
    guard = ActionSafetyGuard(state.runtime, state.injector, state.environment, agent)
    guard.preflight_batch(calls, agent._protected_tool_call_ids or set())
    memory = ActionStep(step_number=agent.step_number, timing=Timing(start_time=time.time()),
        model_input_messages=messages, model_output_message=response, model_output=None)
    stream = agent.process_tool_calls(response, memory)
    result = None
    failure = CandidateAuditFailure()
    try:
        for event in stream:
            if isinstance(event, ToolOutput):
                result = event.output
                if event.is_final_answer:
                    memory.is_final_answer = True
                    state.budget.final_dispatch_completed = True
        model.record_parsing_outcome(response, parsing_status="success", reason="original_final_answer_executed")
    except BaseException as exc:
        failure.set_primary(exc, "final.execution")
        failure.attempt("final.memory_error", lambda: setattr(memory, "error", memory_error(agent, exc)))
        raise
    finally:
        finalize_action(agent, state.runtime, memory, stream, failure, "final")
    recorder.append("final_answer", dict(value=result, candidate_hash=digest(result), value_changed_by_EPR=False))
    return result


def _epr_provenance() -> dict:
    """Overridden by the registered provider only in the scoped runner."""
    return dict(evidence_role="offline_fixture_not_formal", real_qwen_calls=0)


def run_epr(*, root, directory, checkpoint, contract, client, runtime_hook=None, before_dispatch=None, clock=None,
            context_meter=None, owned_lease=None, planner_factory=None):
    admit_offline(client, checkpoint.task)
    original = None
    created = False
    lease = owned_lease if owned_lease is not None else ResourceLease(client, owned=True)
    recorder = ResultRecorder(directory)
    state = None
    primary_error = None
    result = dict(action="EPR", status="INFRASTRUCTURE_CENSORING", y=None,
        checkpoint_id=checkpoint.checkpoint_id, directory=str(directory), real_qwen_calls=None,
        research_dataset_eligible=False, evidence_role=None,
        candidate_requests=0, final_answer_requests=0, fallback_used=False, correction_requests=0)
    try:
        directory.mkdir(parents=True, exist_ok=False, mode=0o700)
        created = True
        original = checkpoint_inventory(checkpoint.checkpoint_path)
        state = restore_branch(checkpoint, contract, client, directory, root)
        # The outer lease owns the provider even when restore construction fails.
        state.lease = lease
        state.budget.meter = context_meter if context_meter is not None else fixture_meter()
        state.budget.contract = contract
        if clock is not None:
            state.budget.clock = clock
            state.budget.branch_started = clock()
            state.model.task_clock = clock
            state.model.task_started = clock()-state.budget.source_consumed["wall_seconds"]
            result["synthetic_clock"] = True
        result.update(initial_hashes=state.hashes, six_hashes_match=True, initial_budget=state.initial_budget,
            initial_model_calls=state.model.model_calls_used, initial_step=state.agent.step_number,
            baseline_next_input_hash=state.baseline.next_model_input_hash,
            workspace=str(state.environment.workspace), sqlite_inode=state.environment.database_path.stat().st_ino,
            agent_id=id(state.agent), runtime_id=id(state.runtime), budget_id=id(state.runtime.budget),
            model_object_id=id(state.model), client_id=id(client), initial_generation=dict(state.model.kwargs))
        context_started = time.perf_counter_ns()
        frame = state.budget.frame(planning=True)
        context, ledger, obligations = build_context(public_task=contract.public_task, agent=state.agent,
            runtime=state.runtime, tools=list(state.agent.tools.values()), checkpoint_id=checkpoint.checkpoint_id, budget=frame)
        recorder.append("context", dict(public=context.body, hashes=context.hashes, planning=json.loads(context.planning_json)))
        result["context_hashes"] = context.hashes
        result["context_build_latency_ns"] = time.perf_counter_ns()-context_started
        if context.view.extraction_status == "UNKNOWN":
            result["status"] = "UNKNOWN"
        else:
            generator = (planner_factory or PlanGenerator)(root)
            plan_started = time.perf_counter_ns()
            raw, plan, tools = generator.generate(agent=state.agent, model=state.model, baseline=state.baseline,
                context=context, budget=state.budget, recorder=recorder)
            result["planning_phase_latency_ns"] = time.perf_counter_ns()-plan_started
            result["candidate_plan_hash"] = digest(raw)
            candidate_audit = next(r["value"] for r in recorder.rows if r["kind"] == "candidate")
            result.update(intervention_prompt_hash=candidate_audit["instruction_hash"],
                action_delta_hash=candidate_audit["action_delta_hash"],
                expected_first_model_input_hash=candidate_audit["expected_first_model_input_hash"])
            start = time.perf_counter_ns()
            verdict = validate(context.view, ledger, plan, frame, at_step=state.agent.step_number,
                obligations=obligations)
            validation_ns = time.perf_counter_ns()-start
            recorder.append("initial_validation", dict(result=verdict.to_dict(), latency_ns=validation_ns,
                context_budget=dict(consumed=json.loads(frame.consumed_json), planning_reserved=json.loads(frame.reserved_json)),
                actual_cumulative_budget=state.budget.spent()))
            result.update(validator=verdict.to_dict(), validation_latency_ns=validation_ns)
            if verdict.decision != "ACCEPT":
                result["status"] = verdict.decision
            else:
                estimate = json.loads(plan.budget_estimate_json)
                if len(plan.steps) > MAX_CONTROLLED_TOOLS:
                    raise ModelRequestRejected("tool_call_budget:d10c_epr_phase_cap")
                if estimate.get("agent_steps", 0) < len(plan.steps):
                    raise ModelRequestRejected("d10c_execution_step_budget_underestimated")
                if estimate.get("model_requests") != 0 or estimate.get("joint_tokens") != 0:
                    raise ValueError("controlled_execution_estimate_cannot_add_model_requests")
                if any(i.violation_code == "REDUNDANT_AGGREGATE" for i in verdict.issues):
                    raise ValueError("redundant_work_requires_public_revalidation_reason")
                for step in plan.steps:
                    validate_binding(step, set(state.agent.tools))
                if runtime_hook is not None:
                    runtime_hook(state)
                updater = RollingEvidenceUpdater(PathEvidenceLedger.from_prefix(ledger))
                executor = ControlledExecutor(agent=state.agent, model=state.model, runtime=state.runtime,
                    environment=state.environment, injector=state.injector, updater=updater, budget=state.budget, recorder=recorder)
                execution_started = time.perf_counter_ns()
                executed = executor.execute(plan, admission_decision=verdict, before_dispatch=before_dispatch)
                result["execution_phase_latency_ns"] = time.perf_counter_ns()-execution_started
                result["status"] = executed
                result["execution_evidence_hash"] = updater.evidence.revision_hash
                result["rolling_update_count"] = len(updater.evidence.events)-len(ledger.events)
                if executed == "EXECUTED":
                    final_request = getattr(generator, "final_request", None)
                    if final_request is None:
                        candidate = final_answer(state, tools, recorder)
                    else:
                        request = final_request(context, updater, state.agent, recorder)
                        candidate = final_answer(state, tools, recorder, request=request)
                    verification = ExpansionVerifier().verify(checkpoint.task, state.environment, candidate)
                    result.update(status="VERIFIED" if verification.passed else "VERIFICATION_FAILURE",
                        y=int(verification.passed), verifier=dict(passed=verification.passed, checks=dict(verification.checks)),
                        final_answer_hash=digest(candidate))
    except CandidateFailure as exc:
        primary_error = exc
        result.update(status=exc.status, generation_failure=exc.status, primary_exception=error_detail(exc.__cause__ or exc), reason=sanitize_audit_value(str(exc)),
                      exception_chain=sanitize_audit_value(exception_chain(exc)))
    except ContextBlocked as exc:
        primary_error = exc
        result.update(status="BLOCKED_CONTEXT_BUDGET", reason=str(exc), context_budget=exc.receipt)
    except (EvidenceWriteFailure, AuditPersistenceError) as exc:
        primary_error = exc
        result.update(status="INFRASTRUCTURE_CENSORING", failure_category="AUDIT_PERSISTENCE_FAILURE",
                      fatal_integrity=True, reason=sanitize_audit_value(str(exc)),
                      exception_chain=sanitize_audit_value(exception_chain(exc)))
        if isinstance(exc, CandidateAuditFailure):
            result.update(primary_exception=exc.primary, audit_errors=exc.audit_errors, finalization=exc.operations)
    except ModelRequestRejected as exc:
        primary_error = exc
        exhausted = budget_rejection(exc) is not None or str(exc) in {
            "d10c_shared_budget_exhaustion", "d10c_execution_step_budget_underestimated"}
        result.update(status="BLOCKED_BUDGET" if exhausted else "INFRASTRUCTURE_CENSORING", reason=str(exc),
                      fatal_integrity=not exhausted, exception_chain=exception_chain(exc))
    except SafetyVeto as exc:
        primary_error = exc
        result.update(status="SAFETY_VETO", reason=str(exc), exception_chain=exception_chain(exc))
    except InputContractViolation as exc:
        primary_error = exc
        result.update(status="INFRASTRUCTURE_CENSORING", reason=str(exc), fatal_integrity=True,
                      exception_chain=exception_chain(exc))
    except Exception as exc:
        primary_error = exc
        stop = state.agent._d10c_answer_stop if state else None
        if stop is not None and stop.final_seen and stop.candidate_present:
            verification = ExpansionVerifier().verify(checkpoint.task, state.environment, stop.candidate)
            result.update(status="FINAL_ANSWER_CONTRACT_FAILURE", y=int(verification.passed),
                          verifier=dict(passed=verification.passed, checks=dict(verification.checks)),
                          final_answer_hash=digest(stop.candidate), final_answer_was_repaired=False)
        else:
            local_binding_rejection = result.get("validator", {}).get("decision") == "ACCEPT" and isinstance(exc, ValueError)
            result.update(status="REJECT" if local_binding_rejection else "INFRASTRUCTURE_CENSORING",
                          fatal_integrity=not local_binding_rejection)
        result.update(reason=str(exc), exception_chain=exception_chain(exc))
    finally:
        failure = CandidateAuditFailure(primary_error)
        provenance = failure.attempt("provider.provenance", _epr_provenance)
        if provenance is not None:
            result.update(provenance)
        failure.attempt("lease.close", lease.close)
        release = failure.attempt("lease.receipt", lease.receipt)
        result["resource_release"] = release
        if release is not None and (release["cleanup_errors"] or release.get("closed") is not True):
            def release_failed():
                raise RuntimeError("owned_resource_release_incomplete")
            failure.attempt("lease.release_verified", release_failed)
        if state is not None:
            receipt = failure.attempt("budget.receipt", state.budget.receipt)
            result["budget"] = receipt
            result["budget_receipt_available"] = receipt is not None
            if receipt is not None and not receipt["steps_verified"]:
                result.update(status="INFRASTRUCTURE_CENSORING", y=None, fatal_integrity=True,
                              accounting_error="EPR_step_events_do_not_reconcile")
            def observed_costs():
                delegated = sum(r.model_calls_used_after-r.model_calls_used_before for r in state.model.requests)
                return dict(model_requests=delegated, candidate_requests=min(1, delegated),
                    final_answer_requests=max(0, delegated-1),
                    tool_attempts=len(state.runtime.tool_history)-state.budget.source_consumed["tool_attempts"],
                    actual_first_model_input_hash=state.model.requests[0].input_hash if state.model.requests else None,
                    first_input_contract_verified=state.model.requests[0].first_request_contract_verified if state.model.requests else False)
            observed = failure.attempt("observed_costs", observed_costs)
            if observed is not None:
                result.update(observed)
            for row in recorder.rows:
                if row["kind"] == "candidate_input":
                    result.update(row["value"])
            result["residual_validation_latency_ns"] = sum(row["value"]["latency_ns"] for row in recorder.rows if row["kind"] == "residual_validation")
            result["candidate_parse_latency_ns"] = sum(row["value"]["parse_latency_ns"] for row in recorder.rows if row["kind"] == "candidate")
            result["costs_include_all_phases"] = receipt is not None and observed is not None
            for name, value in (("final_agent_state.json", lambda: AgentStateAdapter.capture(state.agent).to_dict()),
                                ("final_runtime.json", lambda: state.runtime.to_dict()),
                                ("model_requests.json", lambda: [{**asdict(r), "canonical_bytes": r.canonical_bytes.decode()} for r in state.model.requests])):
                failure.attempt("persist:"+name, lambda name=name, value=value: write_json(directory/name, value()))
            result["_retained"] = state
        after = failure.attempt("checkpoint_inventory", lambda: checkpoint_inventory(checkpoint.checkpoint_path))
        result["source_unchanged"] = after == original if after is not None and original is not None else None
        if result["source_unchanged"] is not True:
            result.update(status="INFRASTRUCTURE_CENSORING", y=None, fatal_integrity=True)
        if failure.original is not None:
            result["primary_exception"] = failure.primary
        if failure.audit_errors:
            result.update(status="INFRASTRUCTURE_CENSORING", y=None, fatal_integrity=True,
                secondary_errors=failure.audit_errors, finalization=failure.operations,
                failure_category="AUDIT_PERSISTENCE_FAILURE")
            result["persistence_errors"] = [dict(artifact=e["phase"].split(":",1)[1], exception_chain=[e])
                for e in failure.audit_errors if e.get("phase", "").startswith("persist:")]
        if created:
            failure.attempt("persist:result.json", lambda: write_json(directory/"result.json",
                {k:v for k,v in result.items() if k != "_retained"}))
            if failure.operations["persist:result.json"] == "failed":
                failure.raise_if_failed()
        elif primary_error is not None:
            raise primary_error
    return result
