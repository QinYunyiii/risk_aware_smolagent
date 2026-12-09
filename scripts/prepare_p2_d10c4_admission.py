"""Build/verify C4 offline receipts. No live mode and no production nonce access."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'tests')]


def guard(event,args):
    if event.startswith('socket.'):
        raise RuntimeError('C4 receipt producer forbids sockets/DNS')
    if event=='subprocess.Popen':
        argv=args[1]
        local_git=isinstance(argv,(list,tuple)) and argv[:2] in (['git','rev-parse'],['git','show'],['git','merge-base'])
        validator=(isinstance(argv,(list,tuple)) and len(argv)==2 and Path(argv[0]).name.startswith('python')
                   and Path(argv[1]).resolve()==ROOT/'scripts/validate_p2_d10b_json.py')
        if not (local_git or validator):raise RuntimeError('C4 permits only read-only Git and local JSON Schema subprocesses')


def validate_schema(documents):
    payload=dict(schema=json.loads((ROOT/'schemas/p2_d10c_live_admission_v1.schema.json').read_text()),documents=documents)
    p=subprocess.run(['/usr/bin/python3',str(ROOT/'scripts/validate_p2_d10b_json.py')],input=json.dumps(payload),
        text=True,capture_output=True,check=True)
    return json.loads(p.stdout)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=('build','validate'),default='validate')
    p.add_argument('--code-freeze-commit',required=True)
    p.add_argument('--junit',type=Path,default=ROOT/'runs/phase2_p2_d10c4_offline/d10c4_offline_20261209_001/acceptance_pytest.xml')
    a=p.parse_args()
    from risk_agent_epr.live.proposal import manifest_v2,preflight_plan
    from risk_agent_epr.live.contracts import BASE,MANIFEST,ACCEPTANCE,ROLE,sha,require
    from risk_agent.agent.agent_state_adapter import canonical_hash
    expected=manifest_v2(ROOT,code_freeze_commit=a.code_freeze_commit)
    subprocess.run(['git','merge-base','--is-ancestor',BASE,a.code_freeze_commit],cwd=ROOT,check=True)
    for name,h in expected['dependencies'].items():
        blob=subprocess.check_output(['git','show',a.code_freeze_commit+':'+name],cwd=ROOT)
        require(hashlib.sha256(blob).hexdigest()==h,'frozen_blob_changed:'+name)
    sys.addaudithook(guard)
    if a.mode=='build':
        # Isolated exact Mock transports and explicit placeholder credentials.
        # No inherited user credential is read by the fixture factory.
        import certifi
        os.environ['RISK_AGENT_API_KEY']='offline-c4-receipt-placeholder'
        os.environ['RISK_AGENT_CA_BUNDLE']=certifi.where()
        from test_p2_d10c4_admission import fixture_grant,FakeIdentity,SDKFixture
        from risk_agent.intervention.live_gate_authorization import NonceLedger
        from risk_agent_epr.live.admission import _open
        from risk_agent_epr.live.preflight import SinglePreflight
        from risk_agent_epr.live.runner import SingleTaskRunner
        from risk_agent_d10a.evidence import EvidenceStore
        directory=ROOT/'runs/phase2_p2_d10c4_offline'/('receipt_fixture_'+uuid.uuid4().hex[:12])
        directory.mkdir(parents=True,exist_ok=False,mode=0o700)
        raw=(json.dumps(expected,ensure_ascii=False,indent=2)+'\n').encode()
        grant=fixture_grant(expected,raw)
        parent=_open(root=ROOT,directory=directory/'fixture_parent',manifest=expected,raw_manifest=raw,
            grant=grant,witness=None,offline=True,ledger=NonceLedger(directory/'fixture_nonces.sqlite3'))
        identity=FakeIdentity(parent);preflight=SinglePreflight(parent,directory/'preflight',fixture=identity.fixture())
        proof=preflight(parent.binding);parent.accept_preflight(preflight,proof)
        provider=SDKFixture(parent);runner=SingleTaskRunner(parent,fixture_provider=provider);result=runner.run()
        require(parent.closed and not parent.failed and all(r['y']==1 for r in result['branches']),'mock_pair_failed')
        require(sum(r['cost']['model_requests'] for r in parent.receipts)==len(provider.calls)==parent.session.model_requests,
                'source_or_branch_double_counted')
        require(all('actual' in c for c in parent.quota.receipt()['claims'].values()),'unsettled_mock_phase')
        suites=ET.parse(a.junit).getroot();cases=list(suites.iter('testcase'))
        failures=sum(len(c.findall('failure')) for c in cases);errors=sum(len(c.findall('error')) for c in cases)
        skipped=sum(len(c.findall('skipped')) for c in cases)
        require(cases and not failures and not errors and not skipped,'passing_current_JUnit_required')
        history=EvidenceStore(ROOT).verify_all()
        receipt=dict(schema_version='p2_d10c_live_admission_acceptance_v1',
            status='D10C4_OFFLINE_ADMISSION_PASS_AWAITING_USER_APPROVAL',base_commit=BASE,
            code_freeze_commit=a.code_freeze_commit,manifest_sha256=hashlib.sha256(raw).hexdigest(),
            dependency_hash=canonical_hash(expected['dependencies']),private_evidence_hashes=expected['private_evidence_dependencies'],
            evidence_role=ROLE,real_operations={k:0 for k in ('SSH','GET','TLS','Qwen','Source','Checkpoint','Restore','GPU','training')},
            real_nonce_claimed=False,real_parent_created=False,real_run_created=False,
            tests=dict(total=len(cases),new=sum(c.attrib.get('classname','').endswith('test_p2_d10c4_admission') for c in cases),
                failures=failures,errors=errors,skipped=skipped,junit_sha256=sha(a.junit)),
            mock_pipeline=dict(status=result['status'],phases=[r['phase'] for r in parent.receipts],model_sends=len(provider.calls),
                source_counted_once=True,total_joint_tokens=parent.session.prompt_tokens+parent.session.completion_tokens,
                tool_attempts=sum(r['cost']['tool_attempts'] for r in parent.receipts),
                all_clients_closed=all(c.is_closed for adapter in runner.clients for c in adapter.http_clients),
                source_immutable=all(r['source_unchanged'] for r in result['branches']),dynamic_registered_before_send=True,
                fixture_dynamic_hash_is_not_prospective_hash=True,independent_real_trials=0),
            historical_integrity=history,budget_hash=canonical_hash(expected['budget']),prompt_hashes=expected['prompt_hashes'],
            tool_schema_hash=expected['tool_schema_hash'],candidate_schema_base_hash=expected['candidate_schema_base_hash'],
            research_dataset_eligible=False,known_trust_limitations=[
                'Existing trusted local-account mode; not independent signing and not an OS/Python sandbox',
                'Trusted host must supply the actual new scoped user event; JSON/CLI flags alone cannot grant execution',
                'No real identity/preflight or live model capability has been validated this stage'])
        validate_schema([expected,receipt])
        (ROOT/MANIFEST).write_bytes(raw)
        (ROOT/ACCEPTANCE).write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
        import yaml
        (ROOT/'configs/p2_d10c_production_preflight_plan.yaml').write_text(yaml.safe_dump(preflight_plan(),sort_keys=False))
        (directory/'fixture_result.json').write_text(json.dumps(dict(role=ROLE,status=result['status'],
            phases=parent.receipts),indent=2)+'\n')
    actual=json.loads((ROOT/MANIFEST).read_bytes());receipt=json.loads((ROOT/ACCEPTANCE).read_bytes())
    require(actual==expected,'manifest_not_exact_frozen_candidate')
    require(receipt['manifest_sha256']==sha(ROOT/MANIFEST)
        and receipt['dependency_hash']==canonical_hash(expected['dependencies'])
        and receipt['code_freeze_commit']==a.code_freeze_commit,'acceptance_binding_changed')
    require(not (ROOT/expected['private_output']).exists(),'real_run_must_not_exist')
    print(json.dumps(dict(schema=validate_schema([actual,receipt]),status=receipt['status'],
        manifest_sha256=receipt['manifest_sha256'],test_count=receipt['tests']['total'],real_operations=0)))


if __name__=='__main__':main()
