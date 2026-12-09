"""Version-pinned Harness reuse; this module never constructs a live client.

The offline public controller accepts exact OfflineScriptedModel instances only.
The model-facing planner/executor can also be supplied by an independently
authorized production parent after the prospective approval and identity checks.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import types
import uuid

from smolagents.memory import ActionStep
from smolagents.agents import ToolOutput
from smolagents.monitoring import Timing
from risk_agent.agent import AgentStateAdapter, ModelRequestRejected
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark import TaskEnvironment
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.checkpoint import CheckpointIdentityV2, CheckpointManager
from risk_agent.collection.continue_gate import READONLY_REFRESH_POLICY, _prohibited_source_signatures
from risk_agent.collection.day5_gate import Day5GateRunner, checkpoint_inventory, expected_request_from_checkpoint
from risk_agent.collection.decision_checkpoint import DecisionCheckpointCapture
from risk_agent.collection.final_answer_contract import ContractFinalAnswerTool, AnswerStop, bind_answer_guard, prompt_templates
from risk_agent.collection.formal_faults import create_formal_tools, FormalFaultInjector, FormalFaultConfig
from risk_agent.collection.benchmark_tools import restore_local_tool_adapter_state
from risk_agent.intervention import model_backed_runner as engine
from risk_agent.intervention.model_backed_schema import CheckpointInput, Action, OfflineExecutionConfig, SafetyVeto
from risk_agent.intervention.offline_provider import OfflineScriptedModel
from risk_agent.intervention.production_adapter import ResourceLease
from risk_agent.monitoring import BudgetState, RuntimeState
from risk_agent_epr.models import canonical, digest
from risk_agent_epr.validator import validate
from risk_agent_epr.updater import RollingEvidenceUpdater

from .budget import LIMITS, PROTOCOL_LIMITS, SOURCE_LIMITS, REQUEST_JOINT_CAP, BranchBudget
from .context import build_context, prefix_ledger, public_view
from .path_evidence import PathEvidenceLedger
from .planner import PlanGenerator
from .executor import ControlledExecutor, validate_binding
from .recorder import ResultRecorder


def scoped(function, **changes):
    result = types.FunctionType(function.__code__, {**function.__globals__, **changes}, function.__name__, function.__defaults__, function.__closure__)
    result.__kwdefaults__ = function.__kwdefaults__
    return result


def typed_builder(contract, branch_started=None, retained=None, source=False):
    def build(**kwargs):
        original_class = kwargs.get("agent_class", engine.BudgetAgent)
        def constructor(**options):
            options["tools"] = [*options["tools"], ContractFinalAnswerTool(contract)]
            options["prompt_templates"] = prompt_templates(contract)
            return original_class(**options)
        kwargs["agent_class"] = constructor
        agent, model = engine.build_agent(**kwargs)
        if branch_started is not None:
            model.task_started = branch_started-kwargs["runtime"].budget.latency_seconds_used
        generate = model.generate
        def bounded(*args, **options):
            b = kwargs["runtime"].budget
            elapsed = model.task_clock()-model.task_started
            policy = SOURCE_LIMITS if source else LIMITS
            if model.model_calls_used >= policy["model_requests"]:
                raise ModelRequestRejected("model_call_budget:d10c_outer_policy")
            if b.tokens_used+REQUEST_JOINT_CAP > policy["joint_tokens"]:
                raise ModelRequestRejected("token_budget:d10c_request_reserve")
            if elapsed >= policy["wall_seconds"]:
                raise ModelRequestRejected("task_wall_clock_budget:d10c_outer_policy")
            options["timeout"] = min(float(options.get("timeout", 30)), 30, policy["wall_seconds"]-elapsed)
            return generate(*args, **options)
        model.generate = bounded
        dispatch = agent.process_tool_calls
        def bounded_dispatch(this, message, memory):
            count = sum(c.function.name != "final_answer" for c in message.tool_calls or [])
            policy = SOURCE_LIMITS if source else LIMITS
            if kwargs["runtime"].budget.tool_calls_used+count > policy["tool_attempts"]:
                raise ModelRequestRejected("tool_call_budget:d10c_outer_policy")
            if model.task_clock()-model.task_started >= policy["wall_seconds"]:
                raise ModelRequestRejected("task_wall_clock_budget:d10c_outer_policy")
            yield from dispatch(message, memory)
        agent.process_tool_calls = types.MethodType(bounded_dispatch, agent)
        stop = AnswerStop()
        bind_answer_guard(agent, model, contract, stop)
        agent._d10c_answer_stop = stop
        if retained is not None:
            retained.append((agent, model, kwargs["runtime"]))
        return agent, model
    return build


def admit_offline(client, task):
    if type(client) is not OfflineScriptedModel:
        raise PermissionError("D10C_offline_controller_rejects_live_or_arbitrary_client")
    if str(task.domain) not in ("data_analysis", "file_retrieval") or str(task.split) != "train":
        raise PermissionError("D10C_readonly_supported_Train_tasks_required")


def capture_fake_source(*, root, directory, task, contract, client, fault_case=None,
                        fixture_target_step=1, fixture_runtime_hook=None):
    """A synthetic Agent/capture E2E, never an historical or real-model Source."""
    admit_offline(client, task)
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    environment = TaskEnvironment(directory/"workspace", task)
    environment.reset()
    runtime = RuntimeState(seed=task.seed, budget=BudgetState(PROTOCOL_LIMITS["joint_tokens"], PROTOCOL_LIMITS["tool_attempts"], PROTOCOL_LIMITS["wall_seconds"]))
    injector = FormalFaultInjector(FormalFaultConfig.from_case(fault_case)) if fault_case else None
    tools = create_formal_tools(environment=environment, monitor=engine.make_monitor(task, runtime, directory), fault_injector=injector)
    agent, model = typed_builder(contract, source=True)(client=client, runtime=runtime, tools=tools, directory=directory,
        task=task, max_steps=PROTOCOL_LIMITS["agent_steps"], max_model_calls=PROTOCOL_LIMITS["model_requests"])
    if fixture_runtime_hook is not None:
        fixture_runtime_hook(agent, runtime)
    manager = CheckpointManager(directory/"checkpoints")
    cp_id = "d10c_fake_cp_"+uuid.uuid4().hex[:16]
    stream = agent.run(task.prompt, stream=True)
    captured = None
    verifier_path = root/"src/risk_agent/benchmark/intervention_expansion_verifier.py"
    try:
        for event in stream:
            if not isinstance(event, ActionStep):
                continue
            if event.is_final_answer or agent._d10c_answer_stop.final_seen:
                break
            if runtime.tool_history:
                view = public_view(contract.public_task, list(agent.tools.values()), cp_id)
                ledger = prefix_ledger(view, cp_id, agent, runtime)
                from risk_agent_epr.ledger import ObligationLedger
                obligations = ObligationLedger(view).snapshot(ledger)
                qualified = (view.extraction_status == "SUPPORTED_PUBLIC_FORM" and
                    any(o["status"] in ("UNRESOLVED", "PARTIALLY_SUPPORTED", "UNKNOWN") for o in obligations))
                if qualified and event.step_number >= fixture_target_step:
                    model.sync_wall()
                    identity = CheckpointIdentityV2(experiment_id="p2_d10c_offline_fixture", run_id=directory.name,
                        task_run_id=directory.name, model_version="offline-fixture-v1", worker_id="worker-0",
                        prompt_version="d10c-fake-source-v1", tool_version="b2-day5-local-tools-v1",
                        verifier_version=ExpansionVerifier.version, verifier_content_hash=hashlib.sha256(verifier_path.read_bytes()).hexdigest(),
                        catalog_hash=canonical_hash([task.task_id]), split_manifest_hash=canonical_hash({"split": "train", "task": task.task_id}),
                        controller_type="qwen3_model", execution_mode="model_backed_smoke", created_at=datetime.now(timezone.utc).isoformat())
                    captured = DecisionCheckpointCapture().capture(event=event, agent=agent, manager=manager, checkpoint_id=cp_id,
                        environment=environment, runtime_state=runtime, identity=identity,
                        runtime_metadata=Day5GateRunner._runtime_metadata(runtime=runtime, model=model, tools=tools, fault_injector=injector),
                        environment_metadata=Day5GateRunner._environment_metadata(runtime=runtime, event=event))
                    break
            if model.model_calls_used >= SOURCE_LIMITS["model_requests"] or runtime.budget.tool_calls_used >= SOURCE_LIMITS["tool_attempts"]:
                break
    finally:
        stream.close()
        client.client.close()
    engine.write_json(directory/"fixture_provenance.json", dict(evidence_role="offline_fixture_not_formal",
        synthetic_source=True, real_model_calls=0, first_public_unfinished_boundary=fixture_target_step == 1,
        targeted_fixture_step=fixture_target_step if fixture_target_step != 1 else None,
        checkpoint_id=cp_id if captured else None, task_spec_hash=canonical_hash(task_to_dict(task)), answer_contract_hash=contract.digest))
    if not captured:
        return None
    return CheckpointInput(cp_id, captured.snapshot.checkpoint_path, task)


@dataclass
class RestoredBranch:
    agent: object
    model: object
    runtime: object
    environment: object
    injector: object
    lease: object
    baseline: object
    hashes: dict
    budget: BranchBudget
    initial_budget: dict


def restore_branch(checkpoint, contract, client, directory, root):
    admit_offline(client, checkpoint.task)
    started = time.monotonic()
    manager = CheckpointManager(checkpoint.checkpoint_path.parent)
    environment = TaskEnvironment(directory/"workspace", checkpoint.task)
    verified = manager.verify_v2(checkpoint_id=checkpoint.checkpoint_id, environment=environment)
    restored = manager.restore_v2(checkpoint_id=checkpoint.checkpoint_id, environment=environment)
    document = json.loads((checkpoint.checkpoint_path/"runtime/fault_adapter_state.json").read_text())
    injector = None
    if document["status"] == "stateful":
        state = document["state"]
        raw = state["fault_identity"]
        injector = FormalFaultInjector(FormalFaultConfig.from_case({**raw, "fault_seed": raw["seed"]}))
        injector.restore_checkpoint_state(state)
    runtime = restored.runtime_state
    tools = create_formal_tools(environment=environment, monitor=engine.make_monitor(checkpoint.task, runtime, directory),
        checkpoint_id=checkpoint.checkpoint_id, fault_injector=injector,
        prohibited_call_signatures=_prohibited_source_signatures(runtime, replay_policy=READONLY_REFRESH_POLICY))
    adapter_state = json.loads((checkpoint.checkpoint_path/"runtime/tool_adapter_state.json").read_text())
    restore_local_tool_adapter_state(tools, adapter_state["state"]["tools"])
    manifest = restored.manifest
    agent, model = typed_builder(contract, started)(client=client, runtime=runtime, tools=tools, directory=directory,
        task=checkpoint.task, max_steps=int(manifest.agent_context["max_steps"]),
        max_model_calls=int(manifest.runtime_state["budget_state"]["max_model_calls"]))
    model.restore_model_calls_used(int(manifest.runtime_state["budget_state"]["model_calls_used"]))
    agent.restore_snapshot(restored.agent_state_snapshot)
    agent.protect_restored_tool_call_ids()
    initial = AgentStateAdapter.capture(agent)
    hashes = dict(agent_state_hash=initial.agent_state_hash, next_model_input_hash=initial.payload["next_model_input_hash"],
        environment_state_hash=restored.restored_environment_hash, runtime_state_hash=restored.restored_runtime_hash,
        identity_config_hash=verified.manifest.hashes["identity_config_hash"], combined_state_hash=restored.restored_combined_state_hash)
    if hashes != dict(manifest.hashes):
        raise ValueError("d10c_six_restore_hashes_mismatch")
    source = dict(model_requests=model.model_calls_used, joint_tokens=runtime.budget.tokens_used,
        tool_attempts=runtime.budget.tool_calls_used, agent_steps=agent.step_number, wall_seconds=runtime.budget.latency_seconds_used)
    if (runtime.budget.max_tokens, runtime.budget.max_tool_calls, runtime.budget.max_latency_seconds, agent.max_steps) != (
        PROTOCOL_LIMITS["joint_tokens"], PROTOCOL_LIMITS["tool_attempts"], PROTOCOL_LIMITS["wall_seconds"], PROTOCOL_LIMITS["agent_steps"]):
        raise ValueError("d10c_frozen_budget_mismatch")
    baseline = expected_request_from_checkpoint(manifest=manifest, snapshot=restored.agent_state_snapshot, runtime_state=runtime)
    lease = ResourceLease(client, owned=True)
    budget = BranchBudget(agent, model, runtime, checkpoint.checkpoint_id, source, started)
    return RestoredBranch(agent, model, runtime, environment, injector, lease, baseline, hashes, budget, runtime.budget.to_dict())


def run_original(*, checkpoint, contract, client, directory, root, action):
    admit_offline(client, checkpoint.task)
    if action not in ("CONTINUE", "REPLAN"):
        raise PermissionError("original_actions_only")
    runner = engine.ModelBackedInterventionRunner(root=root, output_directory=directory)
    retained = []
    method = scoped(runner._run_checkpoint_engine.__func__, build_agent=typed_builder(contract, time.monotonic(), retained))
    runner._run_checkpoint_engine = types.MethodType(method, runner)
    # Keep the public original offline admission, action contract, resume stream,
    # SafetyGuard, ReplayGuard and native evaluator; no prompt/strategy changes.
    result = runner.run_checkpoint(checkpoint, Action(action), client, OfflineExecutionConfig())
    if retained:
        agent, model, runtime = retained[0]
        initial = result["initial_budget"]
        unknown = sum(r.model_calls_used_after > r.model_calls_used_before and
            (r.prompt_tokens is None or r.completion_tokens is None) for r in model.requests)
        result.update(model_requests=model.model_calls_used-result["initial_model_calls"],
            tool_attempts=runtime.budget.tool_calls_used-initial["tool_calls_used"],
            actual_usage_complete=not unknown, reserved_unknown_joint_tokens=unknown*REQUEST_JOINT_CAP,
            branch_cost=dict(model_requests=model.model_calls_used-result["initial_model_calls"],
                joint_tokens=None if unknown else runtime.budget.tokens_used-initial["tokens_used"],
                tool_attempts=runtime.budget.tool_calls_used-initial["tool_calls_used"],
                agent_steps=agent.step_number-result["initial_step"],
                wall_seconds=runtime.budget.latency_seconds_used-initial["latency_seconds_used"]))
        result.update(agent_id=id(agent), runtime_id=id(runtime), budget_id=id(runtime.budget),
                      model_object_id=id(model), client_id=id(client), initial_generation=dict(model.kwargs))
        result["_retained"] = retained
    return result
