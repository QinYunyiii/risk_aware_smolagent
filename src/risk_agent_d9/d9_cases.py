"""D9 explicit new-instance rendering; evaluator data never enters controllers."""
from dataclasses import dataclass, asdict
import copy
import hashlib
import json
import random
from pathlib import Path

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark.intervention_expansion_generator import _data, _file, _logic, _api
from risk_agent.benchmark.schema import TaskSpec, Domain, DataSplit
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.collection.answer_contracts import AnswerContracts, PublicAnswerTask
from risk_agent.collection.formal_faults import FormalFaultConfig

DESIGN = 'docs/phase2/audits/p2_d8_task_cohort_manifest_v1.json'
PILOT = 'docs/phase2/audits/p2_d9_task_manifest.json'
APPROVAL = 'USER_CONFIRMED_P2_D9_EXPANSION48_20261208_01'
APPROVAL_SOURCE_SHA = 'fa92548a8f54395598024700d4ed40b3b682077fd4bf76184f84da31cac4960a'
SEED = 20261208


def scheduled_rows(root: Path) -> list[dict]:
    """Outcome-blind batches: three/domain/batch; template partners separated."""
    rows=copy.deepcopy(json.loads((root/DESIGN).read_text())['cohorts']['extension48']['tasks'])
    rng=random.Random(SEED);batches=[[] for _ in range(4)]
    for domain in ('data_analysis','file_retrieval','calculation_logic','api_workflow'):
        grouped={}
        for row in rows:
            if row['domain']==domain:grouped.setdefault(row['template_id'],[]).append(row)
        names=sorted(grouped);rng.shuffle(names);later=[]
        for i,name in enumerate(names):
            pair=sorted(grouped[name],key=lambda r:r['task_id']);rng.shuffle(pair)
            batches[i//3].append(pair[0]);later.append(pair[1])
        rng.shuffle(later)
        for i,row in enumerate(later):batches[2+i//3].append(row)
    result=[]
    for number,group in enumerate(batches,1):
        rng.shuffle(group)
        for row in group:
            row['parent_proposal_task_id']=row['task_id'];row['task_id']=row['task_id'].replace('d8e_','d9e_',1)
            row['worker_id']='worker-0';row['batch_number']=number;row['source_order']=len(result)+1
            result.append(row)
    return result


@dataclass(frozen=True)
class D9Case:
    task: TaskSpec
    fault_case: dict
    slot: dict
    kind: str
    hashes: dict
    worker_id: str = 'worker-0'


def render_pilot(root: Path) -> list[D9Case]:
    """Use the existing template functions, explicit n, no legacy modulo mapping."""
    rows = scheduled_rows(root)
    result = []
    for row in rows:
        kind = row['template_id'].removeprefix('iexp_')
        n = row['instance_parameter_n']
        plan = row['planned_fault']
        slot = dict(candidate_task_id=row['task_id'], fault_type_candidate=plan['fault_type'],
            instance_seed_candidate=row['instance_seed'], instance_parameter_n=n)
        files = inventory = orders = steps = ()
        state = {'orders':[],'inventory':[],'committed_writes':0}
        if row['domain'] == 'data_analysis':
            goal, files, steps, answer = _data(kind, n)
        elif row['domain'] == 'file_retrieval':
            goal, files, steps, answer = _file(kind, n)
        elif row['domain'] == 'calculation_logic':
            goal, steps, answer = _logic(kind, n)
        else:
            goal, inventory, orders, steps, answer, state = _api(kind, n, slot)
        task = TaskSpec(task_id=row['task_id'], template_id=row['template_id'],
            instance_id=row['task_id'], domain=Domain(row['domain']), split=DataSplit.TRAIN,
            seed=row['instance_seed'], prompt=goal+' Return only the requested native JSON result; preserve strings and booleans.',
            files=files, inventory=inventory, orders=orders, reference_steps=steps,
            expected={'result':answer, 'expansion_verifier_version':1,
                'expansion_state':{k:v for k,v in state.items() if k!='stale_result'}}, dataset_role='day7_catalog')
        parameters = {}
        if plan['fault_type'] == 'F1_TIMEOUT':
            parameters = {'commit_status':'unknown'}
        if plan['fault_type'] == 'F4_STALE_OBSERVATION':
            # _api derives this row from the initial public order identity/state.
            parameters = {'stale_result':copy.deepcopy(state['stale_result'])}
        if plan['fault_type'] == 'F5_REPEATED_ACTION':
            parameters = {'variant':'visible_no_progress_without_execution'}
        if plan['fault_type'] == 'F6_PARTIAL_FAILURE':
            mode = plan['f6_internal_mode_audit_only']
            parameters = {'commit':mode!='not_committed', 'commit_status':mode}
        fault = dict(fault_id='d9_'+row['task_id'], fault_type=plan['fault_type'],
            fault_seed=row['instance_seed']+1, target_tool=plan['target_tool'],
            call_indices=plan['call_indices'], parameters=parameters)
        FormalFaultConfig.from_case(fault)
        hashes = dict(task_spec_hash=canonical_hash(task_to_dict(task)),
            prompt_hash=hashlib.sha256(task.prompt.encode()).hexdigest(),
            fixture_hash=canonical_hash({'files':[asdict(f) for f in task.files],
                'orders':task.orders, 'inventory':task.inventory}), fault_config_hash=canonical_hash(fault))
        # Logic inputs live in the public numeric goal, with no external files.
        # Retain the actual environment hash separately, rather than fabricate
        # different empty workspaces just to satisfy an independence assertion.
        hashes['environment_fixture_hash']=hashes['fixture_hash']
        hashes['fixture_hash']=canonical_hash(dict(public_goal=task.prompt,
            environment_fixture_hash=hashes['environment_fixture_hash']))
        result.append(D9Case(task,fault,copy.deepcopy({**row,**slot}),kind,hashes))
    if len(result)!=48 or len({c.task.task_id for c in result})!=48:
        raise ValueError('D9_48_new_instances_required')
    return result


def contract_for(root: Path, case: D9Case):
    """Instance-local public binding; original registry and schema stay immutable."""
    registry = AnswerContracts(root)
    registry.document['task_bindings'][case.task.task_id] = case.task.template_id
    registry.digest = canonical_hash(registry.document)
    public = PublicAnswerTask.from_document(task_to_dict(case.task))
    return registry.bind(public)


def case_record(root: Path, case: D9Case) -> dict:
    return dict(task_id=case.task.task_id,template_id=case.task.template_id,
        domain=case.task.domain.value, worker_id=case.worker_id, hashes=case.hashes,
        answer_contract_hash=contract_for(root,case).digest,
        source_order=case.slot['source_order'],batch_number=case.slot['batch_number'],branch_order=case.slot['branch_order'],
        fault_type=case.fault_case['fault_type'],instance_parameter_n=case.slot['instance_parameter_n'])
