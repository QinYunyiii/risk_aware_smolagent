"""Public provenance checks: no expected answers, real clients or processes."""
import ast
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import build_p2_d7_public_contracts as builder
from scripts import audit_p2_d7_answers as audit
from risk_agent.collection.answer_contracts import PublicAnswerTask

ROOT=Path(__file__).resolve().parents[1]
REGISTRY=ROOT/'configs/answer_contracts_v1.json'
TEMPLATES=json.loads(REGISTRY.read_text())['templates']
SOURCES={
 'data':('data_analysis','data_analysis_tools.py','DataAnalysisTools'),
 'file':('file_retrieval','file_retrieval_tools.py','FileRetrievalTools'),
 'logic':('calculation_logic','logic_tools.py','LogicTools'),
 'api':('api_workflow','api_workflow_tools.py','APIWorkflowTools'),
}


@pytest.mark.parametrize('template',sorted(TEMPLATES))
def test_each_template_references_its_real_domain_methods_and_return_types(template):
    entry=TEMPLATES[template]['public_evidence']
    prefix=template.removeprefix('iexp_').split('_')[0]
    domain,filename,class_name=SOURCES[prefix]
    assert entry['domain']==domain
    refs=entry['tool_sources']
    assert refs and len({r['function'] for r in refs})==len(refs)
    for other in SOURCES.values():
        if other[1]!=filename:assert other[1] not in entry['tool_shape_evidence']
    path=ROOT/'src/risk_agent/tools'/filename
    source=path.read_bytes()
    cls=next(n for n in ast.parse(source).body if isinstance(n,ast.ClassDef) and n.name==class_name)
    methods={n.name:n for n in cls.body if isinstance(n,ast.FunctionDef)}
    for ref in refs:
        assert ref['path']==path.relative_to(ROOT).as_posix() and ref['class']==class_name
        method=methods[ref['function']]
        assert ref['return_annotation']==ast.unparse(method.returns)
        assert ref['source_sha256']==hashlib.sha256(source).hexdigest()
        assert (ref['line_start'],ref['line_end'])==(method.lineno,method.end_lineno)
        assert f"{class_name}.{ref['function']} -> {ref['return_annotation']}" in entry['tool_shape_evidence']
    assert builder.tool_evidence(ROOT,template.removeprefix('iexp_'),domain)=={
        k:entry[k] for k in ('tool_shape_evidence','tool_sources','domain')}


def test_template_specific_paths_and_return_semantics():
    def names(short):return {r['function'] for r in TEMPLATES['iexp_'+short]['public_evidence']['tool_sources']}
    assert names('data_twostage_threshold_total')=={'read_csv','filter_data','filter_records','aggregate_records'}
    assert names('file_reference_chain_endpoints')=={'read_file'}
    assert names('logic_scaled_piecewise_chain')=={'calculator'}
    assert names('logic_equivalent_expression_reconcile')=={'calculator','validate_result'}
    assert names('api_order_dependency_readback')=={'query_inventory','get_order'}
    assert names('api_dispatch_ack_readback')=={'get_order','update_order'}
    assert 'idempotent_replay' in TEMPLATES['iexp_api_dispatch_ack_readback']['public_evidence']['tool_shape_evidence']


def test_cross_domain_template_evidence_is_rejected():
    with pytest.raises(ValueError,match='domain_mismatch'):
        builder.tool_evidence(ROOT,'data_crossledger_balance','api_workflow')


def public_only_tasks():
    # This projection has no expected, reference steps or fault interface.
    doc=json.loads(REGISTRY.read_text())
    return [PublicAnswerTask(task,template,TEMPLATES[template]['public_evidence']['domain'],
                TEMPLATES[template]['public_evidence']['task_prompt'],('origin','terminal'))
            for task,template in doc['task_bindings'].items()]


def test_builder_needs_only_public_tasks_and_preserves_all_24_schemas(monkeypatch):
    monkeypatch.setattr(builder,'load_public_tasks',lambda root:public_only_tasks())
    built=builder.build(ROOT)
    for name,entry in TEMPLATES.items():
        assert built['templates'][name]['schema']==entry['schema']
        assert built['templates'][name]['public_evidence']==entry['public_evidence']


def test_refresh_rejects_schema_changes_before_writing(tmp_path,monkeypatch):
    target=tmp_path/builder.REGISTRY;target.parent.mkdir()
    original=json.loads(REGISTRY.read_text());target.write_text(json.dumps(original))
    changed=deepcopy(original);changed['templates']['iexp_data_crossledger_balance']['schema']={'type':'string'}
    monkeypatch.setattr(builder,'build',lambda root:changed)
    before=target.read_bytes()
    with pytest.raises(ValueError,match='must_not_change_schema'):
        builder.write_registry(tmp_path,refresh_provenance=True)
    assert target.read_bytes()==before


def test_inventory_refresh_does_not_reread_historical_results(tmp_path,monkeypatch):
    # Only public documents and the existing derived inventory/taxonomy are available.
    root=tmp_path;paths=['configs/answer_contracts_v1.json',
        'docs/phase2/audits/p2_d7_answer_contract_inventory.json',
        'docs/phase2/audits/p2_d7_failure_taxonomy.json']
    for name in paths:
        target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((ROOT/name).read_bytes())
    # Preserve actual public prompts from both instances; no evaluator access.
    tasks=builder.load_public_tasks(ROOT)
    monkeypatch.setattr(builder,'load_public_tasks',lambda root:tasks)
    def forbidden(*args,**kwargs):raise AssertionError('no historical audit or expected access')
    monkeypatch.setattr(audit,'audit',forbidden)
    monkeypatch.setattr(audit,'load_saved_cases',forbidden)
    inv,tax=audit.refresh_public_provenance(root)
    assert len(inv['task_contracts'])==48
    assert inv['provenance_revision']['schema_changes']==0
    assert inv['provenance_revision']['expected_used_to_supplement_public_evidence'] is False
    assert tax['historical_labels_changed'] is False


@pytest.mark.parametrize('status', ['OWNED_PROXY_EXITED','OWNED_PROXY_TERMINATED','PID_REUSED_NO_ACTION'])
def test_disclosed_windows_proxy_cleanup_is_local_and_pid_start_guarded(monkeypatch,status):
    import risk_agent.intervention.standing_preflight as preflight
    calls=[]
    def fake(command,**kwargs):
        calls.append((command,kwargs));return SimpleNamespace(returncode=0,stdout=status.encode())
    monkeypatch.setattr(preflight.subprocess,'run',fake)
    r=preflight.StandingPreflight._release_proxy(b'RISK_WINDOWS_TCP_PROXY pid=12345 start=2026-12-07T01:02:03.0000000Z')
    command,kwargs=calls[0]
    assert len(calls)==1 and command[0].endswith('/powershell.exe')
    script=command[-1]
    assert 'Get-Process -Id 12345' in script
    assert "if ($s -eq '2026-12-07T01:02:03.0000000Z') { Stop-Process -Id 12345" in script
    assert "else { [Console]::WriteLine('PID_REUSED_NO_ACTION') }" in script
    assert kwargs['timeout']==15 and r['local_only'] and not r['other_processes_touched']
