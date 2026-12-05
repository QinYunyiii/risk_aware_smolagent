"""Hash-bound reuse of Day 3's 48 saved Train instances, without rendering.

Private evaluator and fault controls stay here, separate from public model input.
Loading these cases is offline preparation, not permission to start a collector.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import yaml

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark.schema import DataSplit, Domain, FileFixture, TaskSpec, ToolStep
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.collection.formal_faults import FormalFaultConfig

DESIGN = 'configs/formal_intervention_expansion_v1.yaml'
DESIGN_SHA = 'a796a4eb8d7220b4e721b2eccdc3b39d3717c7a03932884b5000563be7b63627'
RECEIPT = 'docs/phase2/audits/p2_d5_day3_task_validation_v1.json'
RECEIPT_SHA = '9f0e555df4ad7361bc5fa1e2400ab7033991b56463e7661655dfd46cbd1541fc'
MANIFEST_SHA = '8ad36d9e7ee9cda78842890bbed868ea3ee489fa9da7fdde8868c6f891f965c7'
VERIFIER_SHA = 'd8dea47734f0fc5bc80ce09154a47da859e3b891969022fe05e35253d2bd3cea'


def checked(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('Saved expansion evidence changed: ' + path.name)
    return data


@dataclass(frozen=True)
class SavedExpansionCase:
    task: TaskSpec
    worker_id: str
    fault_case: dict
    hashes: dict
    source_path: str
    source_sha256: str


def load_saved_cases(root: Path) -> list[SavedExpansionCase]:
    root = root.resolve()
    design = yaml.safe_load(checked(root/DESIGN, DESIGN_SHA))
    receipt = json.loads(checked(root/RECEIPT, RECEIPT_SHA))
    if receipt['gate'] != 'PASS' or design['sampling']['split'] != 'train':
        raise ValueError('Saved expansion is not an accepted Train design')
    base = (root/receipt['private_evidence_root']/'stage_a_final').resolve()
    if not base.is_relative_to(root/'runs'):
        raise ValueError('Saved expansion directory escaped private run storage')
    manifest = json.loads(checked(base/'artifact_manifest.json', MANIFEST_SHA))
    index = {r['path']:r for r in manifest['files']}
    if len(index) != len(manifest['files']): raise ValueError('Duplicate expansion manifest member')
    def read(name):
        target = (base/name).resolve()
        if not target.is_relative_to(base) or name not in index:
            raise ValueError('Unbound expansion member')
        raw = checked(target,index[name]['sha256'])
        if len(raw) != index[name]['size_bytes']: raise ValueError('Expansion member size changed')
        return json.loads(raw) if name.endswith('.json') else [json.loads(s) for s in raw.splitlines() if s]
    validation = read('task_validation.json')
    expected = {r['task_id']:r for r in validation['cases']}
    result = []
    for slot in design['candidate_slots']:
        task_id = slot['candidate_task_id']
        name = task_id + '/task_spec_private.json'
        doc = read(name)
        task = TaskSpec(**{**doc,'domain':Domain(doc['domain']),'split':DataSplit(doc['split']),
            'files':tuple(FileFixture(**f) for f in doc['files']),
            'reference_steps':tuple(ToolStep(**s) for s in doc['reference_steps']),
            'inventory':tuple(doc['inventory']),'orders':tuple(doc['orders'])})
        if (task.split is not DataSplit.TRAIN or task.task_id != task_id
                or task.template_id != slot['candidate_template_id'] or task.domain.value != slot['domain']
                or task.seed != slot['instance_seed_candidate'] or slot['candidate_worker_id'] not in ('worker-0','worker-1')):
            raise ValueError('Saved case differs from original slot')
        parameters = dict(slot['internal_fault_parameters_candidate'] or {})
        if slot['fault_type_candidate'] == 'F4_STALE_OBSERVATION':
            rows = read(task_id+'/fault/tools.jsonl')
            if len(rows) != 1: raise ValueError('F4 authoritative observation is ambiguous')
            parameters = {'stale_result':rows[0]['tool_result']}
        fault = dict(fault_id=f'ix_fault_{slot["slot_number"]:03d}',
            fault_type=slot['fault_type_candidate'], fault_seed=slot['fault_seed_candidate'],
            target_tool=slot['target_tool_candidate'] or '*',
            call_indices=list(slot['target_call_indices_candidate']), parameters=parameters)
        FormalFaultConfig.from_case(fault)
        hashes = {'task_spec_hash':canonical_hash(task_to_dict(task)),
            'prompt_hash':hashlib.sha256(task.prompt.encode()).hexdigest(),
            'fixture_hash':canonical_hash({'files':[{'path':f.path,'content':f.content} for f in task.files],
                'orders':task.orders,'inventory':task.inventory}),
            'expected_hash':canonical_hash(task.expected),
            'reference_path_hash':canonical_hash([{'tool':s.tool,'arguments':s.arguments} for s in task.reference_steps]),
            'fault_config_hash':canonical_hash(fault)}
        row = expected[task_id]
        if not row['passed'] or any(row[k] != v for k,v in hashes.items()):
            raise ValueError('Saved TaskSpec or FaultCase hash differs from Day 3 receipt')
        result.append(SavedExpansionCase(task,slot['candidate_worker_id'],fault,hashes,
            str((base/name).relative_to(root)),index[name]['sha256']))
    checked(root/'src/risk_agent/benchmark/intervention_expansion_verifier.py', VERIFIER_SHA)
    if (len(result) != 48 or len({r.task.task_id for r in result}) != 48
            or len({r.task.template_id for r in result}) != 24):
        raise ValueError('Saved expansion cohort size changed')
    return result
