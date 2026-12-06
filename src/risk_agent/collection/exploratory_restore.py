"""Local zero-send restore probes and a scoped adaptation of Formal CONTINUE."""
from __future__ import annotations

import json
import types
from dataclasses import asdict
from pathlib import Path

import httpx2
from risk_agent.agent import AgentStateAdapter, ModelRequestIntercepted, agent_factory
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark import TaskEnvironment
from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
from risk_agent.collection.benchmark_tools import restore_local_tool_adapter_state, capture_local_tool_adapter_state
from risk_agent.collection.continue_acceptance import AcceptanceRecordingModel
from risk_agent.collection.continue_gate import (READONLY_REFRESH_POLICY, _prohibited_source_signatures,
                                               expected_request_from_checkpoint, TOOL_VERSION)
from risk_agent.collection.formal_continue import FormalContinueRunner
from risk_agent.collection.formal_faults import create_formal_tools
from risk_agent.collection.budget_boundary_audit import CheckpointableToolCallingAgent
from risk_agent.monitoring import ExecutionMonitor, JsonlTraceWriter
from risk_agent.intervention.model_backed_actions import public_retry_target
from risk_agent.intervention.model_backed_safety import ActionSafetyGuard
from risk_agent.intervention.model_backed_schema import SafetyVeto
from .exploratory_contract import catalog_identity, sha
from .exploratory_wire import install_json_answer_schema


VERIFIER_PATH = 'src/risk_agent/benchmark/intervention_expansion_verifier.py'


class ExpansionContinueRunner(FormalContinueRunner):
    def _validate_identity(self, verified, worker):
        identity = verified.manifest.identity
        expected = dict(worker_id=worker.worker_id, model_id=self.settings.model_id,
            model_version=self.settings.model_version,prompt_version=self.settings.prompt_version,
            tool_version=TOOL_VERSION,experiment_id=self.experiment_id,split='train',
            execution_mode='model_backed_smoke',verifier_version=ExpansionVerifier.version,
            **self.cohort_identity)
        if any(identity.get(k) != v for k,v in expected.items()):
            raise ValueError('exploratory_checkpoint_identity_changed')
        config = json.loads((verified.checkpoint_path/'identity/identity_config.json').read_text())
        if config['verifier_content_hash'] != sha(self.root/VERIFIER_PATH):
            raise ValueError('exploratory_verifier_changed')


def bind_continue_context(runner: ExpansionContinueRunner, root: Path, cases: list, on_tools) -> None:
    """No loop copy or global patch: substitute the existing factory per instance.

    The reused method's verifier-code metadata names its actual configured
    ExpansionVerifier, rather than the legacy verifier hard-coded in that method.
    Restore, stream consumption, ReplayGuard and outcome logic stay authoritative.
    """
    runner.root, runner.cohort_identity = root, catalog_identity(cases)
    runner.outcome_evaluator.verifier = ExpansionVerifier()
    method = FormalContinueRunner.run_checkpoint
    def tools(**kwargs):
        value = create_formal_tools(**kwargs)
        on_tools(kwargs,value)
        return value
    original_sha = method.__globals__['sha256_file']
    def actual_sha(path):
        return sha(root/VERIFIER_PATH) if str(path) == 'src/risk_agent/benchmark/verifier.py' else original_sha(path)
    scoped = types.FunctionType(method.__code__,{**method.__globals__,
        'create_formal_tools':tools,'sha256_file':actual_sha},method.__name__,method.__defaults__,method.__closure__)
    runner.run_checkpoint = types.MethodType(scoped,runner)


def zero_send_model(settings, worker):
    """Same SDK identity/configuration, owned local pool with a forbidden sender."""
    def forbidden(request):
        raise AssertionError('local_restore_probe_must_not_send')
    def client(settings, ca):
        return httpx2.Client(transport=httpx2.MockTransport(forbidden),trust_env=False,follow_redirects=False,
            timeout=httpx2.Timeout(settings.request_timeout_seconds,connect=settings.connect_timeout_seconds))
    original = agent_factory._create_openai_server_model
    create = types.FunctionType(original.__code__,{**original.__globals__,'_http_client':client},
                                original.__name__,original.__defaults__,original.__closure__)
    return install_json_answer_schema(create(settings,worker))


def probe_checkpoint(*, manager, checkpoint_id: str, task, worker, settings,
                     directory: Path, fault_factory) -> dict:
    environment = TaskEnvironment(directory/'workspace',task)
    restored = manager.restore_v2(checkpoint_id=checkpoint_id,environment=environment)
    runtime, manifest = restored.runtime_state, restored.manifest
    injector = fault_factory()
    checkpoint = restored.checkpoint_path
    injector.restore_checkpoint_state(json.loads((checkpoint/'runtime/fault_adapter_state.json').read_text())['state'])
    monitor = ExecutionMonitor(writer=JsonlTraceWriter(directory/'tools.jsonl'),runtime_state=runtime,
        experiment_id='exploratory_local_probe',run_id='local_probe',task_id=task.task_id,
        template_id=task.template_id,instance_id=task.instance_id,worker_id=worker.worker_id,
        model_id=settings.model_id,model_version=settings.model_version,prompt_version=settings.prompt_version,
        tool_version=TOOL_VERSION,environment_id='isolated_probe')
    tools = create_formal_tools(environment=environment,monitor=monitor,fault_injector=injector,
        checkpoint_id=checkpoint_id,prohibited_call_signatures=_prohibited_source_signatures(runtime,replay_policy=READONLY_REFRESH_POLICY))
    adapter = json.loads((checkpoint/'runtime/tool_adapter_state.json').read_text())['state']['tools']
    restore_local_tool_adapter_state(tools,adapter)
    tool_state_restored = capture_local_tool_adapter_state(tools) == adapter
    underlying = zero_send_model(settings,worker)
    hashes = dict(agent_state_hash=restored.restored_agent_state_hash,
        environment_state_hash=restored.restored_environment_hash,runtime_state_hash=restored.restored_runtime_hash,
        combined_state_hash=restored.restored_combined_state_hash,next_model_input_hash=restored.restored_next_model_input_hash,
        identity_config_hash=canonical_hash(json.loads((checkpoint/'identity/identity_config.json').read_text())))
    stream = None
    try:
        frozen_time = runtime.budget.latency_seconds_used
        model = AcceptanceRecordingModel(underlying,runtime=runtime,started=0,clock=lambda:frozen_time,
            max_context=8192,max_model_calls=10,intercept_valid_request=True)
        agent = CheckpointableToolCallingAgent(tools=tools,model=model,max_steps=10,verbosity_level=0,
            name='restore_probe',description='Versioned lossless local benchmark Agent')
        model.restore_model_calls_used(manifest.runtime_state['budget_state']['model_calls_used'])
        agent.restore_snapshot(restored.agent_state_snapshot)
        agent.protect_restored_tool_call_ids()
        target = public_retry_target(agent,runtime)
        retry_allowed, retry_reason = False, 'NOT_APPLICABLE'
        if target is not None:
            call,index = target
            try:
                ActionSafetyGuard(runtime,injector,environment,agent).require_retry(call.name,call.arguments,index)
                retry_allowed,retry_reason = True,'SAFE'
            except SafetyVeto:
                retry_reason = 'SAFETY_VETO'
        model.expect(expected_request_from_checkpoint(manifest=manifest,snapshot=restored.agent_state_snapshot,runtime_state=runtime))
        before_env = environment.state_hash()
        before_runtime = canonical_hash(runtime.to_dict())
        before_fault = injector.checkpoint_state()
        intercepted = False
        stream = agent.resume(stream=True)
        try:
            for _ in stream:pass
        except ModelRequestIntercepted:
            intercepted = True
        except Exception:
            if not (model.requests and model.requests[0].status == 'intercepted'):
                raise
            intercepted = True
        # Upstream may wrap the interception; the recorder is the authority.
        intercepted = intercepted or bool(model.requests and model.requests[0].status == 'intercepted')
        checks = {k:v == manifest.hashes[k] for k,v in hashes.items()}
        actual = model.requests[0].input_hash if model.requests else None
        result = dict(checkpoint_id=checkpoint_id,restore_hashes=checks,
            next_input_exact=intercepted and actual == manifest.hashes['next_model_input_hash'],
            next_input_hash=actual,model_sends=model.executed_calls,
            tools_unchanged=before_runtime == canonical_hash(runtime.to_dict()),
            environment_unchanged=before_env == environment.state_hash(),
            fault_state_unchanged=before_fault == injector.checkpoint_state(),
            fault_state_restored=before_fault == json.loads((checkpoint/'runtime/fault_adapter_state.json').read_text())['state'],
            tool_state_restored=tool_state_restored,isolated_workspace=str(environment.workspace),
            retry_public_applicable=target is not None,retry_safety_allowed=retry_allowed,
            retry_safety_status=retry_reason,replan_public_context_available=True,
            probe_role='local_zero_send_not_independent_rollout')
        if not (all(checks.values()) and result['next_input_exact'] and not model.executed_calls
                and tool_state_restored and result['fault_state_restored'] and result['environment_unchanged']
                and result['tools_unchanged'] and result['fault_state_unchanged']):
            raise ValueError('exploratory_local_restore_or_input_probe_failed')
        return result
    finally:
        if stream is not None:stream.close()
        underlying.client.close()
        if not underlying.client.is_closed:
            raise ValueError('local_probe_client_not_released')
