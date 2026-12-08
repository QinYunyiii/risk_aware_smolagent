"""Continuation28 entry, plan by default; code-head confirmation is mandatory."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'src')]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=('plan','live'),default='plan')
    p.add_argument('--approved-execution-commit')
    p.add_argument('--confirm-new-code-binding-and-one-live-continuation',action='store_true')
    p.add_argument('--owned-worker0-connection-record',type=Path)
    p.add_argument('--owned-worker0-connection-sha256')
    p.add_argument('--confirm-additional-owned-worker0-connection',action='store_true')
    a=p.parse_args()
    from risk_agent_d92.budget_revision import MANIFEST_PATH
    manifest=json.loads((ROOT/MANIFEST_PATH).read_text())
    if a.mode=='plan':
        print(json.dumps(dict(status='AWAITING_PRODUCTION_CODE_HEAD_BINDING',proposal_head='8153fbe24af2d44630ad041bb1ef4afaf79b47bb',
            remaining_tasks=28,run_id=manifest['new_run_id'],network_operations=0,nonce_claimed=False)));return
    if not a.approved_execution_commit or not a.confirm_new_code_binding_and_one_live_continuation:
        p.error('NEW_PRODUCTION_CODE_HEAD_BINDING_APPROVAL_REQUIRED')
    from risk_agent_d93.execution import execute_live
    execute_live(root=ROOT,output=ROOT/manifest['output_directory'],
        approved_execution_commit=a.approved_execution_commit,
        confirm_new_code_binding=a.confirm_new_code_binding_and_one_live_continuation,
        connection_record=a.owned_worker0_connection_record,connection_sha=a.owned_worker0_connection_sha256,
        confirm_additional_connection=a.confirm_additional_owned_worker0_connection)


if __name__=='__main__':main()
