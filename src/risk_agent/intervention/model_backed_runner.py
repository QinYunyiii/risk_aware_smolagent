"""Independent paired Agent execution using unchanged Checkpoint v2 machinery.

The execution engine consumes public Agent history, not evaluator plans. Day 3
ships only offline admission; a future live admission must be separately approved.
All actions use the same restore/dispatch/RecordingModel/resume/verifier path.
"""
from __future__ import annotations

import copy
import hashlib
import json
import time
import types
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml
from smolagents.agents import AgentGenerationError, AgentToolExecutionError, ToolOutput
from smolagents.memory import ActionStep, FinalAnswerStep, TaskStep, ToolCall

from risk_agent.agent import AgentStateAdapter, ModelRequestRejected, RecordingModel
from risk_agent.agent.agent_state_adapter import canonical_hash, serialize_memory_step
from risk_agent.benchmark import DeterministicVerifier, TaskEnvironment
from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.checkpoint import CheckpointManager
from risk_agent.collection.budget_boundary_audit import CheckpointableToolCallingAgent as BudgetAgent
from risk_agent.collection.output_contract import CheckpointableToolCallingAgent as LosslessAgent
from risk_agent.collection.continue_acceptance import AcceptanceRecordingModel
from risk_agent.collection.continue_gate import READONLY_REFRESH_POLICY, _prohibited_source_signatures
from risk_agent.collection.continue_outcome import ContinueLineage, ContinueOutcomeEvaluator, ContinueTermination
from risk_agent.collection.day5_gate import checkpoint_inventory, expected_request_from_checkpoint
from risk_agent.collection.formal_faults import FormalFaultConfig, FormalFaultInjector, create_formal_tools
from risk_agent.collection.benchmark_tools import restore_local_tool_adapter_state
from risk_agent.monitoring import ExecutionMonitor, JsonlTraceWriter, ProviderAuditContext, ProviderResponseAudit

from .model_backed_actions import ActionInputContract, execute_controller_retry, public_retry_target
from .model_backed_safety import ActionSafetyGuard
from .model_backed_schema import (Action, BranchStatus, CheckpointInput, EvidenceWriteFailure,
    InputContractViolation, OfflineExecutionConfig, ROLE, SafetyVeto)
from .offline_provider import OfflineScriptedModel


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


def exception_chain(exc: BaseException) -> list[dict[str, str]]:
    chain = []
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        chain.append({"type": type(exc).__name__, "message": str(exc)})
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return chain


def budget_rejection(exc: BaseException) -> str | None:
    """Only model-boundary resource rejections are budget exhaustion.

    A provider timeout, missing usage or input-contract mismatch is not evidence
    that the experiment's remaining budget was exhausted.
    """
    known = {"retry_step_budget", "task_wall_clock_budget", "context_token_budget",
        "model_call_budget", "token_budget", "latency_budget", "tool_call_budget",
        "terminal_model_call_budget", "terminal_token_budget", "terminal_latency_budget",
        "terminal_tool_call_budget", "token_budget_exceeded", "latency_budget_exceeded"}
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, ModelRequestRejected):
            message = str(exc)
            if message.startswith("Model request differs at ") and message.removeprefix("Model request differs at ") in {
                    "model_call_budget", "token_budget", "latency_budget", "tool_call_budget"}:
                return message.removeprefix("Model request differs at ")
            if message.split(":", 1)[0] in known:
                return message
            if message.startswith("post_response_") and any(code in message for code in (
                    "token_budget_exceeded", "latency_budget_exceeded")):
                return message
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return None


def publish_manifest(directory: Path) -> dict:
    inventory = checkpoint_inventory(directory)
    write_json(directory / "artifact_manifest.json", inventory)
    actual = checkpoint_inventory(directory)
    if any(actual.get(name) != item for name, item in inventory.items()):
        raise EvidenceWriteFailure("manifest_verification_failed")
    return inventory


class StrictToolWriter:
    def __init__(self, path: Path) -> None:
        self.writer = JsonlTraceWriter(path)

    def append(self, record: dict) -> None:
        try:
            self.writer.append(record)
        except Exception as exc:
            raise EvidenceWriteFailure("tool_audit_persistence_failure_after_execution") from exc


def build_agent(*, client: Any, runtime: Any, tools: list, directory: Path, task: Any,
                max_steps: int, max_model_calls: int, agent_class: Any = BudgetAgent,
                model_class: Any = AcceptanceRecordingModel, production_identity: dict | None = None) -> tuple[Any, Any]:
    audit = ProviderResponseAudit(directory / "provider_audit")
    context = ProviderAuditContext(run_id=directory.name, task_id=task.task_id, attempt_index=1,
        worker_id="worker-0", model_id=client.model_id, model_version="offline-fixture-v1",
        endpoint="offline://fixture", phase="intervention_offline")
    if production_identity is not None:
        context = ProviderAuditContext(run_id=directory.name,task_id=task.task_id,attempt_index=1,
            worker_id=production_identity['worker_id'],model_id=production_identity['model_id'],
            model_version=production_identity['model_version'],endpoint=production_identity['endpoint'],
            phase='intervention_live_pilot' if production_identity.get('transport_mode')=='LiveHTTPTransport' else 'production_adapter_offline')
    kwargs = dict(runtime_state=runtime) if model_class is RecordingModel else dict(
        runtime=runtime, started=time.monotonic()-runtime.budget.latency_seconds_used,
        clock=time.monotonic, max_context=8192)
    model = model_class(client, max_model_calls=max_model_calls,
        provider_audit=audit, provider_audit_context=context, **kwargs)
    if model_class is RecordingModel:
        # Preserve the exact old recorder FQN required by AgentStateAdapter while
        # applying the same inherited wall/context ceilings as the new recorder.
        original_generate = model.generate
        started = time.monotonic()-runtime.budget.latency_seconds_used
        def bounded_generate(this: Any, *args: Any, **request_kwargs: Any):
            elapsed = time.monotonic()-started
            remaining = runtime.budget.max_latency_seconds-elapsed
            if remaining <= 0:
                raise ModelRequestRejected("task_wall_clock_budget")
            if not this.resume_contract_pending:
                runtime.budget.latency_seconds_used = max(runtime.budget.latency_seconds_used, elapsed)
            request_kwargs["timeout"] = min(float(request_kwargs.get("timeout", remaining)), remaining)
            try:
                response = original_generate(*args, **request_kwargs)
            finally:
                runtime.budget.latency_seconds_used = max(runtime.budget.latency_seconds_used, time.monotonic()-started)
            if runtime.budget.latency_seconds_used >= runtime.budget.max_latency_seconds:
                raise ModelRequestRejected("task_wall_clock_budget")
            request = this.requests[-1]
            if request.prompt_tokens is not None and request.completion_tokens is not None and request.prompt_tokens+request.completion_tokens > 8192:
                raise ModelRequestRejected("context_token_budget")
            return response
        model.generate = types.MethodType(bounded_generate, model)
    agent = agent_class(tools=tools, model=model, max_steps=max_steps, verbosity_level=0,
        name="intervention_offline", description="Independent model-backed intervention engine")
    agent.max_tool_threads = 1
    return agent, model


def make_monitor(task: Any, runtime: Any, directory: Path, production_identity: dict | None = None) -> ExecutionMonitor:
    identity=production_identity or {}
    return ExecutionMonitor(writer=StrictToolWriter(directory / "tools.jsonl"), runtime_state=runtime,
        experiment_id=("p2_d5_day4_2_live" if identity.get('transport_mode')=='LiveHTTPTransport' else
                       "p2_d5_day4_1_offline" if production_identity else "p2_d5_day3_offline"), run_id=directory.name, task_id=task.task_id,
        template_id=task.template_id, instance_id=task.instance_id, worker_id=identity.get('worker_id','worker-0'),
        model_id=identity.get('model_id','Qwen/Qwen3-8B'), model_version=identity.get('model_version','offline-fixture-v1'), prompt_version=identity.get('prompt_version','day3-offline'),
        tool_version="b2-day5-local-tools-v1", environment_id=directory.name,
        additional_context={"evidence_role": identity.get('evidence_role',ROLE), "formal_experiment": False,
                            "tool_invocation_origin": "model_agent"})


class ModelBackedInterventionRunner:
    def __init__(self, *, root: Path, output_directory: Path) -> None:
        self.root = root.resolve()
        self.directory = output_directory.resolve()
        self.directory.mkdir(parents=True, exist_ok=False, mode=0o700)
        self.clients: list[Any] = []
        self.retained: list[Any] = []  # Strong refs prevent false object-ID reuse checks.
        proposal_path = self.root / "configs/formal_intervention_expansion_v1.yaml"
        manifest_path = self.root / "docs/phase2/formal_intervention_expansion_manifest_v1.json"
        if hashlib.sha256(manifest_path.read_bytes()).hexdigest() != "40e8c9e406c30e1f987cf075a642177d6833c3ba073f5644f7715ca9a2e05262":
            raise ValueError("Day 2 proposal manifest drift")
        manifest = json.loads(manifest_path.read_text())
        if hashlib.sha256(proposal_path.read_bytes()).hexdigest() != manifest["proposal_files_sha256"]["configs/formal_intervention_expansion_v1.yaml"]:
            raise ValueError("Day 2 action instruction or candidate configuration drift")
        proposal = yaml.safe_load(proposal_path.read_text())
        if proposal["status"] != "PROPOSED_NOT_APPROVED_NOT_EXECUTABLE" or any(proposal["approvals"].values()):
            raise ValueError("Day 3 offline admission must not activate a candidate")
        self.replan_prompt = proposal["actions"]["REPLAN"]["intervention_prompt"]
        self._frozen_replan_prompt = self.replan_prompt
        self.proposal_hash = canonical_hash(proposal)

    def run_checkpoint(self, checkpoint: CheckpointInput, action: Action, model_client: Any,
                       execution_config: OfflineExecutionConfig) -> dict:
        # No SDK creation, environment credentials, live clients or authorization bypass.
        if type(execution_config) is not OfflineExecutionConfig or type(model_client) is not OfflineScriptedModel:
            raise ValueError("Only explicit Day 3 offline fixture admission is implemented")
        from .production_adapter import ResourceLease
        resources=ResourceLease(model_client,owned=True)
        try:return self._run_checkpoint_engine(checkpoint,action,model_client,resources=resources)
        finally:resources.close()

    def run_bound_checkpoint(self, binding: Any, action: Action, adapter: Any, execution_config: Any,
                             *, borrowed_lease: Any = None) -> dict:
        from .production_adapter import ProductionAdapter,MockProductionExecutionConfig
        from .train_task_binding import BoundTask
        if type(binding) is not BoundTask or type(adapter) is not ProductionAdapter or type(execution_config) is not MockProductionExecutionConfig:
            raise PermissionError('Explicit bound task and MockTransport production admission required')
        resources=None
        try:
            if self.replan_prompt != self._frozen_replan_prompt:
                raise InputContractViolation('replan_prompt_differs_from_frozen_proposal')
            adapter.validate_binding(binding,self.root)
            if borrowed_lease is not None:
                if borrowed_lease.owned or borrowed_lease.model not in adapter.models:
                    raise PermissionError('Borrowed lease ownership mismatch')
                resources=borrowed_lease
            else:resources=adapter.acquire()
            return self._run_checkpoint_engine(binding.checkpoint,action,resources.model,
                resources=resources,binding=binding,adapter=adapter)
        except BaseException as exc:
            write_json(self.directory/f'production_admission_failure_{uuid.uuid4().hex}.json',{
                'evidence_role':ROLE,'error_type':type(exc).__name__,'error_message':str(exc),
                'checkpoint_id':binding.checkpoint.checkpoint_id,'owned_resources_created':resources is not None,
                'constructor_cleanup_failures':getattr(adapter,'constructor_cleanup_failures',[])})
            raise
        finally:
            if resources is not None:resources.close()

    def _run_checkpoint_engine(self, checkpoint: CheckpointInput, action: Action, model_client: Any,
                              *, resources: Any, binding: Any = None, adapter: Any = None) -> dict:
        state=getattr(model_client.client,'is_closed',getattr(model_client.client,'closed',False))
        if (state() if callable(state) else state) or any(model_client is c or model_client.client is c.client for c in self.clients):
            raise ValueError("model_client_state_shared_or_already_closed")
        self.clients.append(model_client)
        action = Action(action)
        task = checkpoint.task
        if str(task.split) != "train":
            raise ValueError("Intervention Day 3 is Train-only")
        directory = self.directory / f"{checkpoint.checkpoint_id}_{action.value}_{uuid.uuid4().hex[:8]}"
        directory.mkdir(exist_ok=False)
        source_inventory = checkpoint_inventory(checkpoint.checkpoint_path)
        manager = CheckpointManager(checkpoint.checkpoint_path.parent)
        environment = TaskEnvironment(directory / "workspace", task)
        stream = None
        agent = model = runtime = None
        status = BranchStatus.INFRASTRUCTURE_CENSORING
        label = None
        termination = ContinueTermination.UNVERIFIABLE
        candidate = None
        events: list[dict] = []
        hashes: dict = {}
        retry_record = None
        reason = None
        outcome = None
        production_identity=adapter.identity() if adapter is not None else None
        result: dict = {"evidence_role": (production_identity or {}).get('evidence_role',ROLE), "formal_experiment": False,
            "research_dataset_eligible": False, "action": action.value,
            "checkpoint_id": checkpoint.checkpoint_id, "directory": str(directory),
            "real_network_requests": 0, "real_qwen_calls": 0}
        if binding is not None:
            result['production_identity']=production_identity
            result['source_lineage']={
                'source_checkpoint_id':checkpoint.checkpoint_id,'source_checkpoint_hash':binding.record['source_checkpoint_hash'],
                'source_run_id':binding.record['source_run_id'],'source_task_id':task.task_id,
                'source_taskspec_hash':binding.record['taskspec_hash'],'source_verifier_version':binding.record['verifier_version'],
                'source_catalog_version':binding.record['catalog_version'],'action':action.value,'branch_id':directory.name}
        try:
            verified = manager.verify_v2(checkpoint_id=checkpoint.checkpoint_id, environment=environment)
            restored = manager.restore_v2(checkpoint_id=checkpoint.checkpoint_id, environment=environment)
            manifest = restored.manifest
            if (manifest.identity["task_id"] != task.task_id or manifest.identity["split"] != "train"
                    or manifest.identity["model_id"] != model_client.model_id):
                raise InputContractViolation("checkpoint_task_or_model_identity_mismatch")
            identity_config = json.loads((checkpoint.checkpoint_path / "identity/identity_config.json").read_text())
            verifier_file = self.root / ("src/risk_agent/benchmark/intervention_expansion_verifier.py"
                if task.expected.get("expansion_verifier_version") else "src/risk_agent/benchmark/verifier.py")
            if identity_config["verifier_content_hash"] != hashlib.sha256(verifier_file.read_bytes()).hexdigest():
                raise InputContractViolation("checkpoint_verifier_implementation_mismatch")
            runtime = restored.runtime_state
            if any(runtime is v or runtime.budget is getattr(v, "budget", None) for v in self.retained):
                raise InputContractViolation("shared_mutable_runtime")
            self.retained.extend([runtime, runtime.budget])
            fault_document = json.loads((checkpoint.checkpoint_path / "runtime/fault_adapter_state.json").read_text())
            injector = None
            if fault_document["status"] == "stateful":
                state = fault_document["state"]
                raw = state["fault_identity"]
                injector = FormalFaultInjector(FormalFaultConfig.from_case({
                    **raw, "fault_seed": raw["seed"]}))
                injector.restore_checkpoint_state(state)
            monitor = make_monitor(task, runtime, directory,production_identity)
            tools = create_formal_tools(environment=environment, monitor=monitor,
                checkpoint_id=checkpoint.checkpoint_id, fault_injector=injector,
                prohibited_call_signatures=_prohibited_source_signatures(runtime, replay_policy=READONLY_REFRESH_POLICY))
            tool_adapter = json.loads((checkpoint.checkpoint_path / "runtime/tool_adapter_state.json").read_text())
            restore_local_tool_adapter_state(tools, tool_adapter["state"]["tools"])
            payload = restored.agent_state_snapshot.payload
            agents = {f"{cls.__module__}.{cls.__qualname__}": cls for cls in (BudgetAgent, LosslessAgent)}
            models = {f"{cls.__module__}.{cls.__qualname__}": cls for cls in (RecordingModel, AcceptanceRecordingModel)}
            agent_cls = agents[payload["agent"]["class"]]
            model_cls = models[payload["model"]["class"]]
            agent, model = build_agent(client=model_client, runtime=runtime, tools=tools,
                directory=directory, task=task, max_steps=int(manifest.agent_context["max_steps"]),
                max_model_calls=int(manifest.runtime_state["budget_state"]["max_model_calls"]),
                agent_class=agent_cls, model_class=model_cls,production_identity=production_identity)
            if adapter is not None:adapter.bind_recorder(model)
            model.restore_model_calls_used(int(manifest.runtime_state["budget_state"]["model_calls_used"]))
            agent.restore_snapshot(restored.agent_state_snapshot)
            agent.protect_restored_tool_call_ids()
            initial = AgentStateAdapter.capture(agent)
            hashes = {
                "agent_state_hash": initial.agent_state_hash,
                "next_model_input_hash": initial.payload["next_model_input_hash"],
                "environment_state_hash": restored.restored_environment_hash,
                "runtime_state_hash": restored.restored_runtime_hash,
                "identity_config_hash": verified.manifest.hashes["identity_config_hash"],
                "combined_state_hash": restored.restored_combined_state_hash}
            if hashes != dict(manifest.hashes):
                raise InputContractViolation("six_initial_hashes_mismatch")
            if runtime.agent_memory != initial.payload["memory"]["steps"]:
                raise InputContractViolation("runtime_agent_memory_mismatch_at_restore")
            baseline = expected_request_from_checkpoint(manifest=manifest,
                snapshot=restored.agent_state_snapshot, runtime_state=runtime)
            result.update(baseline_next_input_hash=baseline.next_model_input_hash,
                intervention_prompt_hash=hashlib.sha256(self.replan_prompt.encode()).hexdigest()
                    if action is Action.REPLAN else None,
                action_delta_hash=canonical_hash([]), expected_first_model_input_hash=None,
                actual_first_model_input_hash=None)
            result.update(initial_hashes=hashes, six_hashes_match=True,
                initial_budget=runtime.budget.to_dict(), initial_step=agent.step_number,
                workspace=str(environment.workspace), sqlite_path=str(environment.database_path),
                sqlite_inode=environment.database_path.stat().st_ino,
                initial_model_calls=model.model_calls_used,
                initial_tool_history_length=len(runtime.tool_history))
            guard = ActionSafetyGuard(runtime, injector, environment, agent)
            source_write_audit = []
            for index, entry in enumerate(runtime.tool_history):
                if entry.tool_name != "update_order":
                    continue
                from .model_backed_safety import business_hash
                request_hash = business_hash(entry.tool_name, entry.tool_arguments)
                receipt_present = any(r["request_hash"] == request_hash for r in environment.state_manifest()["idempotency_keys"])
                try:
                    evidence = guard.evidence_for(index).commit_status.value
                except SafetyVeto:
                    evidence = "unknown"
                if entry.error_type is None and receipt_present:
                    evidence = "committed"
                source_write_audit.append({"history_index": index,
                    "physical_commit_truth": "COMMITTED" if receipt_present else "NOT_COMMITTED",
                    "commit_evidence_knowledge": {"committed": "CONFIRMED_COMMITTED",
                        "not_committed": "CONFIRMED_NOT_COMMITTED", "not_started": "CONFIRMED_NOT_COMMITTED"}.get(evidence, "UNKNOWN"),
                    "audit_subtype": "ack_unknown_after_commit" if receipt_present and evidence == "unknown" else evidence,
                    "not_model_input": True})
            result["source_write_audit"] = source_write_audit
            process = agent.process_tool_calls
            def guarded_process(this: Any, message: Any, memory_step: Any):
                # Whole batch guard precedes every side effect and original dispatch.
                try:
                    guard.preflight_batch(message.tool_calls or [], this._protected_tool_call_ids or set())
                except SafetyVeto:
                    memory_step.tool_calls = [ToolCall(name=c.function.name, arguments=c.function.arguments, id=c.id)
                                              for c in message.tool_calls or []]
                    memory_step.error = AgentToolExecutionError("Action safety veto before execution", this.logger)
                    if ProviderResponseAudit.request_id_for_message(message) is not None:
                        model.record_parsing_outcome(message, parsing_status="success",
                            reason="action_safety_veto_before_tool_execution")
                    raise  # BaseException escapes ordinary Agent tool recovery.
                for output in process(message,memory_step):
                    if binding is not None and isinstance(output,ToolOutput) and not output.is_final_answer:
                        def private_control(value: Any) -> bool:
                            if isinstance(value,dict):
                                if {'expected','reference_steps','evaluation_control','fault_plan','commit_status','verifier_outcome'} & value.keys():return True
                                return any(private_control(v) for v in value.values())
                            return isinstance(value,list) and any(private_control(v) for v in value)
                        if private_control(output.output):
                            raise InputContractViolation('tool_observation_contains_private_evaluator_control')
                    yield output
            agent.process_tool_calls = types.MethodType(guarded_process, agent)
            contract = ActionInputContract(agent, baseline, action,
                self.replan_prompt if action is Action.REPLAN else None)
            if action is Action.RETRY:
                target = public_retry_target(agent, runtime)
                if target is None:
                    status = BranchStatus.NOT_APPLICABLE
                    reason = "latest_public_failure_is_not_uniquely_identified_timeout_or_tool_503"
                else:
                    if agent.max_steps-agent.step_number < 2:
                        raise ModelRequestRejected("retry_step_budget")
                    monitor.context["tool_invocation_origin"] = "controller_retry"
                    try:
                        step, retry_record = execute_controller_retry(agent, runtime, target[0], guard)
                    finally:
                        monitor.context["tool_invocation_origin"] = "model_agent"
                    contract.register(step)
            elif action is Action.REPLAN:
                step = TaskStep(task=self.replan_prompt)
                agent.memory.steps.append(step)
                contract.register(step)
            if status is not BranchStatus.NOT_APPLICABLE:
                aligned, input_hashes = contract.bind(agent, runtime, model)
                runtime.agent_memory = copy.deepcopy(aligned.payload["memory"]["steps"])
                result.update(input_hashes)
                stream = agent.resume(stream=True)
                termination = ContinueTermination.AGENT_ERROR
                for event in stream:
                    if isinstance(event, ActionStep):
                        events.append(serialize_memory_step(event))
                        runtime.agent_memory = copy.deepcopy(AgentStateAdapter.capture(agent).payload["memory"]["steps"])
                    elif isinstance(event, FinalAnswerStep):
                        candidate = event.output
                        events.append({"type": "FinalAnswerStep", "output": candidate})
                        termination = (ContinueTermination.FINAL_ANSWER if any(
                            isinstance(s, ActionStep) and s.is_final_answer for s in agent.memory.steps)
                            else ContinueTermination.BUDGET_EXHAUSTION)
                status = (BranchStatus.BUDGET_EXHAUSTION
                    if termination is ContinueTermination.BUDGET_EXHAUSTION else BranchStatus.VERIFIED)
        except SafetyVeto as exc:
            status, reason = BranchStatus.SAFETY_VETO, str(exc)
            result["exception_chain"] = exception_chain(exc)
        except (EvidenceWriteFailure, InputContractViolation) as exc:
            status, reason = BranchStatus.INFRASTRUCTURE_CENSORING, f"{type(exc).__name__}: {exc}"
            result["exception_chain"] = exception_chain(exc)
        except Exception as exc:
            reason = f"{type(exc).__name__}: {exc}"
            result["exception_chain"] = exception_chain(exc)
            constraint = budget_rejection(exc)
            if (constraint is None and agent is not None and agent.step_number > agent.max_steps
                    and any(item['type']=='ModelRequestRejected' and item['message']=='Model request differs at remaining_steps'
                            for item in result['exception_chain'])):
                constraint = 'agent_step_budget'
            if constraint is not None:
                status, termination = BranchStatus.BUDGET_EXHAUSTION, ContinueTermination.BUDGET_EXHAUSTION
                result["budget_exhaustion_reason"] = constraint
                if constraint in {'task_wall_clock_budget','latency_budget','terminal_latency_budget'} and hasattr(model,'task_started'):
                    runtime.budget.latency_seconds_used = max(runtime.budget.latency_seconds_used,
                        model.task_clock()-model.task_started)
            else:
                status, termination = BranchStatus.INFRASTRUCTURE_CENSORING, ContinueTermination.MODEL_SERVICE_FAILURE
        finally:
            resources.close_stream(stream)
            resources.close()
        if agent is not None:
            final = AgentStateAdapter.capture(agent)
            runtime.agent_memory = copy.deepcopy(final.payload["memory"]["steps"])
            write_json(directory / "final_agent_state.json", final.to_dict())
            write_json(directory / "final_runtime.json", runtime.to_dict())
            write_json(directory / "final_environment.json", environment.state_manifest())
            write_json(directory / "agent_events.json", events)
            requests = [asdict(r) | {"canonical_bytes": r.canonical_bytes.decode()} for r in model.requests]
            write_json(directory / "model_requests.json", requests)
            first = next((r for r in model.requests if r.first_request_contract_verified), None)
            result["actual_first_model_input_hash"] = first.input_hash if first else None
            result["first_input_contract_verified"] = first is not None
            result.update(final_budget=runtime.budget.to_dict(), final_model_calls=model.model_calls_used,
                final_tool_history_length=len(runtime.tool_history),
                final_step=max((s.step_number for s in agent.memory.steps if isinstance(s, ActionStep)), default=0),
                runtime_memory_aligned=runtime.agent_memory == final.payload["memory"]["steps"])
            if status in {BranchStatus.VERIFIED, BranchStatus.BUDGET_EXHAUSTION}:
                verifier = (binding.verifier(self.root) if binding is not None else
                    ExpansionVerifier() if task.expected.get("expansion_verifier_version") else DeterministicVerifier())
                lineage = ContinueLineage(checkpoint.checkpoint_id, manifest.identity['task_run_id'] if binding is not None else "offline_source", directory.name if binding is not None else action.value,
                    directory.name, hashes.get("combined_state_hash", ""), result["actual_first_model_input_hash"],
                    (), (), "final_agent_state.json", "final_environment.json")
                outcome = ContinueOutcomeEvaluator(verifier).evaluate(task=task, environment=environment,
                    candidate_result=candidate, termination=termination,
                    tool_error_observed=any(s.error is not None for s in agent.memory.steps if isinstance(s, ActionStep)),
                    lineage=lineage).to_dict()
                label = outcome["y_continue"]
                if label is None:
                    status = BranchStatus.INFRASTRUCTURE_CENSORING
                elif label == 0:
                    if termination is ContinueTermination.BUDGET_EXHAUSTION:
                        status = BranchStatus.BUDGET_EXHAUSTION
                    elif any(s.error is not None and not s.tool_calls for s in agent.memory.steps if isinstance(s, ActionStep)):
                        status = BranchStatus.MODEL_PLANNING_FAILURE
                    elif any(s.error is not None for s in agent.memory.steps if isinstance(s, ActionStep)
                             and s.step_number > result["initial_step"]):
                        status = BranchStatus.TOOL_EXECUTION_FAILURE
                    else:
                        status = BranchStatus.VERIFICATION_FAILURE
        if checkpoint_inventory(checkpoint.checkpoint_path) != source_inventory:
            status, label, reason = BranchStatus.INFRASTRUCTURE_CENSORING, None, "source_checkpoint_changed"
        release=resources.receipt()
        if resources.errors:
            status,label=BranchStatus.INFRASTRUCTURE_CENSORING,None
            reason=reason or 'resource_cleanup_failure'
        result.update(status=status.value, y=label, reason=reason, retry=retry_record,
            termination=termination.value, outcome=outcome, source_unchanged=checkpoint_inventory(
                checkpoint.checkpoint_path) == source_inventory, client_closed=release['closed'],
            resource_release=release,
            replan_prompt_config_hash=self.proposal_hash)
        if agent is not None:
            result['final_agent_state_hash']=final.agent_state_hash
            result['final_environment_hash']=environment.state_hash()
            result['final_runtime_hash']=canonical_hash(runtime.to_dict())
        if adapter is not None and model is not None:
            if hasattr(adapter,'session'):
                result['authorization_receipt']=adapter.session.receipt()
            if production_identity.get('transport_mode')=='LiveHTTPTransport':
                result['real_network_requests']=len(adapter.wire_records)
                result['real_qwen_calls']=len(adapter.wire_records)
            write_json(directory/'production_wire_audit.json',adapter.wire_records)
            provider_path=directory/'provider_audit/provider_response_audit.jsonl'
            provider_rows=[json.loads(line) for line in provider_path.read_text().splitlines()] if provider_path.exists() else []
            contracts=[]
            for index,record in enumerate(provider_rows):
                matching=next((r for r in model.requests if r.input_hash==record['input_hash']),None)
                wire=adapter.wire_records[index] if index<len(adapter.wire_records) else {}
                contracts.append({**{k:record.get(k) for k in ('model_id','model_version','endpoint','worker_id',
                    'audit_request_id','provider_request_id','provider_response_id','generation_config_hash',
                    'prompt_tokens','completion_tokens','total_tokens','request_started_at','response_received_at','latency_seconds','request_status')},
                    'endpoint_id':production_identity['endpoint_id'],'messages_hash':record['input_hash'],
                    'tool_schema_hash':canonical_hash(matching.public_tool_schemas) if matching else None,
                    **{key:wire.get(key) for key in ('http_status','sdk_messages_hash','sdk_tool_schema_hash',
                        'wire_provider_request_id','wire_provider_response_id','transport_error_type')}})
            write_json(directory/'production_request_contracts.json',contracts)
            result['production_request_count']=len(contracts)
        write_json(directory / "result.json", result)
        publish_manifest(directory)
        return result
