"""Synthetic Source fixture creation through the real streamed Agent/capture.

Not a collector. Scripts are explicit test inputs. A later capture_after boundary
is permitted solely for targeted safety tests; it never changes formal sampling.
The unmodified v2 identity uses its smoke compatibility mode. The surrounding
provenance and every outcome explicitly declare offline_fixture_not_formal.
"""
from __future__ import annotations

import uuid
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from smolagents.memory import ActionStep
from risk_agent.benchmark import TaskEnvironment
from risk_agent.checkpoint import CheckpointIdentityV2, CheckpointManager
from risk_agent.collection.day5_gate import Day5GateRunner
from risk_agent.collection.decision_checkpoint import DecisionCheckpointCapture
from risk_agent.collection.formal_faults import FormalFaultConfig, FormalFaultInjector, create_formal_tools
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.monitoring import BudgetState, RuntimeState
from .model_backed_runner import build_agent, make_monitor, publish_manifest, write_json
from risk_agent.agent import RecordingModel
from risk_agent.collection.continue_acceptance import AcceptanceRecordingModel
from risk_agent.collection.budget_boundary_audit import CheckpointableToolCallingAgent as BudgetAgent
from risk_agent.collection.output_contract import CheckpointableToolCallingAgent as LosslessAgent
from .model_backed_schema import CheckpointInput, ROLE
from .offline_provider import OfflineScriptedModel


def capture_offline_fixture(*, directory: Path, task: Any, client: OfflineScriptedModel,
                            fault_case: dict | None = None, capture_after: int = 1,
                            max_steps: int = 10, max_tokens: int = 50000,
                            max_tool_calls: int = 12, agent_class: Any = BudgetAgent,
                            model_class: Any = AcceptanceRecordingModel) -> CheckpointInput:
    if type(client) is not OfflineScriptedModel or str(task.split) != "train":
        raise ValueError("Only synthetic Train fixture Source is admitted")
    if agent_class not in (BudgetAgent, LosslessAgent) or model_class not in (RecordingModel, AcceptanceRecordingModel):
        raise ValueError("Only version-pinned Agent/recorder compatibility fixtures")
    directory.mkdir(parents=True, exist_ok=False)
    environment = TaskEnvironment(directory / "source_workspace", task)
    environment.reset()
    runtime = RuntimeState(seed=task.seed, budget=BudgetState(max_tokens, max_tool_calls, 900.0))
    injector = FormalFaultInjector(FormalFaultConfig.from_case(fault_case)) if fault_case else None
    tools = create_formal_tools(environment=environment, monitor=make_monitor(task, runtime, directory),
                                fault_injector=injector)
    agent, model = build_agent(client=client, runtime=runtime, tools=tools, directory=directory,
                               task=task, max_steps=max_steps, max_model_calls=10,
                               agent_class=agent_class, model_class=model_class)
    manager = CheckpointManager(directory / "checkpoints")
    checkpoint_id = f"offline_cp_{uuid.uuid4().hex[:12]}"
    digest = canonical_hash({"offline_fixture": True, "task": task.task_id})
    verifier_path = Path(__file__).parents[1] / "benchmark/intervention_expansion_verifier.py"
    identity = CheckpointIdentityV2(experiment_id="p2_d5_day3_offline", run_id=directory.name,
        task_run_id=directory.name, model_version="offline-fixture-v1", worker_id="worker-0",
        prompt_version="day3-offline", tool_version="b2-day5-local-tools-v1",
        verifier_version="intervention-expansion-verifier-v1", verifier_content_hash=hashlib.sha256(verifier_path.read_bytes()).hexdigest(),
        catalog_hash=digest, split_manifest_hash=digest, controller_type="qwen3_model",
        execution_mode="model_backed_smoke", created_at=datetime.now(timezone.utc).isoformat())
    stream = agent.run(task.prompt, stream=True)
    snapshot = None
    try:
        for event in stream:
            if not isinstance(event, ActionStep) or event.step_number < capture_after:
                continue
            metadata = Day5GateRunner._runtime_metadata(runtime=runtime, model=model, tools=tools,
                                                       fault_injector=injector)
            snapshot = DecisionCheckpointCapture().capture(event=event, agent=agent, manager=manager,
                checkpoint_id=checkpoint_id, environment=environment, runtime_state=runtime,
                identity=identity, runtime_metadata=metadata,
                environment_metadata=Day5GateRunner._environment_metadata(runtime=runtime, event=event)).snapshot
            break
    finally:
        stream.close()
        client.client.close()
    if snapshot is None:
        raise RuntimeError("Synthetic Source produced no eligible checkpoint; not retried")
    write_json(directory / "fixture_provenance.json", {"evidence_role": ROLE,
        "formal_experiment": False, "research_dataset_eligible": False,
        "synthetic_source": True, "capture_after_for_targeted_test_only": capture_after,
        "checkpoint_id": checkpoint_id, "model_backend": "OfflineScriptedModel"})
    publish_manifest(directory)
    return CheckpointInput(checkpoint_id, snapshot.checkpoint_path, task)
