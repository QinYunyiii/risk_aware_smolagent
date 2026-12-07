from pathlib import Path
from dataclasses import replace
from copy import deepcopy
import json
import pytest
from smolagents.default_tools import FinalAnswerTool
from smolagents.models import get_tool_json_schema
from types import SimpleNamespace
from risk_agent.collection.answer_contracts import AnswerContracts,PublicAnswerTask,BoundAnswerContract,validate_answer
from risk_agent.collection.final_answer_contract import ContractFinalAnswerTool,typed_wire_tools,prompt_templates
from risk_agent.collection.saved_expansion_cases import load_saved_cases
ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(scope='module')
def cases():return load_saved_cases(ROOT)

@pytest.mark.parametrize('template_id',list(json.loads((ROOT/'configs/answer_contracts_v1.json').read_text())['templates']))
def test_24_template_contracts_have_public_evidence(template_id,cases):
    r=AnswerContracts(ROOT);entry=r.templates[template_id]
    assert entry['public_evidence']['task_prompt']
    members=[c for c in cases if c.task.template_id==template_id]
    assert len(members)==2
    for c in members:
        p=PublicAnswerTask.from_document(json.loads((ROOT/c.source_path).read_text()));bound=r.bind(p)
        assert validate_answer(c.task.expected['result'],bound.schema).valid
        assert bound.schema['type']=='object'  # Observed catalog, not a resolver default.

@pytest.mark.parametrize('slot',range(48))
def test_private_evaluator_fault_and_reference_do_not_affect_public_contract(slot,cases):
    c=cases[slot];r=AnswerContracts(ROOT);d=json.loads((ROOT/c.source_path).read_text())
    first=PublicAnswerTask.from_document(d);expected=r.bind(first)
    d.update(expected={'result':'DO_NOT_USE_HIDDEN_ANSWER'},reference_steps=[{'tool':'secret','arguments':{}}],fault={'hidden':True})
    second=PublicAnswerTask.from_document(d)
    assert first==second and expected==r.bind(second)
    assert prompt_templates(expected)==prompt_templates(r.bind(second))
    assert typed_wire_tools([ContractFinalAnswerTool(expected)],expected)==typed_wire_tools([ContractFinalAnswerTool(r.bind(second))],r.bind(second))

@pytest.mark.parametrize('value,valid',[( {'x':2},True),('{"x":2}',False),({},False),({'x':2,'extra':3},False),({'x':'2'},False),({'x':True},False),({'x':None},False),({'x':float('nan')},False)])
def test_strict_shape_negatives(value,valid):
    schema={'type':'object','properties':{'x':{'type':'integer'}},'required':['x'],'additionalProperties':False}
    assert validate_answer(value,schema).valid is valid

@pytest.mark.parametrize('kind,value',[('string','native'),('array',[1,2]),('boolean',True),('integer',2),('number',2.5),('null',None)])
def test_native_root_types_are_template_bound_not_forced_object(kind,value):
    schema={'type':kind,**({'items':{'type':'integer'}} if kind=='array' else {})}
    contract=BoundAnswerContract(PublicAnswerTask('fixture','fixture','fixture','public fixture'),json.dumps(schema),'a'*64)
    assert validate_answer(value,schema).valid
    tool=ContractFinalAnswerTool(contract);wire=typed_wire_tools([tool],contract)
    assert wire[0]['function']['parameters']['properties']['answer']['type']==kind
    assert tool.forward(value) is value

@pytest.mark.parametrize('schema,value,valid',[
 ({'type':'object','properties':{},'required':[],'additionalProperties':{'type':'number'}},{'public_group':2.5},True),
 ({'type':'object','properties':{},'required':[],'additionalProperties':{'type':'number'}},{'unseen_group':'2'},False),
 ({'type':'object','properties':{},'required':[],'additionalProperties':{'type':'string'}},{'new_record':'docs/new.txt'},True),
 ({'type':'object','properties':{},'required':[],'additionalProperties':{'type':'string'}},{'new_record':2},False),
 ({'type':'array','items':{'type':'integer'}},[1,'2'],False),
 ({'type':['string','null']},None,True),
 ({'type':'string'},None,False),
])
def test_dynamic_keys_arrays_and_nullable_contracts(schema,value,valid):
    assert validate_answer(value,schema).valid is valid
    contract=BoundAnswerContract(PublicAnswerTask('fixture','fixture','fixture','public fixture'),json.dumps(schema),'a'*64)
    actual=typed_wire_tools([ContractFinalAnswerTool(contract)],contract)[0]['function']['parameters']['properties']['answer']
    assert {k:v for k,v in actual.items() if k!='description'}==schema


def test_other_tools_and_global_sdk_unchanged(cases):
    r=AnswerContracts(ROOT);c=cases[0];p=PublicAnswerTask.from_document(json.loads((ROOT/c.source_path).read_text()));b=r.bind(p)
    other=SimpleNamespace(name='read_csv',description='public',inputs={'path':{'type':'string','description':'path'}})
    assert typed_wire_tools([other,ContractFinalAnswerTool(b)],b)[0]==get_tool_json_schema(other)
    assert get_tool_json_schema(FinalAnswerTool())['function']['parameters']['properties']['answer']['type']=='string'
    prompts=prompt_templates(b)
    assert 'insert your final answer here' not in prompts['system_prompt']
    assert 'The observation will always be a string' in prompts['system_prompt']


def test_unsupported_schema_keywords_fail_closed():
    with pytest.raises(ValueError):validate_answer({}, {'type':'object','x-unknown':True})


def test_public_task_template_binding_is_enforced(cases):
    c=cases[0];p=PublicAnswerTask.from_document(json.loads((ROOT/c.source_path).read_text()))
    with pytest.raises(ValueError,match='binding'):
        AnswerContracts(ROOT).bind(replace(p,template_id='iexp_logic_two_conversion_reconcile'))


def test_schema_wrong_value_is_separate_from_original_verifier(cases,tmp_path):
    from risk_agent.benchmark import TaskEnvironment
    from risk_agent.benchmark.intervention_expansion_verifier import ExpansionVerifier
    c=cases[0];p=PublicAnswerTask.from_document(json.loads((ROOT/c.source_path).read_text()));s=AnswerContracts(ROOT).bind(p).schema
    answer={'unrequested_group':999}
    assert validate_answer(answer,s).valid
    env=TaskEnvironment(tmp_path,c.task);env.reset()
    assert not ExpansionVerifier().verify(c.task,env,answer).passed
