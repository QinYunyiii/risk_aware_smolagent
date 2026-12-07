"""Plan by default. Live requires a separate explicit D7 single-task grant."""
from pathlib import Path
import argparse,json,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from risk_agent.collection.d7_admission import PRIMARY,BACKUP,COHORT,open_live_session,dependency_hashes
from risk_agent.collection.d7_budget import SOURCE_CAPS,CONTINUE_RESERVE,TOTAL


def plan():
 return {'status':'AWAITING_STAGE3_APPROVAL','cohort':COHORT,'primary_task':PRIMARY,'worker_id':'worker-0',
         'backup_not_authorized':BACKUP,'source_attempts':1,'primary_continues':1,'maximum_checkpoints':1,
         'total_task_budget':TOTAL,'source_caps':SOURCE_CAPS,'continue_minimum_reserve':CONTINUE_RESERVE,
         'preflight':{'ssh':1,'authenticated_get':1,'max_wall_seconds':150},
         'whole_wall_seconds':1050,'model':'Qwen/Qwen3-8B','research_dataset_eligible':False,
         'automatic_retry':False,'worker_failover':False,'first_invalid_final_answer':'STOP',
         'experimental_network_operations':0,'checkpoint_hashes':None,'checkpoint_hash_status':'NOT_CAPTURED_YET',
         'actual_tls_evidence':None,'actual_wire_hash':None,'nonce':None}


def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--mode',choices=['plan','live'],default='plan')
 parser.add_argument('--approval-reference');parser.add_argument('--approved-repository-commit')
 parser.add_argument('--approved-manifest-sha256');parser.add_argument('--confirm-live-single-task',action='store_true')
 parser.add_argument('--output',type=Path);parser.add_argument('--run-id')
 args=parser.parse_args()
 if args.mode=='plan':print(json.dumps(plan(),indent=2));return
 if not(args.confirm_live_single_task and args.approval_reference and args.approved_repository_commit
        and args.approved_manifest_sha256 and args.output and args.run_id):
  parser.error('NEW_EXPLICIT_D7_STAGE3_SINGLE_TASK_APPROVAL_REQUIRED')
 from risk_agent.collection.d7_preflight import D7Preflight
 from risk_agent.collection.d7_runner import D7Collector
 from risk_agent.intervention.model_backed_runner import write_json,publish_manifest
 output=args.output.resolve()
 if not output.is_relative_to(ROOT/'runs') or output.exists():parser.error('new private run directory required')
 batch=open_live_session(root=ROOT,output=output,run_id=args.run_id,approval_reference=args.approval_reference,
    approved_repository_commit=args.approved_repository_commit,approved_manifest_sha256=args.approved_manifest_sha256,
    confirm_live_single_task=args.confirm_live_single_task)
 try:
  preflight=D7Preflight(batch=batch,output=output/'preflight')
  collector=D7Collector(batch=batch,directory=output/'collection',preflight=preflight)
  result=collector.run_single()
  print(json.dumps({k:result[k] for k in ('status','primary_failure','research_dataset_eligible')}))
 except BaseException:
  batch.abort();raise
 finally:
  write_json(output/'parent_receipt.json',{'closed':batch.closed,'failed':batch.failed,'scope_digest':batch.digest,
      'commit':batch.commit,'research_dataset_eligible':False,'quota':batch.quota.receipt()})
  publish_manifest(output)

if __name__=='__main__':main()
