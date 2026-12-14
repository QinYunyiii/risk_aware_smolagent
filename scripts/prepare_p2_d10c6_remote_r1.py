"""R1 offline freeze/test/build and one separately approved CPU-only SSH audit."""
from __future__ import annotations
import argparse
import contextlib
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT))
from risk_agent_epr.live.contracts import C6_REMOTE,audited_planner_protocol,require,sha
from risk_agent_epr.live.c6_remote_protocol import digest
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import remote_dependencies,manifest_remote,verify_c6_history,verify_cpu_audit
from risk_agent_epr.live.c6_remote_tests import remote_suites,previous_suites,validate_remote_tests
from run_p2_d10c5_offline_tests import Collection,offline_guard


def write_new(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x') as file:
        json.dump(value,file,ensure_ascii=False,indent=2,allow_nan=False);file.write('\n')


def freeze_tests(output,protocol=C6_REMOTE):
    import pytest
    output.mkdir(parents=True,exist_ok=False)
    frozen = dict(stage=protocol.stage,code_hashes=remote_dependencies(ROOT),suites={})
    previous = previous_suites(ROOT,protocol)
    for name,files in remote_suites(ROOT,protocol).items():
        collection = Collection()
        with (output/(name+'_collection.txt')).open('x') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
            code = pytest.main(['--collect-only','-q',*files],plugins=[collection])
        require(code == 0 and len(set(collection.nodes)) == len(collection.nodes) > 0,'remote_collection_failed:'+name)
        if name in previous:require(collection.nodes == previous[name]['nodeids'],'remote_old_collection_changed')
        frozen['suites'][name] = dict(files=files,nodeids=collection.nodes,count=len(collection.nodes),nodeids_sha256=digest(collection.nodes))
    require(frozen['code_hashes'] == remote_dependencies(ROOT),'remote_code_changed_during_collection')
    write_new(output/'freeze.json',frozen)
    return dict(freeze=str(output/'freeze.json'),sha256=sha(output/'freeze.json'),counts={n:s['count'] for n,s in frozen['suites'].items()})


def run_test(freeze,output,suite,protocol=C6_REMOTE):
    import pytest
    frozen = read(freeze)
    require(frozen['stage'] == protocol.stage and frozen['code_hashes'] == remote_dependencies(ROOT)
            and frozen['suites'][suite]['files'] == remote_suites(ROOT,protocol)[suite], 'remote_test_source_changed')
    output.mkdir(parents=True,exist_ok=False);spec = frozen['suites'][suite]
    main_input = output.parent/'main/test_receipt.json'
    if suite == 'c5_regression':
        require(read(main_input)['exit_code'] == 0,'remote_main_required')
        os.environ['C5_MAIN_EVIDENCE'] = str(output.parent/'main/pytest')
    collection = Collection(spec['nodeids'])
    with (output/'console.txt').open('x') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
        code = pytest.main(['-q','--basetemp='+str(output/'pytest'),'--junitxml='+str(output/'junit.xml'),
                            *spec['files']],plugins=[collection])
    unchanged = frozen['code_hashes'] == remote_dependencies(ROOT)
    paths = [p for p in sorted((output/'pytest').glob('*/c5_scenario.json')) if not p.parent.is_symlink()]
    receipt = dict(suite=suite,exit_code=int(code) if unchanged else 99,freeze_sha256=sha(freeze),
        code_hashes_sha256=digest(frozen['code_hashes']),nodeids_sha256=digest(collection.nodes),junit_sha256=sha(output/'junit.xml'),
        scenario_sha256={p.relative_to(output).as_posix():sha(p) for p in paths},real_network_operations=0,
        production_nonce_claims=0,synthetic_fixture_only=True)
    if suite == 'c5_regression':receipt['main_receipt_sha256'] = sha(main_input)
    write_new(output/'test_receipt.json',receipt)
    print(json.dumps(dict(suite=suite,exit_code=receipt['exit_code'],tests=len(collection.nodes))))
    raise SystemExit(receipt['exit_code'])


def cpu_audit(freeze,tests,approval_reference):
    validate_remote_tests(ROOT,tests,freeze);verify_c6_history(ROOT)
    require(approval_reference == 'USER_APPROVED_REMOTE_R1_CPU_AUDIT_20261212','remote_new_CPU_approval_required')
    from risk_agent_epr.live.c6_remote_meter import RemoteMeterLease
    from risk_agent_epr.live.c6_remote_spec import remote_spec,calibration_jobs
    from risk_agent_epr.integration.recorder import CandidateAuditFailure
    base = ROOT/'runs/phase2_p2_d10c6_remote_r1_CPU'
    base.mkdir(parents=True,exist_ok=True)
    claim = base/'approved_20261212_consumed.json'
    audit_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ_')+uuid.uuid4().hex[:8]
    write_new(claim,dict(approval_reference=approval_reference,actual_SSH_attempts=1,audit_id=audit_id,
        authorized_SSH_max=1,automatic_reconnect=0,production_nonce=False))
    directory = base/audit_id;directory.mkdir(mode=0o700)
    failure = CandidateAuditFailure();lease = None;spec = remote_spec(ROOT)
    receipt = dict(schema='p2_d10c6_remote_r1_CPU_audit_v1',status='BLOCKED',spec=spec,approval_reference=approval_reference,
        real_SSH_connections=1,HTTP_requests=0,model_calls=0,production_nonce_claims=0,real_runs_created=0,
        source_HEAD=__import__('subprocess').check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
        artifacts_root=claim.relative_to(ROOT).as_posix(),independent_server_attestation=False,research_dataset_eligible=False)
    started = time.monotonic()
    try:
        lease = RemoteMeterLease(root=ROOT,directory=directory/'channel',spec=spec,mode='AUDIT',remaining=lambda:150-(time.monotonic()-started))
        lease.start().calibrate(calibration_jobs(ROOT))
        receipt['status'] = 'REMOTE_CPU_RENDERER_PASS'
    except BaseException as exc:
        failure.set_primary(exc,'CPU_audit')
        raise
    finally:
        if lease is not None:
            failure.attempt('CPU_channel.close',lease.close)
            receipt['channel'] = failure.attempt('CPU_channel.receipt',lease.receipt)
        if failure.original is not None or failure.audit_errors:
            receipt['status'] = 'BLOCKED'
        receipt.update(primary_exception=failure.primary,secondary_errors=failure.audit_errors,
            elapsed_seconds=time.monotonic()-started,
            real_SSH_connections=int(lease is not None and lease.hello is not None),
            artifacts={p.relative_to(ROOT).as_posix():dict(sha256=sha(p),size_bytes=p.stat().st_size)
                for p in sorted(directory.rglob('*')) if p.is_file()})
        receipt['artifacts'][claim.relative_to(ROOT).as_posix()] = dict(sha256=sha(claim),size_bytes=claim.stat().st_size)
        failure.attempt('persist:CPU_audit_receipt',lambda:write_new(directory/'cpu_audit.json',receipt))
        failure.raise_if_failed()
    binding = dict(path=(directory/'cpu_audit.json').relative_to(ROOT).as_posix(),sha256=sha(directory/'cpu_audit.json'))
    verify_cpu_audit(ROOT,binding)
    return dict(status=receipt['status'],binding=binding,calibrations=17,production_nonce_claims=0,real_gate_authorized=False)


def build(freeze,tests,commit,cpu_receipt,protocol=C6_REMOTE):
    from risk_agent_epr.live.c6_remote_proposal import verify_remote_freeze
    evidence = validate_remote_tests(ROOT,tests,freeze,protocol=protocol)
    binding = dict(path=cpu_receipt.relative_to(ROOT).as_posix(),sha256=sha(cpu_receipt))
    verify_cpu_audit(ROOT,binding)
    run_id = 'p2_'+protocol.namespace+'_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ_')+uuid.uuid4().hex[:8]
    from risk_agent_epr.live.pilot_delegation import for_registration
    manifest = manifest_remote(ROOT,code_freeze_commit=commit,run_id=run_id,renderer_audit=binding,protocol=protocol,
                               delegation_sha256=for_registration(ROOT, protocol))
    verify_remote_freeze(ROOT,manifest,protocol=protocol)
    write_new(ROOT/protocol.manifest,manifest)
    acceptance = dict(schema='p2_'+protocol.namespace+'_acceptance_v1',status=protocol.acceptance_status,
        manifest_sha256=sha(ROOT/protocol.manifest),code_freeze_commit=commit,
        dependencies_hash=digest(manifest['dependencies']),renderer_audit=binding,tests=evidence,
        offline_evidence=dict(directory=tests.relative_to(ROOT).as_posix(),freeze=freeze.relative_to(ROOT).as_posix(),
                              validation_hash=digest(evidence)),provenance=verify_c6_history(ROOT,protocol=protocol),
        real_gate_authorized=False,production_nonce_claims=0,research_dataset_eligible=False)
    write_new(ROOT/protocol.acceptance,acceptance)
    return acceptance


def main(protocol=C6_REMOTE):
    parser = argparse.ArgumentParser(description=protocol.stage+' offline preparation' if audited_planner_protocol(protocol) else __doc__)
    modes = ['freeze','test','validate','build']
    if protocol is C6_REMOTE:
        modes.append('cpu-audit')
        parser.add_argument('--approval-reference')
    parser.add_argument('mode',choices=modes)
    for option in ('output','freeze','tests','cpu-receipt'):parser.add_argument('--'+option,type=Path)
    parser.add_argument('--suite',choices=tuple(remote_suites(ROOT,protocol)))
    parser.add_argument('--code-freeze-commit')
    args = parser.parse_args()
    if args.mode != 'cpu-audit':sys.addaudithook(offline_guard)
    if args.mode == 'freeze':result = freeze_tests(args.output.resolve(),protocol)
    elif args.mode == 'test':run_test(args.freeze.resolve(),args.output.resolve(),args.suite,protocol)
    elif args.mode == 'validate':result = validate_remote_tests(ROOT,args.tests.resolve(),args.freeze.resolve(),protocol=protocol)
    elif args.mode == 'cpu-audit':result = cpu_audit(args.freeze.resolve(),args.tests.resolve(),args.approval_reference)
    else:result = build(args.freeze.resolve(),args.tests.resolve(),args.code_freeze_commit,args.cpu_receipt.resolve(),protocol)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == '__main__':main()
