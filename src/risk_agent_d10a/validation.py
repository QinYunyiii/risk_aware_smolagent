"""Local-only schema checks and consistency of sanitized deliverables."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys

FILENAMES={
    'matrix':'p2_d10a_harm_case_matrix.json',
    'controls':'p2_d10a_control_comparison.json',
    'preservation':'p2_d10a_evidence_preservation.json',
    'summary':'p2_d10a_failure_mechanism_summary.json',
}


def schema_validate(root: Path, documents: list[dict]) -> dict:
    # Ubuntu's preinstalled jsonschema is used when the project venv has none.
    # No installation, pip/network access, or production dependency change.
    executable=sys.executable if importlib.util.find_spec('jsonschema') else '/usr/bin/python3'
    payload=dict(schema=json.loads((root/'schemas/p2_d10a_deliverables_v1.schema.json').read_text()),documents=documents)
    result=subprocess.run([executable,str(root/'scripts/validate_p2_d10a_json.py')],
        input=json.dumps(payload,allow_nan=False),capture_output=True,text=True,check=False)
    if result.returncode:
        raise ValueError('D10A JSON Schema validation failed: '+result.stderr[-2500:])
    return dict(json.loads(result.stdout),interpreter=executable)


def verify_consistency(documents: dict, *, report: str | None=None) -> dict:
    matrix,summary=documents['matrix'],documents['summary']
    cases=matrix['cases'];cp={r['checkpoint_id'] for r in cases}
    assert len(cases)==matrix['case_count']==summary['case_count']
    assert len(cp)==matrix['unique_checkpoint_count']==summary['unique_checkpoint_count']
    assert sum(summary['primary_counts'].values())==len(cases)
    assert sum(summary['action_counts'].values())==len(cases)
    refs=documents['preservation']['reference_catalog']
    evidence={e['evidence_id'] for c in documents['preservation']['checkpoints'] for e in c['public_evidence']}
    for row in cases:
        assert row['baseline_outcome']==1 and row['intervention_outcome']==0
        assert all(r in evidence for r in row['evidence_ids'])
        assert all(r['ref_id'] in refs and refs[r['ref_id']]==r for r in row['source_event_refs'])
        assert row['root_cause']!='UNKNOWN' or row['root_cause_confidence']=='UNKNOWN'
    feature_bans={'expected','reference_steps','fault_type','hidden_fault','verifier','y','final_result',
                  'intervention_outcome','future_tools','branch_order'}
    for row in documents['preservation']['preaction_features']:
        assert not (feature_bans & row['X_t'].keys())
        assert not row['hidden_or_future_used']
        assert not any('Injected' in str(v) for v in row['X_t'].values())
    for actions in documents['preservation']['event_timelines'].values():
        for events in actions.values():
            for event in events:
                if event['kind']=='model':
                    assert event['provider_input_hash_matches'] and event['wire_http_status']==200
    assert all(doc['research_dataset_eligible'] is False for doc in documents.values())
    assert all(not any(doc['experiment_operations'].values()) for doc in documents.values())
    if report is not None:
        from .evidence import digest
        marker='<!-- D10A_CASE_MATRIX_SHA256:'+digest(matrix)+' -->'
        assert marker in report,'Report not bound to current machine case matrix'
        assert f'动作级 Harm **{len(cases)}**' in report
        assert f'不同 Checkpoint **{len(cp)}**' in report
        assert summary['status'] in report
        assert all(c['checkpoint_id'] in report for c in cases)
    return dict(status='PASS',action_cases=len(cases),unique_checkpoints=len(cp),
        all_provenance_resolved=True,preaction_feature_boundary=True,report_checked=report is not None)


def install_offline_guard(root: Path):
    validator=(root/'scripts/validate_p2_d10a_json.py').resolve()
    def guard(event,args):
        if event.startswith('socket.'):
            raise RuntimeError('D10A offline analyzer forbids socket/DNS operations')
        if event=='subprocess.Popen':
            argv=args[1]
            allowed=(isinstance(argv,(list,tuple)) and len(argv)==2
                and Path(argv[1]).resolve()==validator and Path(argv[0]).name.startswith('python'))
            if not allowed:
                raise RuntimeError('D10A offline analyzer permits only its local JSON Schema validator subprocess')
    sys.addaudithook(guard)
