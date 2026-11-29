from pathlib import Path
import pytest
from risk_agent.benchmark.intervention_expansion_generator import render_cases
from risk_agent.benchmark.intervention_expansion_validation import verifier_fixture
from risk_agent.benchmark.intervention_expansion_verifier import strict_json_equal

CASES=render_cases(Path(__file__).resolve().parents[1])


@pytest.mark.parametrize('case',CASES,ids=lambda c:c.task.task_id)
def test_verifier_positive_wrong_missing_boundary_and_unauthorized_state(case,tmp_path):
    result=verifier_fixture(case,tmp_path)
    assert result['passed'],result
    assert len(result['checks'])==6


@pytest.mark.parametrize('a,e',[(True,1),(1,True),(float('nan'),1),({'x':1,'extra':2},{'x':1}),([],{}),(None,{})])
def test_typed_result_rejects_boolean_numeric_coercion_and_invalid_boundaries(a,e):
    assert not strict_json_equal(a,e)
