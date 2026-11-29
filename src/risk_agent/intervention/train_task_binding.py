"""Bind frozen Pilot tasks to the original serialized Catalog and render chain.

Nonselected JSON records are skipped as byte spans, never deserialized. Original
evaluator fields are retained internally; they are not a model planning API.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from functools import lru_cache
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark.schema import DataSplit,Domain,FileFixture,TaskSpec,TaskTemplate,ToolStep
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.benchmark.verifier import DeterministicVerifier
from risk_agent.collection.protocol_freeze import render_exact_identifier_prompt
from risk_agent.collection.protocol_freeze_v2_2 import append_output_contract
from risk_agent.collection.day5_gate import checkpoint_inventory
from .model_backed_schema import CheckpointInput, InputContractViolation

PILOT_PATH='docs/phase2/audits/p2_d5_day4_pilot_manifest_v1.json'
PILOT_SHA='de5acfa60be5c660cf693b3aa1f047fc6bb3f26fd8d55858484fa720dd15cad5'
CATALOG_PATH='runs/phase2_catalog/p2_d1_20261123_004/task_catalog.json'
CATALOG_SHA='0aed3890ebe6ac67f373c01394407b07fde432f9cb2c4ab674153539f6e5dab0'
VERIFIER_ID='deterministic-verifier-v2.1'


def selected_json_records(raw: bytes, key: str, id_key: str, wanted: set[str]) -> dict[str,dict]:
    """Read only selected complete records from a pinned pretty-printed Catalog.

    Scanning delimiters/string escapes and exact IDs is lexical, not semantic
    consumption of skipped Validation/Test task bodies.
    """
    marker=re.search(rb'(?m)^  "'+key.encode()+rb'": \[',raw)
    if not marker:raise ValueError('Missing authoritative Catalog array')
    i=marker.end();found={}
    while i<len(raw):
        while raw[i] in b' \t\r\n,':i+=1
        if raw[i]==93:break
        if raw[i]!=123:raise ValueError('Catalog record must be an object')
        start=i;depth=0;quoted=False;escape=False
        while i<len(raw):
            c=raw[i];i+=1
            if quoted:
                if escape:escape=False
                elif c==92:escape=True
                elif c==34:quoted=False
            elif c==34:quoted=True
            elif c in (123,91):depth+=1
            elif c in (125,93):
                depth-=1
                if depth==0:break
        block=raw[start:i]
        match=re.search(rb'"'+id_key.encode()+rb'"\s*:\s*"([^"\\]+)"',block)
        identity=match.group(1).decode() if match else None
        if identity in wanted:
            if identity in found:raise ValueError('Duplicate selected Catalog ID')
            found[identity]=json.loads(block)
    if set(found)!=wanted:raise ValueError('MISSING_TASKSPEC_EVIDENCE: selected original Catalog record missing')
    return found


def checked(root: Path, name: str, digest: str) -> bytes:
    path=root/name
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):raise ValueError('Unsafe binding path')
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('Binding source hash mismatch: '+name)
    return raw


@lru_cache(maxsize=24)
def original_private_contract(root: str, task_id: str) -> tuple[str,str,str]:
    raw=checked(Path(root),CATALOG_PATH,CATALOG_SHA)
    original=selected_json_records(raw,'tasks','task_id',{task_id})[task_id]
    if original['agent_view']['split']!='train':raise ValueError('Only original Train task contracts are admitted')
    control=original['evaluation_control']
    return canonical_hash(control['expected']),canonical_hash(control['reference_steps']),canonical_hash(original['environment_setup'])


@dataclass(frozen=True)
class BoundTask:
    checkpoint: CheckpointInput
    record: dict[str,Any]
    commitment: str

    def validate(self, root: Path) -> None:
        if canonical_hash(self.record)!=self.commitment:
            raise InputContractViolation('binding_record_modified')
        task=self.checkpoint.task;row=self.record
        if canonical_hash(task_to_dict(task))!=row['taskspec_hash']:
            raise InputContractViolation('taskspec_hash_mismatch')
        expected,steps,environment=original_private_contract(str(root.resolve()),task.task_id)
        actual_environment={'files':[{'path':f.path,'content':f.content} for f in task.files],
                            'inventory':[dict(r) for r in task.inventory],'orders':[dict(r) for r in task.orders]}
        actual_steps=[{'tool':s.tool,'arguments':s.arguments} for s in task.reference_steps]
        if (canonical_hash(task.expected)!=expected or canonical_hash(actual_steps)!=steps
                or canonical_hash(actual_environment)!=environment):
            raise InputContractViolation('task_controls_differ_from_original_serialized_catalog')
        path=self.checkpoint.checkpoint_path
        if canonical_hash(checkpoint_inventory(path))!=row['source_checkpoint_hash']:
            raise InputContractViolation('source_checkpoint_hash_mismatch')
        identity=json.loads((path/'identity/identity_config.json').read_text())
        for key in ('model_id','model_version','worker_id','verifier_version','catalog_hash','tool_version'):
            if identity[key]!=row[key]:raise InputContractViolation('binding_identity_mismatch:'+key)
        if row['verifier_version']!=VERIFIER_ID or row['verifier_id']!=VERIFIER_ID:
            raise InputContractViolation('unsupported_verifier_version')
        if hashlib.sha256((root/'src/risk_agent/benchmark/verifier.py').read_bytes()).hexdigest()!=row['verifier_content_hash']:
            raise InputContractViolation('verifier_content_mismatch')
        if row['tool_catalog_content_hash']!=hashlib.sha256((root/'src/risk_agent/collection/benchmark_tools.py').read_bytes()).hexdigest():
            raise InputContractViolation('tool_catalog_content_mismatch')
        checked(root,PILOT_PATH,PILOT_SHA)

    def verifier(self, root: Path) -> DeterministicVerifier:
        self.validate(root)
        return BoundVerifier(self)


class BoundVerifier:
    """Exact original verifier after independent environment-integrity admission.

    Illegal side effects outside this tool catalog are an unverifiable execution,
    not a new task-failure label or an alteration of the frozen success formula.
    """
    def __init__(self, binding: BoundTask) -> None:
        self.binding=binding
        self.original=DeterministicVerifier()

    def verify(self, task: TaskSpec, environment: Any, result: Any):
        if canonical_hash(task_to_dict(task))!=self.binding.record['taskspec_hash']:
            raise ValueError('Verifier TaskSpec differs from bound original')
        state=environment.state_manifest()
        files={f.path:hashlib.sha256(f.content.encode()).hexdigest() for f in task.files}
        if state['files']!=files or sorted(state['inventory'],key=lambda r:r['sku'])!=sorted(task.inventory,key=lambda r:r['sku']):
            raise ValueError('Environment integrity failure: unregistered file/inventory effect')
        if {r['order_id'] for r in state['orders']}!={r['order_id'] for r in task.orders}:
            raise ValueError('Environment integrity failure: unregistered order identity')
        if task.domain is not Domain.API_WORKFLOW and (state['orders']!=list(task.orders) or state['idempotency_keys']):
            raise ValueError('Environment integrity failure: read-only domain mutated database')
        return self.original.verify(task,environment,result)


def load_pilot_bindings(root: Path, output: Path) -> list[BoundTask]:
    """Source IDs only index original records; no task inferred from the snapshot."""
    root=root.resolve();output.mkdir(parents=True,exist_ok=False)
    pilot=json.loads(checked(root,PILOT_PATH,PILOT_SHA))
    acceptance=json.loads((root/'docs/phase2/audits/p2_d5_day4_gate_a_acceptance_v1.json').read_text())
    if acceptance['pilot_manifest_sha256']!=PILOT_SHA:raise ValueError('Untrusted Pilot mapping')
    by={(r['source_run_id'],r['checkpoint_id']):r for r in acceptance['checkpoint_compatibility']}
    sources=[by[r['source_run_id'],r['checkpoint_id']] for r in pilot['records']]
    ids={r['task_id'] for r in sources}
    raw=checked(root,CATALOG_PATH,CATALOG_SHA)
    records=selected_json_records(raw,'tasks','task_id',ids)
    template_ids={r['agent_view']['template_id'] for r in records.values()}
    templates=selected_json_records(raw,'templates','template_id',template_ids)
    freeze=json.loads((root/'docs/phase2/protocol_freeze_manifest_v2_1.json').read_text())
    current=json.loads(checked(root,'docs/phase2/protocol_freeze_manifest_v2_2.json',
        '48ddf9fb43fbed19ac5f40bd6d14c6879a267464616b42673b9e34b36679dc11'))
    revision_path='docs/phase2/protocol_freeze_manifest_v2_1_readonly_refresh.json'
    revision=json.loads(checked(root,revision_path,current['files'][revision_path]))
    frozen_dependencies={**freeze['files'],**revision['files']}
    # Verify only original definition/render/verifier/tool dependencies; no mixed loader.
    required=('src/risk_agent/benchmark/task_generator.py','src/risk_agent/benchmark/schema.py',
        'src/risk_agent/benchmark/verifier.py','src/risk_agent/collection/benchmark_tools.py',
        'src/risk_agent/collection/protocol_freeze.py','configs/task_templates.yaml','configs/task_templates_v2.yaml')
    dependencies={}
    for name in required:
        checked(root,name,frozen_dependencies[name]);dependencies[name]=frozen_dependencies[name]
    for name in ('src/risk_agent/collection/protocol_freeze_v2_2.py','configs/continue_output_contract_v1.txt'):
        checked(root,name,current['files'][name]);dependencies[name]=current['files'][name]
    contract=(root/'configs/continue_output_contract_v1.txt').read_text()
    result=[]
    for candidate,source in zip(pilot['records'],sources):
        saved=records[source['task_id']];agent=saved['agent_view'];env=saved['environment_setup'];control=saved['evaluation_control']
        if agent['split']!='train' or templates[agent['template_id']]['split']!='train':
            raise ValueError('Non-Train original task cannot be admitted')
        task=TaskSpec(task_id=agent['task_id'],template_id=agent['template_id'],instance_id=agent['instance_id'],
            domain=Domain(agent['domain']),split=DataSplit.TRAIN,seed=agent['seed'],prompt=agent['prompt'],
            files=tuple(FileFixture(**f) for f in env['files']),inventory=tuple(env['inventory']),orders=tuple(env['orders']),
            reference_steps=tuple(ToolStep(**s) for s in control['reference_steps']),expected=copy.deepcopy(control['expected']),dataset_role='day7_catalog')
        base_hash=canonical_hash(task_to_dict(task))
        template=templates[task.template_id]
        if template['family']=='multi_api':
            original_template=TaskTemplate(task.template_id,task.domain,DataSplit.TRAIN,template['family'],
                template['base_seed'],{**template['agent_parameters'],**template['control']})
            task=replace(task,prompt=render_exact_identifier_prompt(task,original_template))
        task=replace(task,prompt=append_output_contract(task.prompt,contract))
        path=root/source['source_ref'];manifest=json.loads((path/'manifest.json').read_text());identity=json.loads((path/'identity/identity_config.json').read_text())
        payload=json.loads((path/'agent/agent_state.json').read_text())['payload']
        if (manifest['identity']['task_id']!=task.task_id or manifest['identity']['seed']!=task.seed
                or manifest['identity']['template_id']!=task.template_id or task.prompt!=payload['agent']['task']
                or identity['catalog_hash']!=current['effective_catalog_sha256'] or task.domain.value!=source['domain']):
            raise ValueError('Original task/render/catalog does not match Source')
        if not task.expected or not task.reference_steps:raise ValueError('MISSING_TASKSPEC_EVIDENCE: incomplete evaluator contract')
        row={'pilot_candidate_id':candidate['pilot_candidate_id'],'checkpoint_id':source['checkpoint_id'],
            'source_run_id':source['source_run_id'],'task_id':task.task_id,'domain':task.domain.value,'split':'train',
            'source_checkpoint_hash':candidate['source_checkpoint_hash'],'taskspec_hash':canonical_hash(task_to_dict(task)),
            'original_serialized_task_hash':canonical_hash(saved),'original_base_taskspec_hash':base_hash,
            'original_taskspec_file':CATALOG_PATH,'original_taskspec_file_hash':CATALOG_SHA,
            'binding_origin':'original serialized agent/environment/evaluation_control plus unchanged frozen public v2.1/v2.2 render chain',
            'verifier_id':VERIFIER_ID,'verifier_version':identity['verifier_version'],
            'verifier_content_hash':identity['verifier_content_hash'],'catalog_version':'risk-continue-v2.2.0/output-contract-v1',
            'catalog_hash':identity['catalog_hash'],'tool_version':identity['tool_version'],
            'tool_catalog_content_hash':dependencies['src/risk_agent/collection/benchmark_tools.py'],
            'model_id':identity['model_id'],'model_version':identity['model_version'],'worker_id':identity['worker_id'],
            'environment_definition_hash':canonical_hash(env),'source_dependency_hashes':dependencies,
            'binding_status':'BOUND','rejection_reason':None,'hidden_information_isolated':True,
            'real_execution_authorized':False}
        binding=BoundTask(CheckpointInput(source['checkpoint_id'],path,task),row,canonical_hash(row))
        binding.validate(root)
        with (output/(task.task_id+'.json')).open('x') as file:json.dump(task_to_dict(task),file,ensure_ascii=False,indent=2)
        result.append(binding)
    return result
