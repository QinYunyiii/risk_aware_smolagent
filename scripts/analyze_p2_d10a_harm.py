"""D10-A offline historical analysis. No live mode, restoration or tool execution."""
from pathlib import Path
import argparse
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))


def main():
    from risk_agent_d10a.audit import build
    from risk_agent_d10a.evidence import digest
    from risk_agent_d10a.validation import FILENAMES,install_offline_guard,schema_validate,verify_consistency
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=['build','validate'],default='validate')
    args=parser.parse_args()
    install_offline_guard(ROOT)
    directory=ROOT/'docs/phase2/audits'
    if args.mode=='build':
        private=ROOT/'runs/phase2_p2_d10a_harm_audit/d10a_offline_20261209_001'
        if (private/'frozen_control_selection.json').exists():
            lock=json.loads((private/'frozen_control_selection.json').read_text())
            plan,selection=lock['matching_plan'],lock['selection']
        else:
            saved=json.loads((directory/FILENAMES['controls']).read_text())
            plan=saved['matching_plan']
            selection=[{k:s[k] for k in ['harm_checkpoint_id','action','stratum','control_checkpoint_id',
                'control_task_id','control_template_id','match_rank','candidate_count','same_template_control_available']} for s in saved['selections']]
        result=build(ROOT,matching_plan=plan,locked_selection=selection)
        docs={key:result[key] for key in FILENAMES}
        schema_validate(ROOT,list(docs.values()));verify_consistency(docs)
        for key,name in FILENAMES.items():
            (directory/name).write_text(json.dumps(docs[key],indent=2,ensure_ascii=False,allow_nan=False)+'\n')
        from risk_agent_d10a.report import render
        (ROOT/'docs/phase2/p2_d10a_harm_mechanism_audit.md').write_text(render(docs))
        print(json.dumps(dict(status=docs['summary']['status'],case_count=docs['matrix']['case_count'],
            distinct_CP=docs['matrix']['unique_checkpoint_count'],case_matrix_hash=digest(docs['matrix']),experiment_requests=0)))
    else:
        docs={key:json.loads((directory/name).read_text()) for key,name in FILENAMES.items()}
        schema=schema_validate(ROOT,list(docs.values()))
        report=(ROOT/'docs/phase2/p2_d10a_harm_mechanism_audit.md').read_text()
        print(json.dumps(dict(schema=schema,consistency=verify_consistency(docs,report=report),experiment_requests=0)))


if __name__=='__main__':main()
