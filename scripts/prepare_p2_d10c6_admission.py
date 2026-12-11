"""Freeze/test/build/validate C6 locally. No live gate, nonce, SSH or HTTP."""
from __future__ import annotations

import argparse
import contextlib
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
sys.path.insert(0,str(ROOT))
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent_epr.live.contracts import C6,require,sha
from risk_agent_epr.live.c6_proposal import c6_dependencies,manifest_c6,verify_c5
from risk_agent_epr.live.c6_offline import suites,read,validate_test_evidence
from run_p2_d10c5_offline_tests import offline_guard,Collection


def write_new(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x') as file:
        json.dump(value,file,indent=2,ensure_ascii=False,allow_nan=False);file.write('\n')


def freeze_tests(output):
    import pytest
    output.mkdir(parents=True,exist_ok=False)
    frozen = dict(stage=C6.stage,code_hashes=c6_dependencies(ROOT),suites={})
    historical = read(ROOT/'docs/phase2/audits/p2_d10c5_final_20261211_test_freeze.json')
    for name,files in suites(ROOT).items():
        plugin = Collection()
        with (output/(name+'_collection.txt')).open('x') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
            code = pytest.main(['--collect-only','-q',*files],plugins=[plugin])
        require(code == 0 and len(set(plugin.nodes)) == len(plugin.nodes) > 0,'C6_collection_failed:'+name)
        if name != 'c6_new':
            require(plugin.nodes == historical['suites']['new' if name == 'c5_regression' else name]['nodeids'],
                    'C6_preserved_collection_changed:'+name)
        frozen['suites'][name] = dict(files=files,count=len(plugin.nodes),nodeids=plugin.nodes,
                                      nodeids_sha256=canonical_hash(plugin.nodes))
    require(frozen['code_hashes'] == c6_dependencies(ROOT),'C6_source_changed_during_freeze')
    write_new(output/'freeze.json',frozen)
    return dict(freeze=str(output/'freeze.json'),sha256=sha(output/'freeze.json'),
                counts={k:v['count'] for k,v in frozen['suites'].items()})


def run_suite(freeze,output,name):
    import pytest
    frozen = read(freeze)
    require(frozen['code_hashes'] == c6_dependencies(ROOT),'C6_source_changed_after_freeze')
    output.mkdir(parents=True,exist_ok=False)
    main = output.parent/'main/test_receipt.json'
    if name == 'c5_regression':
        require(read(main)['exit_code'] == 0,'C6_main_required_before_regression')
        os.environ['C5_MAIN_EVIDENCE'] = str(output.parent/'main/pytest')
    spec = frozen['suites'][name];plugin = Collection(spec['nodeids'])
    with (output/'console.txt').open('x') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
        code = pytest.main(['-q','--basetemp='+str(output/'pytest'),'--junitxml='+str(output/'junit.xml'),
                            *spec['files']],plugins=[plugin])
    unchanged = frozen['code_hashes'] == c6_dependencies(ROOT)
    paths = [p for p in sorted((output/'pytest').glob('*/c5_scenario.json')) if not p.parent.is_symlink()]
    receipt = dict(suite=name,exit_code=int(code) if unchanged else 99,freeze_sha256=sha(freeze),
        code_hashes_sha256=canonical_hash(frozen['code_hashes']),nodeids_sha256=canonical_hash(plugin.nodes),
        junit_sha256=sha(output/'junit.xml'),scenario_sha256={p.relative_to(output).as_posix():sha(p) for p in paths},
        real_network_operations=0,production_nonce_claims=0,synthetic_fixture_only=True)
    if name == 'c5_regression':
        receipt['main_receipt_sha256'] = sha(main)
    write_new(output/'test_receipt.json',receipt)
    print(json.dumps(dict(suite=name,exit_code=receipt['exit_code'],tests=len(plugin.nodes))))
    raise SystemExit(receipt['exit_code'])


def build(freeze,tests,commit,renderer_scope):
    from risk_agent_epr.live.c6_validation import verify_freeze_blobs
    evidence = validate_test_evidence(ROOT,tests,freeze)
    provenance = verify_c5(ROOT)
    binding = None
    if renderer_scope is not None:
        from risk_agent_epr.live.c6_renderer import context_from_scope,load_local_meter
        binding = context_from_scope(ROOT,renderer_scope)
        load_local_meter(ROOT,binding)
    run_id = 'p2_d10c6_single_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ_')+uuid.uuid4().hex[:8]
    proposal = manifest_c6(ROOT,code_freeze_commit=commit,run_id=run_id,context_identity=binding)
    verify_freeze_blobs(ROOT,proposal)
    # Keep the ready paths vacant while a renderer is pending. A later approved
    # preparation can produce ready artifacts without overwriting this record.
    manifest_path = ROOT/(C6.manifest if binding is not None else C6.manifest.removesuffix('.json')+'.pending.json')
    acceptance_path = ROOT/(C6.acceptance if binding is not None else C6.acceptance.removesuffix('.json')+'.pending.json')
    write_new(manifest_path,proposal)
    acceptance = dict(schema='p2_d10c6_live_admission_acceptance_v1',
        status=C6.acceptance_status if binding is not None else 'C6_OFFLINE_COMPATIBILITY_PASS_RENDERER_PENDING',
        manifest_sha256=sha(manifest_path),manifest_path=manifest_path.relative_to(ROOT).as_posix(),
        dependencies_hash=canonical_hash(proposal['dependencies']),
        code_freeze_commit=commit,provenance=provenance,tests=evidence,
        offline_evidence=dict(directory=str(tests.relative_to(ROOT)),freeze=str(freeze.relative_to(ROOT)),
                              validation_hash=canonical_hash(evidence)),
        live_operations_performed=0,production_nonce_claims=0,real_runs_created=0,
        reasons=[] if binding is not None else ['local_dynamic_renderer_not_prepared'],
        research_dataset_eligible=False,independent_server_attestation=False,
        separate_real_gate_review_required=True)
    write_new(acceptance_path,acceptance)
    return acceptance


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('freeze','test','build','validate'))
    parser.add_argument('--output',type=Path)
    parser.add_argument('--freeze',type=Path)
    parser.add_argument('--tests',type=Path)
    parser.add_argument('--suite',choices=('main','provider','c5_regression','c6_new'))
    parser.add_argument('--code-freeze-commit')
    parser.add_argument('--renderer-scope',type=Path)
    args = parser.parse_args();sys.addaudithook(offline_guard)
    if args.mode == 'freeze':
        require(args.output is not None,'C6_output_required');result = freeze_tests(args.output.resolve())
    elif args.mode == 'test':
        require(args.freeze is not None and args.output is not None and args.suite is not None,'C6_test_arguments')
        run_suite(args.freeze.resolve(),args.output.resolve(),args.suite)
    elif args.mode == 'build':
        require(args.freeze is not None and args.tests is not None and args.code_freeze_commit is not None,'C6_build_arguments')
        result = build(args.freeze.resolve(),args.tests.resolve(),args.code_freeze_commit,args.renderer_scope)
    else:
        require(args.freeze is not None and args.tests is not None,'C6_evidence_required')
        result = validate_test_evidence(ROOT,args.tests.resolve(),args.freeze.resolve())
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
