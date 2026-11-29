import copy,json
from dataclasses import replace
from pathlib import Path
import pytest

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark import TaskEnvironment
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.intervention.train_task_binding import load_pilot_bindings,selected_json_records
from risk_agent.intervention.model_backed_schema import InputContractViolation
from production_adapter_helpers import ROOT,local_binding


@pytest.fixture(scope='module')
def bindings(tmp_path_factory):
    return load_pilot_bindings(ROOT,tmp_path_factory.mktemp('original_task_binding')/'tasks')


def test_all_twelve_original_tasks_and_exact_evaluator_versions(bindings):
    assert len(bindings)==12
    for b in bindings:
        b.validate(ROOT)
        assert canonical_hash(task_to_dict(b.checkpoint.task))==b.record['taskspec_hash']
        assert b.record['verifier_id']==b.record['verifier_version']=='deterministic-verifier-v2.1'
        assert b.checkpoint.task.expected and b.checkpoint.task.reference_steps
        assert b.checkpoint.task.split.value=='train'
        assert b.verifier(ROOT).original.__class__.__name__=='DeterministicVerifier'


def test_byte_projection_never_decodes_unselected_records(monkeypatch):
    raw=b'{\n  "tasks": [{"task_id":"train_id","split":"train"},{"task_id":"test_id","secret":"never_decode"}]\n}'
    original=json.loads;decoded=[]
    def guarded(value,*args,**kwargs):
        assert b'never_decode' not in value
        decoded.append(value);return original(value,*args,**kwargs)
    monkeypatch.setattr(json,'loads',guarded)
    rows=selected_json_records(raw,'tasks','task_id',{'train_id'})
    assert set(rows)=={'train_id'} and len(decoded)==1


def test_missing_task_is_not_reconstructed_from_checkpoint_summary():
    with pytest.raises(ValueError,match='MISSING_TASKSPEC_EVIDENCE'):
        selected_json_records(b'{\n  "tasks": []\n}', 'tasks','task_id',{'missing'})


@pytest.mark.parametrize('mutation',['expected','reference_steps'])
def test_task_controls_cannot_be_replaced_or_filled_from_other_task(bindings,tmp_path,mutation):
    b=local_binding(tmp_path,bindings[0]);task=b.checkpoint.task
    if mutation=='expected':b=replace(b,checkpoint=replace(b.checkpoint,task=replace(task,expected={'result':'injected'})))
    else:b=replace(b,checkpoint=replace(b.checkpoint,task=replace(task,reference_steps=bindings[3].checkpoint.task.reference_steps)))
    with pytest.raises(InputContractViolation,match='taskspec_hash_mismatch'):b.validate(ROOT)


@pytest.mark.parametrize('field',['verifier_version','catalog_hash','tool_version','model_version','worker_id'])
def test_binding_record_drift_fails_closed(bindings,tmp_path,field):
    b=local_binding(tmp_path,bindings[0]);b.record[field]='wrong'
    with pytest.raises(InputContractViolation):b.validate(ROOT)


def test_source_hash_mismatch_is_never_repaired(bindings,tmp_path):
    b=local_binding(tmp_path,bindings[0]);path=b.checkpoint.checkpoint_path/'runtime/tool_history.json'
    path.write_text('[]')
    with pytest.raises(InputContractViolation,match='source_checkpoint_hash'):b.validate(ROOT)


def test_rehashing_modified_expected_cannot_forge_original_binding(bindings,tmp_path):
    b=local_binding(tmp_path,bindings[0]);task=replace(b.checkpoint.task,expected={'result':'forged'})
    row=copy.deepcopy(b.record);row['taskspec_hash']=canonical_hash(task_to_dict(task))
    forged=replace(b,checkpoint=replace(b.checkpoint,task=task),record=row,commitment=canonical_hash(row))
    with pytest.raises(InputContractViolation,match='original_serialized_catalog'):forged.validate(ROOT)


def test_illegal_environment_is_censored_without_weakening_original_verifier(bindings,tmp_path):
    b=next(b for b in bindings if b.record['domain']=='calculation_logic')
    env=TaskEnvironment(tmp_path,b.checkpoint.task);env.reset()
    with env.database() as db:db.execute("INSERT INTO orders VALUES ('unregistered','pending',1)");db.commit()
    with pytest.raises(ValueError,match='Environment integrity failure'):
        b.verifier(ROOT).verify(b.checkpoint.task,env,True)
