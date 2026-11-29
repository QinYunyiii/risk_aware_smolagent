#!/usr/bin/env python3
"""Local-only Day 3 Stage A; no model/client/collector entry point."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--review-train-definitions',action='store_true')
    args=parser.parse_args();root=Path(__file__).resolve().parents[1];output=args.output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    blocked=[]
    def guard(event,values):
        if event in ('socket.connect','socket.getaddrinfo','socket.sendto','socket.bind'):
            blocked.append({'event':event,'blocked':True});raise RuntimeError('Stage A offline: networking denied')
        if event=='subprocess.Popen':raise RuntimeError('Stage A child processes denied')
    sys.addaudithook(guard)
    from risk_agent.benchmark.intervention_expansion_generator import render_cases,case_hashes
    from risk_agent.benchmark.intervention_expansion_validation import verifier_fixture,fault_fixture
    from risk_agent.benchmark.task_generator import task_to_dict
    cases=render_cases(root);rows=[]
    for case in cases:
        directory=output/case.task.task_id;directory.mkdir()
        with (directory/'task_spec_private.json').open('x') as f:json.dump(task_to_dict(case.task),f,indent=2)
        verifier=verifier_fixture(case,directory/'verifier');fault=fault_fixture(case,directory/'fault')
        with (directory/'fault_fixture_private.json').open('x') as f:json.dump(fault,f,indent=2)
        rows.append({'task_id':case.task.task_id,'template_id':case.task.template_id,'domain':case.task.domain.value,
            'fault':case.fault_case['fault_type'],'split':'train','evidence_role':case.evidence_role,
            **case_hashes(case),'verifier':verifier,'fault_fixture':{k:v for k,v in fault.items() if k not in ('public_error',)},
            'passed':verifier['passed'] and fault['passed']})
    novelty=None;proof=None
    if args.review_train_definitions:
        from risk_agent.benchmark.intervention_expansion_novelty import train_goal_contracts,review_novelty
        contracts,proof=train_goal_contracts(root)
        with (output/'old_train_definition_view_private.json').open('x') as f:json.dump(contracts,f,indent=2)
        novelty=review_novelty(cases,contracts)
        with (output/'template_novelty.json').open('x') as f:json.dump(novelty,f,indent=2)
        with (output/'train_definition_proof.json').open('x') as f:json.dump(proof,f,indent=2)
    for row in rows:row['novelty_status']=next((r['novelty_status'] for r in novelty['templates'] if r['template_id']==row['template_id']),'NOT_REVIEWED') if novelty else 'NOT_REVIEWED'
    summary={'gate':'PASS' if all(r['passed'] for r in rows) and novelty and novelty['gate']=='PASS' else 'BLOCKED',
        'case_count':len(rows),'template_count':len({r['template_id'] for r in rows}),
        'verifier_passed':sum(r['verifier']['passed'] for r in rows),'fault_fixtures_passed':sum(r['fault_fixture']['passed'] for r in rows),
        'novelty_review_complete':bool(novelty and novelty['gate']=='PASS'),'cases':rows,
        'proposal_status_unchanged':'PROPOSED_NOT_APPROVED_NOT_EXECUTABLE','source_role':'offline_fixture_not_formal',
        'schema_adapter':'ExpansionCase cohort envelope around unmodified TaskSpec day7_catalog compatibility role',
        'network_requests':0,'qwen_calls':0,'blocked_network_events':blocked,'real_qwen_tool_choice_proven':False}
    with (output/'task_validation.json').open('x') as f:json.dump(summary,f,indent=2)
    manifest={'files':[{'path':str(p.relative_to(output)),'size_bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(output.rglob('*')) if p.is_file()]}
    with (output/'artifact_manifest.json').open('x') as f:json.dump(manifest,f,indent=2)
    print(json.dumps({k:v for k,v in summary.items() if k!='cases'}));return 0 if summary['gate']=='PASS' else 1


if __name__=='__main__':raise SystemExit(main())
