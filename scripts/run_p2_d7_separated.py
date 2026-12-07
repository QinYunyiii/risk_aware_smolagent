"""Plan by default; a NEW two-phase approval is required before any live work."""
from pathlib import Path
import argparse
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from risk_agent.collection.separated_identity import LIMITS, open_live_run, execute_identity_phase
from risk_agent.collection.separated_identity_remote import PROFILE


def plan():
    from risk_agent.collection.d7_budget import TOTAL,SOURCE_CAPS,CONTINUE_RESERVE
    return dict(status='AWAITING_SEPARATED_STAGE3_APPROVAL',profile=PROFILE,
        execution_authorized=False,task_id='iexp_data_crossledger_balance_001',worker_id='worker-0',
        limits=LIMITS,shared_task_budget=TOTAL,source_caps=SOURCE_CAPS,
        continue_minimum_reserve=CONTINUE_RESERVE,research_dataset_eligible=False,
        actual_weight_hashes=None,actual_refresh=None,actual_TLS=None,
        experimental_network_requests=0,automatic_retry=False,worker_failover=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=['plan','live'],default='plan')
    parser.add_argument('--approval-reference');parser.add_argument('--approved-repository-commit')
    parser.add_argument('--approved-manifest-sha256');parser.add_argument('--run-id')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--confirm-full-preparation-and-single-gate',action='store_true')
    args=parser.parse_args()
    if args.mode=='plan':
        print(json.dumps(plan(),indent=2));return
    if not all([args.approval_reference,args.approved_repository_commit,
                args.approved_manifest_sha256,args.run_id,args.output,
                args.confirm_full_preparation_and_single_gate]):
        parser.error('NEW_EXPLICIT_SEPARATED_PREPARATION_AND_GATE_APPROVAL_REQUIRED')
    run=open_live_run(root=ROOT,output=args.output,run_id=args.run_id,
        reference=args.approval_reference,approved_commit=args.approved_repository_commit,
        approved_manifest_sha256=args.approved_manifest_sha256,
        confirm_full_preparation_and_single_gate=True)
    from risk_agent.collection.d7_admission import D7Session,_FACTORY,PRIMARY,settings_for_gate
    from risk_agent.collection.d7_runner import D7Collector
    from risk_agent.collection.separated_identity_preflight import SeparatedD7Preflight
    from risk_agent.collection.d7_connection import check_existing_connection
    from risk_agent.intervention.model_backed_runner import write_json,publish_manifest
    batch=None
    try:
        check_existing_connection(ROOT)
        packet=execute_identity_phase(run,phase='prepare')
        run.accept_preparation(packet);run.begin_online()
        batch=D7Session(_FACTORY,root=ROOT,output=run.output/'online',run_id=run.run_id,
            task_id=PRIMARY,settings=settings_for_gate(ROOT),reference=run.reference,
            ledger=run.ledger,offline=False,clock=run.clock,identity_run=run)
        preflight=SeparatedD7Preflight(batch=batch,output=run.output/'online/preflight')
        collector=D7Collector(batch=batch,directory=run.output/'online/collection',preflight=preflight)
        result=collector.run_single()
        if batch.failed:run.abort()
        else:run.close()
        print(json.dumps({k:result[k] for k in ('status','primary_failure','research_dataset_eligible')}))
    except BaseException:
        run.abort()
        if batch is not None:batch.abort()
        raise
    finally:
        write_json(run.output/'paired_receipt.json',dict(profile=PROFILE,commit=run.commit,
            closed=run.closed,failed=run.failed,phase=run.phase,quota=run.quota.receipt(),
            preparation_hash=run.preparation_hash,research_dataset_eligible=False,
            online_parent_failed=batch.failed if batch is not None else None,
            online_parent_closed=batch.closed if batch is not None else None))
        publish_manifest(run.output)


if __name__=='__main__':main()
