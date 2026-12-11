"""Reject incomplete or inconsistent offline receipts, including successful engineering with no identity."""
import copy
from collections import Counter
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace as NS
from xml.etree import ElementTree as ET

import pytest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('c5_acceptance_audit',ROOT/'scripts/audit_p2_d10c5_offline.py')
audit=importlib.util.module_from_spec(spec);spec.loader.exec_module(audit)
from test_p2_d10c4_admission import offline


def xml_for(nodes):
    root=ET.Element('testsuites');suite=ET.SubElement(root,'testsuite',tests=str(len(nodes)),failures='0',errors='0',skipped='0')
    for node in nodes:
        classname,name=audit.junit_identity(node)
        ET.SubElement(suite,'testcase',classname=classname,name=name)
    return root


@pytest.mark.parametrize('fault',['success','failure','error','skipped','false_statistics','missing_case','duplicate','wrong_case','total','hash','empty','nested','suite_missing'])
def test_junit_set_counts_and_hash(fault):
    nodes=['tests/test_demo.py::test_first[a]','tests/test_demo.py::test_second'];root=xml_for(nodes);suite=root[0]
    if fault in ('failure','error','skipped'):
        ET.SubElement(suite[0],fault)
        suite.set({'failure':'failures','error':'errors','skipped':'skipped'}[fault],'1')
    elif fault=='false_statistics':ET.SubElement(suite[0],'failure')
    elif fault=='missing_case':suite.remove(suite[0]);suite.set('tests','1')
    elif fault=='duplicate':suite[1].attrib.update(suite[0].attrib)
    elif fault=='wrong_case':suite[1].set('name','other')
    elif fault=='total':suite.set('tests','999')
    elif fault=='empty':root=xml_for([])
    elif fault=='suite_missing':
        for case in list(suite):root.append(case)
        root.remove(suite)
    elif fault=='nested':
        nested=ET.SubElement(suite,'testsuite',tests='1',failures='0',errors='0',skipped='0')
        case=suite[0];suite.remove(case);nested.append(case)
    raw=ET.tostring(root);sha=hashlib.sha256(raw).hexdigest() if fault!='hash' else '0'*64
    if fault in ('success','nested'):
        result=audit.validate_junit(raw,nodes,sha);assert result['tests']==2 and result['failures']==0
    else:
        with pytest.raises(ValueError):audit.validate_junit(raw,nodes,sha)


@pytest.fixture(scope='module')
def scenarios():
    directory=Path(os.environ['C5_MAIN_EVIDENCE'])
    result={}
    for path in directory.glob('*/c5_scenario.json'):
        if not path.parent.is_symlink():result[json.loads(path.read_text())['scenario']]=path
    assert set(result)==set(audit.SCENARIOS)
    return result


@pytest.mark.parametrize('scenario',list(audit.SCENARIOS))
def test_actual_seven_scenario_receipts(scenarios,scenario):
    assert audit.verify_scenario(scenarios[scenario])['scenario']==scenario


@pytest.mark.parametrize('fault',['state','label','request_count','transport','parent_steps','source','checkpoint','final_memory','path_escape','unbound_hash','truncated_usage','boolean_count','step_events','runtime_count'])
def test_rehashed_but_semantically_wrong_scenario_is_rejected(tmp_path,scenarios,fault):
    original=scenarios['truncated' if fault=='truncated_usage' else 'valid']
    target=tmp_path/'copied';shutil.copytree(original.parent,target)
    path=target/'c5_scenario.json';row=json.loads(path.read_text())
    def change(role,operation):
        record=row['artifacts'][role];file=target/record['path'];value=json.loads(file.read_text());operation(value)
        file.write_text(json.dumps(value));record['sha256']=audit.sha(file)
    if fault=='state':change('epr',lambda x:x.update(status='TRUNCATED_OUTPUT'))
    elif fault=='label':row['label']=None
    elif fault=='request_count':row['candidate_requests']=0
    elif fault=='boolean_count':row['candidate_requests']=True
    elif fault=='transport':change('transport',lambda x:x['EPR'].pop())
    elif fault=='parent_steps':change('EPR',lambda x:x['cost'].update(agent_steps=8))
    elif fault=='step_events':change('epr',lambda x:x['budget']['step_events'][1].update(number=999))
    elif fault=='runtime_count':change('runtime',lambda x:x['budget'].update(tool_calls_used=999))
    elif fault=='source':change('source',lambda x:x['cost'].update(model_requests=2))
    elif fault=='checkpoint':change('checkpoint_binding',lambda x:x['six_hashes'].update(agent_state_hash='0'*64))
    elif fault=='final_memory':change('state',lambda x:x['payload']['memory'].update(steps=[s for s in x['payload']['memory']['steps'] if not s.get('is_final_answer')]))
    elif fault=='path_escape':row['artifacts']['epr']['path']='../../outside.json'
    elif fault=='unbound_hash':row['artifacts']['epr']['sha256']='0'*64
    else:change('provider',lambda x:x['provider_usage'].update(completion_tokens=959))
    path.write_text(json.dumps(row))
    with pytest.raises(ValueError):audit.verify_scenario(path)


@pytest.fixture
def synthetic_test_ledger(tmp_path,monkeypatch):
    baseline=audit.read(ROOT/'docs/phase2/audits/p2_d10c5_followup_baseline_tests.json')
    frozen=dict(baseline=audit.BASE,code_hashes={'synthetic':'code'},suites={})
    monkeypatch.setattr(audit,'code_hashes',lambda:{'synthetic':'code'})
    freeze_sha='f'*64
    for name,files in audit.SUITES.items():
        nodes=baseline[name]['nodeids'] if name in baseline else ['tests/test_p2_d10c5_acceptance.py::synthetic']
        frozen['suites'][name]=dict(files=files,count=len(nodes),nodeids=nodes,nodeids_sha256=audit.digest(nodes))
        directory=tmp_path/name;directory.mkdir();raw=ET.tostring(xml_for(nodes));(directory/'junit.xml').write_bytes(raw)
        receipt=dict(suite=name,exit_code=0,freeze_sha256=freeze_sha,code_hashes_sha256=audit.digest(frozen['code_hashes']),
            nodeids_sha256=audit.digest(nodes),junit_sha256=hashlib.sha256(raw).hexdigest(),scenario_sha256={})
        (directory/'test_receipt.json').write_text(json.dumps(receipt))
    expected=[]
    for scenario in audit.SCENARIOS:
        path=tmp_path/'main/pytest'/scenario/'c5_scenario.json';path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'scenario':scenario}));expected.append(path)
    receipt=audit.read(tmp_path/'main/test_receipt.json')
    receipt['scenario_sha256']={p.relative_to(tmp_path/'main').as_posix():audit.sha(p) for p in expected}
    (tmp_path/'main/test_receipt.json').write_text(json.dumps(receipt))
    receipt=audit.read(tmp_path/'new/test_receipt.json');receipt['main_receipt_sha256']=audit.sha(tmp_path/'main/test_receipt.json')
    (tmp_path/'new/test_receipt.json').write_text(json.dumps(receipt))
    monkeypatch.setattr(audit,'verify_scenario',lambda path:audit.read(path))
    return tmp_path,frozen,freeze_sha


@pytest.mark.parametrize('fault',['success','main_exit','provider_hash','new_skip','wrong_count','missing_provider','code','missing_scenario','duplicate_scenario','freeze','baseline_ids'])
def test_separate_suites_must_all_match_frozen_input(synthetic_test_ledger,fault):
    directory,frozen,freeze_sha=synthetic_test_ledger
    def receipt(name,operation):
        p=directory/name/'test_receipt.json';d=audit.read(p);operation(d);p.write_text(json.dumps(d))
    if fault=='main_exit':receipt('main',lambda x:x.update(exit_code=1))
    elif fault=='provider_hash':receipt('provider',lambda x:x.update(junit_sha256='0'*64))
    elif fault=='new_skip':
        p=directory/'new/junit.xml';root=ET.fromstring(p.read_bytes());ET.SubElement(root[0][0],'skipped');root[0].set('skipped','1');p.write_bytes(ET.tostring(root))
        receipt('new',lambda x:x.update(junit_sha256=audit.sha(p)))
    elif fault=='wrong_count':frozen['suites']['main']['count']+=1
    elif fault=='missing_provider':(directory/'provider/test_receipt.json').rename(directory/'provider/missing.json')
    elif fault=='code':frozen['code_hashes']['synthetic']='other'
    elif fault=='freeze':freeze_sha='0'*64
    elif fault=='baseline_ids':
        nodes=frozen['suites']['main']['nodeids'];nodes[0]='tests/other.py::fake';frozen['suites']['main']['nodeids_sha256']=audit.digest(nodes)
    elif fault in ('missing_scenario','duplicate_scenario'):
        p=directory/'main/pytest/valid/c5_scenario.json'
        if fault=='missing_scenario':p.rename(p.with_name('not_a_scenario.json'))
        else:p.write_text(json.dumps({'scenario':'reject'}))
        paths=sorted((directory/'main/pytest').glob('*/c5_scenario.json'))
        receipt('main',lambda x:x.update(scenario_sha256={p.relative_to(directory/'main').as_posix():audit.sha(p) for p in paths}))
        receipt('new',lambda x:x.update(main_receipt_sha256=audit.sha(directory/'main/test_receipt.json')))
    if fault=='success':assert audit.test_evidence(directory,frozen,freeze_sha)['engineering_checks']=='PASS'
    else:
        with pytest.raises((ValueError,OSError)):audit.test_evidence(directory,frozen,freeze_sha)


def test_engineering_success_cannot_override_missing_historical_identity(tmp_path,monkeypatch,capsys):
    frozen=tmp_path/'freeze.json';frozen.write_text('{}')
    monkeypatch.setattr(audit.argparse.ArgumentParser,'parse_args',lambda self:NS(tests=tmp_path,freeze=frozen,bundle=None,profile=None,profile_sha256=None))
    monkeypatch.setattr(audit,'test_evidence',lambda *a:{'engineering_checks':'PASS'})
    audit.main();report=json.loads(capsys.readouterr().out)
    assert report['status']=='BLOCKED' and report['tests']['engineering_checks']=='PASS'
    assert not report['independent_server_attestation']
    assert report['future_live_worker_preflight_required']
    assert report['calibration_scope']=='HISTORICAL_ENVIRONMENT_ONLY'
