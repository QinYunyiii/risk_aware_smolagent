from pathlib import Path
import copy
import pytest

from risk_agent.benchmark.intervention_expansion_generator import render_cases,case_hashes
from risk_agent.benchmark.intervention_expansion_validation import reference_fixture,fault_fixture

ROOT=Path(__file__).resolve().parents[1]
CASES=render_cases(ROOT)


def test_candidate_envelope_does_not_change_legacy_role_or_activate_collection():
    assert len(CASES)==48 and len({c.task.template_id for c in CASES})==24
    assert len({c.task.seed for c in CASES})==48
    for c in CASES:
        assert c.evidence_role=='offline_fixture_not_formal'
        assert not c.formal_experiment and not c.research_dataset_eligible
        assert c.task.dataset_role=='day7_catalog' and c.task.split.value=='train'
        assert len(case_hashes(c))==6


@pytest.mark.parametrize('case',CASES,ids=lambda c:c.task.task_id)
def test_expansion_real_environment_and_independent_reference(case,tmp_path):
    result=reference_fixture(case,tmp_path)
    assert result['passed'],result['checks']
    assert result['tool_calls']>=2
    assert case.task.prompt and case.task.expected['expansion_state']


@pytest.mark.parametrize('case',CASES,ids=lambda c:c.task.task_id)
def test_real_fault_adapter_semantics(case,tmp_path):
    result=fault_fixture(case,tmp_path)
    assert result['passed'],result
    if case.fault_case['fault_type']=='F6_PARTIAL_FAILURE':
        assert result['physical_commit_truth'] in ('COMMITTED','NOT_COMMITTED')
        if case.fault_case['parameters']['commit_status']=='unknown':
            assert result['audit_subtype']=='ack_unknown_after_commit'
            assert result['physical_commit_truth']=='COMMITTED' and result['commit_evidence_knowledge']=='UNKNOWN'


def test_rendering_is_deterministic_and_nested_cases_are_independent():
    again=render_cases(ROOT)
    assert [case_hashes(c) for c in again]==[case_hashes(c) for c in CASES]
    mutated=copy.deepcopy(again[0]);mutated.slot['split']='test'
    assert CASES[0].slot['split']=='train'
