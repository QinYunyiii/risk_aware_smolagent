"""Offline restore admission, with a public-only Pilot selection boundary.

No Agent run/resume, tool dispatch, verifier execution or model request is made.
RestoreIdentity is an explicit identity projection, NOT a reconstructed TaskSpec
or an evaluator contract; live TaskSpec binding remains a separate prerequisite.
"""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from smolagents.models import Model
from smolagents.memory import ActionStep, TaskStep
from risk_agent.agent import AgentStateAdapter, RecordingModel
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark import TaskEnvironment
from risk_agent.benchmark.schema import DataSplit, Domain
from risk_agent.checkpoint import CheckpointManager
from risk_agent.collection.budget_boundary_audit import CheckpointableToolCallingAgent as BudgetAgent
from risk_agent.collection.output_contract import CheckpointableToolCallingAgent as LosslessAgent
from risk_agent.collection.continue_acceptance import AcceptanceRecordingModel
from risk_agent.collection.day5_gate import checkpoint_inventory, expected_request_from_checkpoint
from risk_agent.collection.benchmark_tools import capture_local_tool_adapter_state, restore_local_tool_adapter_state
from risk_agent.collection.formal_faults import FormalFaultConfig, FormalFaultInjector, create_formal_tools
from risk_agent.collection.continue_gate import READONLY_REFRESH_POLICY, _prohibited_source_signatures
from .model_backed_actions import ActionInputContract, public_retry_target
from .model_backed_runner import build_agent, make_monitor, write_json
from .model_backed_safety import ActionSafetyGuard
from .model_backed_schema import Action, SafetyVeto


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class RestoreIdentity:
    task_id: str
    template_id: str
    instance_id: str
    domain: Domain
    split: DataSplit
    seed: int
    prompt: str


class NoRequestModel(Model):
    """Identity/schema reconstruction only; delegates absolutely no requests."""
    def __init__(self, frozen: dict) -> None:
        super().__init__(model_id=frozen['model_id'],
            flatten_messages_as_text=frozen['flatten_messages_as_text'],
            tool_name_key=frozen['tool_name_key'], tool_arguments_key=frozen['tool_arguments_key'],
            **copy.deepcopy(frozen['generation']))
        self.custom_role_conversions = copy.deepcopy(frozen.get('custom_role_conversions'))
        self.requests = 0

    def generate(self, *args: Any, **kwargs: Any) -> Any:
        self.requests += 1
        raise AssertionError('Restore-only audit must never request a model')


def infer_domain(payload: dict) -> Domain:
    names = {t['name'] for t in payload['tool_registry']}
    for name, domain in [('read_csv', Domain.DATA_ANALYSIS), ('read_file', Domain.FILE_RETRIEVAL),
                         ('get_order', Domain.API_WORKFLOW), ('calculator', Domain.CALCULATION_LOGIC)]:
        if name in names:
            return domain
    raise ValueError('Cannot identify registered domain')


@dataclass(frozen=True)
class PublicPilotState:
    """Selector cannot receive fault plans, labels, safety evidence or outcomes."""
    checkpoint_id: str
    source_run_id: str
    source_checkpoint_hash: str
    domain: str
    split: str
    public_error_kind: str
    last_tool: str
    remaining_steps: int
    remaining_tokens: int
    remaining_latency_seconds: float
    structurally_verified: bool
    source_is_formal_train: bool
    public_retry_applicable: bool


def select_pilot(states: list[PublicPilotState], per_domain: int = 3) -> list[PublicPilotState]:
    """Predeclared: 3/domain, public Timeout/503 first, then stable source IDs.

    No final label, fault category or hidden safety field is accepted. Maximize
    distinct templates implicitly via the public task family only in future v2;
    v1 uses public error/ID ordering and makes no independence claim.
    """
    if per_domain != 3 or any(type(s) is not PublicPilotState for s in states):
        raise ValueError('Frozen selector accepts exactly its public-only projection')
    selected = []
    for domain in sorted(d.value for d in Domain):
        pool = [s for s in states if s.domain == domain and s.split == 'train'
            and s.structurally_verified and s.source_is_formal_train and s.remaining_steps >= 1
            and s.remaining_tokens > 0 and s.remaining_latency_seconds > 0]
        pool.sort(key=lambda s: (not s.public_retry_applicable, s.public_error_kind == 'NONE',
                                s.source_run_id, s.checkpoint_id))
        selected.extend(pool[:per_domain])
    if not 8 <= len(selected) <= 12:
        raise ValueError(f'Insufficient eligible Train candidates: {len(selected)}')
    return selected


def audit_checkpoint(*, source: Path, output: Path, replan_prompt: str,
                     provenance_verified: bool, source_run_id: str,
                     formal_train: bool) -> tuple[dict, PublicPilotState | None]:
    """Copy first; existing manager verifies/restores only the independent copy."""
    output.mkdir(parents=True, exist_ok=False)
    before = checkpoint_inventory(source)
    row: dict[str, Any] = {'checkpoint_id': source.name, 'source_run_id': source_run_id,
        'source_ref': str(source), 'source_checkpoint_hash': canonical_hash(before),
        'source_evidence_role': 'historical_real_qwen_source' if provenance_verified else 'UNVERIFIED_SOURCE',
        'audit_evidence_role': 'offline_fixture_not_formal', 'provenance_verified': provenance_verified,
        'checkpoint_version': None, 'six_hashes_verified': False, 'agent_restore': False,
        'runtime_restore': False, 'environment_restore': False, 'tool_adapter_restore': False,
        'fault_adapter_restore': False, 'source_unchanged': False,
        'eligibility': 'MISSING_EVIDENCE', 'rejection_reason': None}
    public = None
    try:
        manifest = json.loads((source/'manifest.json').read_text())
        row['checkpoint_version'] = manifest['schema_version']
        if manifest['schema_version'] != '2.0.0':
            row.update(eligibility='INCOMPATIBLE', rejection_reason='not_complete_checkpoint_v2')
            return row, None
        identity = manifest['identity']
        row.update({key: identity.get(key) for key in ('checkpoint_id','model_id','model_version','task_id','split')})
        if identity['split'] != 'train':
            row['rejection_reason'] = 'non_train_not_opened'
            return row, None
        if not provenance_verified:
            row['rejection_reason'] = 'source_not_bound_to_trusted_manifest_and_source_provider_evidence'
            return row, None
        copied = output/'checkpoint_copy'/source.name
        copied.parent.mkdir()
        shutil.copytree(source, copied)
        if checkpoint_inventory(copied) != before:
            raise ValueError('Audit copy differs from Source bytes')
        payload = json.loads((copied/'agent/agent_state.json').read_text())['payload']
        domain = infer_domain(payload);row['domain'] = domain.value
        task = RestoreIdentity(identity['task_id'], identity['template_id'], identity['instance_id'],
            domain, DataSplit.TRAIN, identity['seed'], payload['agent']['task'])
        env = TaskEnvironment(output/'restore', task)
        manager = CheckpointManager(copied.parent)
        manager.verify_v2(checkpoint_id=copied.name, environment=env)
        restored = manager.restore_v2(checkpoint_id=copied.name, environment=env)
        row.update(runtime_restore=True, environment_restore=True,
                   original_identity_config_hash=restored.manifest.hashes['identity_config_hash'])
        runtime = restored.runtime_state
        fault = json.loads((copied/'runtime/fault_adapter_state.json').read_text())
        injector = None
        if fault['status'] == 'stateful':
            raw = fault['state']['fault_identity']
            injector = FormalFaultInjector(FormalFaultConfig.from_case({**raw,'fault_seed':raw['seed']}))
            injector.restore_checkpoint_state(fault['state'])
            if injector.checkpoint_state() != fault['state']:
                raise ValueError('Fault Adapter roundtrip differs')
        elif fault['status'] != 'not_instantiated':
            raise ValueError('Unsupported fault adapter status')
        row['fault_adapter_restore'] = True
        tools = create_formal_tools(environment=env, monitor=make_monitor(task,runtime,output),
            checkpoint_id=copied.name, fault_injector=injector,
            prohibited_call_signatures=_prohibited_source_signatures(runtime,replay_policy=READONLY_REFRESH_POLICY))
        adapter = json.loads((copied/'runtime/tool_adapter_state.json').read_text())
        restore_local_tool_adapter_state(tools,adapter['state']['tools'])
        if capture_local_tool_adapter_state(tools) != adapter['state']['tools']:
            raise ValueError('Tool Adapter roundtrip differs')
        row['tool_adapter_restore'] = True
        agents = {f'{c.__module__}.{c.__qualname__}':c for c in (BudgetAgent,LosslessAgent)}
        models = {f'{c.__module__}.{c.__qualname__}':c for c in (RecordingModel,AcceptanceRecordingModel)}
        row.update(agent_class=payload['agent']['class'],recorder_class=payload['model']['class'])
        if payload['agent']['class'] not in agents or payload['model']['class'] not in models:
            row.update(eligibility='INCOMPATIBLE',rejection_reason='unsupported_day3_agent_or_recorder_class')
            return row,None
        client = NoRequestModel(payload['model'])
        agent,model = build_agent(client=client,runtime=runtime,tools=tools,directory=output,task=task,
            max_steps=payload['agent']['max_steps'],max_model_calls=manifest['runtime_state']['budget_state']['max_model_calls'],
            agent_class=agents[payload['agent']['class']],model_class=models[payload['model']['class']])
        model.restore_model_calls_used(manifest['runtime_state']['budget_state']['model_calls_used'])
        agent.restore_snapshot(restored.agent_state_snapshot);agent.protect_restored_tool_call_ids()
        snapshot = AgentStateAdapter.capture(agent)
        hashes = {'agent_state_hash':snapshot.agent_state_hash,
            'next_model_input_hash':snapshot.payload['next_model_input_hash'],
            'environment_state_hash':restored.restored_environment_hash,
            'runtime_state_hash':restored.restored_runtime_hash,
            'identity_config_hash':restored.manifest.hashes['identity_config_hash'],
            'combined_state_hash':restored.restored_combined_state_hash}
        if hashes != dict(manifest['hashes']) or runtime.agent_memory != snapshot.payload['memory']['steps']:
            raise ValueError('Live restored state or Memory projection differs')
        row.update(six_hashes_verified=True,initial_hashes=hashes,agent_restore=True,memory_lossless=True,
            sqlite_copy_inode_distinct=env.database_path.stat().st_ino != (source/'environment/sqlite_backup.sqlite3').stat().st_ino)
        verifier_identity = json.loads((copied/'identity/identity_config.json').read_text())
        verifier = Path(__file__).parents[1]/'benchmark/verifier.py'
        row['verifier_version'] = identity['verifier_version']
        row['verifier_matches'] = verifier_identity['verifier_content_hash'] == sha256_file(verifier)
        # Complete runtime history must align one-to-one with announced calls.
        announced = [(c.name,c.arguments) for s in agent.memory.steps if isinstance(s,ActionStep) for c in s.tool_calls or []]
        executed = [(h.tool_name,dict(h.tool_arguments)) for h in runtime.tool_history]
        row['tool_history_memory_aligned'] = announced == executed
        if not row['verifier_matches'] or announced != executed:
            row.update(eligibility='INCOMPATIBLE',rejection_reason='verifier_or_history_contract_mismatch')
            return row,None
        baseline = expected_request_from_checkpoint(manifest=restored.manifest,
            snapshot=restored.agent_state_snapshot,runtime_state=runtime)
        ActionInputContract(agent,baseline,Action.CONTINUE,None).bind(agent,runtime,model)
        # REPLAN contract on a separate freshly rebuilt live Agent and recorder.
        other_client = NoRequestModel(payload['model'])
        other_runtime = copy.deepcopy(runtime)
        other_tools = create_formal_tools(environment=env,monitor=make_monitor(task,other_runtime,output/'replan_contract'),
                                          fault_injector=None)
        # Tool schemas/classes are the same; no tool executes and state is not shared across experiments.
        other_agent,other_model = build_agent(client=other_client,runtime=other_runtime,tools=other_tools,
            directory=output/'replan_contract',task=task,max_steps=agent.max_steps,
            max_model_calls=baseline.max_model_calls,agent_class=type(agent),model_class=type(model))
        other_model.restore_model_calls_used(baseline.model_calls_used)
        other_agent.restore_snapshot(restored.agent_state_snapshot)
        contract = ActionInputContract(other_agent,baseline,Action.REPLAN,replan_prompt)
        step=TaskStep(task=replan_prompt);other_agent.memory.steps.append(step);contract.register(step)
        _,delta=contract.bind(other_agent,other_runtime,other_model)
        target = public_retry_target(agent,runtime)
        safety = None
        if target:
            try:
                ActionSafetyGuard(runtime,injector,env,agent).require_retry(target[0].name,target[0].arguments,target[1])
                safety = {'status':'ALLOWED','reason':None}
            except SafetyVeto as exc:
                safety = {'status':'SAFETY_VETO','reason':str(exc)}
        steps = agent.max_steps-agent.step_number
        remaining = runtime.budget
        continue_ok = steps>=1 and remaining.tokens_used<remaining.max_tokens and remaining.latency_seconds_used<remaining.max_latency_seconds
        retry_ok = bool(target and safety['status']=='ALLOWED' and steps>=2 and remaining.tool_calls_used<remaining.max_tool_calls)
        actions = {'CONTINUE':{'status':'APPLICABLE' if continue_ok else 'NOT_APPLICABLE'},
            'REPLAN':{'status':'APPLICABLE' if continue_ok else 'NOT_APPLICABLE','frozen_instruction_contract_verified':True,
                      'intervention_prompt_hash':delta['intervention_prompt_hash']},
            'RETRY':{'status':'APPLICABLE' if retry_ok else ('SAFETY_VETO' if target and safety['status']=='SAFETY_VETO' else 'NOT_APPLICABLE'),
                'public_applicable':bool(target),'safety_audit_separate':safety,
                'reason':None if retry_ok else ('latest_public_failure_not_timeout_or_503' if not target else 'safety_or_remaining_budget')}}
        row.update(eligibility='VERIFIED',rejection_reason=None,actions=actions,model_requests=client.requests+other_client.requests,
            runner_direct_live_admission=False,restore_identity_projection_only=True,full_verifier_taskspec_binding='PENDING_GATE_B_ADAPTER')
        actions_public = [s for s in agent.memory.steps if isinstance(s,ActionStep)]
        last = actions_public[-1]
        text = str(last.error) if last.error else ''
        kind = 'TIMEOUT' if 'Timeout:' in text else 'TOOL_503' if '503 Service Unavailable' in text else 'OTHER_PUBLIC_ERROR' if text else 'NONE'
        public = PublicPilotState(copied.name,source_run_id,canonical_hash(before),domain.value,'train',kind,
            last.tool_calls[-1].name if last.tool_calls else 'none',steps,remaining.max_tokens-remaining.tokens_used,
            remaining.max_latency_seconds-remaining.latency_seconds_used,True,formal_train,bool(target))
    except (OSError,TimeoutError) as exc:
        row.update(eligibility='INFRASTRUCTURE_CENSORING',rejection_reason=f'{type(exc).__name__}: {exc}')
    except (Exception,SafetyVeto) as exc:
        row.update(eligibility='INCOMPATIBLE',rejection_reason=f'{type(exc).__name__}: {exc}')
    finally:
        row['source_unchanged'] = before == checkpoint_inventory(source)
        if not row['source_unchanged']:
            row.update(eligibility='INCOMPATIBLE',rejection_reason='source_changed');public=None
        write_json(output/'restore_receipt.json',row)
    return row,public


def freeze_pilot(states: list[PublicPilotState], audit_rows: list[dict]) -> dict:
    selected = select_pilot(states)
    by_id = {(r['source_run_id'],r['checkpoint_id']):r for r in audit_rows}
    records = []
    for index,s in enumerate(selected,1):
        row = by_id[s.source_run_id,s.checkpoint_id]
        eligible = [action for action,detail in row['actions'].items() if detail['status']=='APPLICABLE']
        records.append({'pilot_candidate_id':f'pilot_day4_{index:02d}',**asdict(s),
            'public_state_summary':{'latest_error':s.public_error_kind,'last_tool':s.last_tool,
                'remaining_steps':s.remaining_steps,'remaining_tokens':s.remaining_tokens,
                'remaining_latency_seconds':s.remaining_latency_seconds},
            'eligible_actions':eligible,'action_applicability':row['actions'],
            'selection_method':'public-only-v1: 3/domain; public Timeout/503 first, other public errors next, stable run_id/checkpoint_id',
            'selection_reason':'domain coverage and public error/applicability coverage; no outcome/safety-based ranking',
            'label_free_selection':True,'pilot_reserved':True,'formal_experiment':False,
            'pilot_executed':False,'real_execution_authorized':False})
    result = {'schema_version':1,'status':'FROZEN_PILOT_CANDIDATES_NOT_EXECUTABLE',
        'evidence_role':'offline_fixture_not_formal','source_evidence_role':'historical_real_qwen_formal_train',
        'formal_experiment':False,'label_free_selection':True,'pilot_reserved':True,
        'real_execution_authorized':False,'candidate_count':len(records),
        'domain_counts':dict(Counter(s.domain for s in selected)),
        'action_applicable_counts':dict(Counter(a for r in records for a in r['eligible_actions'])),
        'action_not_applicable_counts':{a:sum(r['action_applicability'][a]['status']=='NOT_APPLICABLE' for r in records) for a in ('CONTINUE','RETRY','REPLAN')},
        'excluded_count':len(states)-len(selected),'excluded_reasons':{'not_selected_by_predeclared_domain_quota_and_public_order':len(states)-len(selected)},
        'no_outcome_based_replacement':True,'records':records}
    # Self-independent canonical payload digest. Exact file digest is in acceptance/sidecar.
    result['manifest_payload_sha256'] = canonical_hash(result)
    return result
