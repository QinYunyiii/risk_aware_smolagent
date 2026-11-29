import copy
import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from risk_agent.intervention.checkpoint_admission_audit import (
    PublicPilotState, audit_checkpoint, freeze_pilot, select_pilot)
from risk_agent.agent.agent_state_adapter import canonical_hash
from model_backed_helpers import ROOT, source


def states():
    return [PublicPilotState(f'cp_{d}_{i}', 'source', 'a'*64, d, 'train',
        'TIMEOUT' if i==0 else 'NONE','read_file',9,48000,890.,True,True,i==0)
        for d in ('api_workflow','calculation_logic','data_analysis','file_retrieval') for i in range(5)]


def test_frozen_selector_is_deterministic_label_free_and_balanced():
    pool=states(); selected=select_pilot(pool)
    assert len(selected)==12 and selected==select_pilot(list(reversed(pool)))
    assert {s.domain:sum(x.domain==s.domain for x in selected) for s in selected}=={
        d:3 for d in ('api_workflow','calculation_logic','data_analysis','file_retrieval')}
    assert sum(s.public_retry_applicable for s in selected)==4
    assert all('outcome' not in field and 'fault' not in field and 'label' not in field
               for field in PublicPilotState.__dataclass_fields__)


def test_selector_rejects_untyped_or_label_carrying_rows_and_insufficient_pool():
    with pytest.raises(ValueError):select_pilot([{'y_continue':1}])
    with pytest.raises(ValueError,match='Insufficient'):select_pilot(states()[:5])
    pool=[replace(s,split='test') for s in states()]
    with pytest.raises(ValueError,match='Insufficient'):select_pilot(pool)


def test_safety_veto_does_not_change_selection_or_become_y_zero():
    pool=states();rows=[]
    for s in pool:
        rows.append({'checkpoint_id':s.checkpoint_id,'source_run_id':s.source_run_id,
            'actions':{'CONTINUE':{'status':'APPLICABLE'},'REPLAN':{'status':'APPLICABLE'},
                      'RETRY':{'status':'SAFETY_VETO' if s.public_retry_applicable else 'NOT_APPLICABLE'}}})
    result=freeze_pilot(pool,rows)
    assert result['candidate_count']==12 and result['action_applicable_counts']=={'CONTINUE':12,'REPLAN':12}
    assert all(r['pilot_reserved'] and not r['formal_experiment'] and not r['real_execution_authorized'] for r in result['records'])
    digest=result.pop('manifest_payload_sha256');assert canonical_hash(result)==digest


def test_actual_manager_restore_and_input_contract_without_any_model_request(tmp_path):
    cp,case=source(tmp_path)
    # Synthetic source is accurately marked for this test, never counted as real.
    row,public=audit_checkpoint(source=cp.checkpoint_path,output=tmp_path/'audit',
        replan_prompt=yaml.safe_load((ROOT/'configs/formal_intervention_expansion_v1.yaml').read_text())['actions']['REPLAN']['intervention_prompt'],
        provenance_verified=True,source_run_id='unit_fixture',formal_train=False)
    # This fixture uses the independent expansion verifier; admission to old-Train
    # evaluator semantics must be rejected, even though restore itself is sound.
    assert row['agent_restore'] and row['six_hashes_verified'],row
    assert row['eligibility']=='INCOMPATIBLE' and row['rejection_reason']=='verifier_or_history_contract_mismatch'
    assert row['source_unchanged'] and public is None


def test_missing_provenance_never_counts_as_verified(tmp_path):
    cp,case=source(tmp_path)
    row,state=audit_checkpoint(source=cp.checkpoint_path,output=tmp_path/'audit',
        replan_prompt='unused',provenance_verified=False,source_run_id='unit_fixture',formal_train=False)
    assert row['eligibility']=='MISSING_EVIDENCE' and not row['agent_restore'] and state is None
    assert row['source_unchanged']


def test_tampered_artifact_rejected_not_repaired(tmp_path):
    cp,case=source(tmp_path)
    import shutil
    damaged=tmp_path/'negative_fixture'/cp.checkpoint_id
    shutil.copytree(cp.checkpoint_path,damaged)
    (damaged/'runtime/tool_history.json').write_text('[]')
    row,state=audit_checkpoint(source=damaged,output=tmp_path/'audit',replan_prompt='unused',
        provenance_verified=True,source_run_id='unit_fixture',formal_train=False)
    assert row['eligibility']=='INCOMPATIBLE' and not row['six_hashes_verified'] and state is None
    assert row['source_unchanged']  # The deliberately damaged input is never repaired in place.
