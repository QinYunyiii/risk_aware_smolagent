"""Default offline plan; live mode requires a new explicit whole-batch grant."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))

from risk_agent.collection.exploratory_contract import load_contract, MANIFEST, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=('plan','live'),default='plan')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--run-id')
    parser.add_argument('--approval-reference')
    parser.add_argument('--confirm-live-batch',action='store_true')
    args = parser.parse_args()
    config, manifest, cases = load_contract(ROOT)
    if args.mode == 'plan':
        print(json.dumps({'status':'AWAITING_NEW_BATCH_AUTHORIZATION','manifest_sha256':sha(ROOT/MANIFEST),
            'budget':manifest['budget'],'source_attempts':len(cases),'real_operations':0},indent=2))
        return
    if not (args.confirm_live_batch and args.approval_reference and args.run_id and args.output):
        parser.error('live mode needs explicit batch confirmation, reference, run ID and new private output')
    from risk_agent.agent.worker_router import RemoteModelSettings
    from risk_agent.collection.exploratory_admission import open_expansion_batch
    from risk_agent.collection.exploratory_collection import ExploratoryCollector
    from risk_agent.collection.exploratory_preflight import ExpansionPreflight
    acceptance = json.loads((ROOT/'docs/phase2/audits/exploratory_trajectory_offline_acceptance_v3.json').read_text())
    if acceptance['status'] != 'PASS' or acceptance['manifest_sha256'] != sha(ROOT/MANIFEST):
        parser.error('current frozen production path has no matching offline PASS')
    settings = RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')
    output = args.output.resolve()
    if not output.is_relative_to(ROOT/'runs'):
        parser.error('private run must live beneath ignored runs/')
    output.mkdir(parents=True,exist_ok=False,mode=0o700)
    batch = open_expansion_batch(root=ROOT,output=output,run_id=args.run_id,settings=settings,
        approval_reference=args.approval_reference,confirm_live_batch=True)
    try:
        preflight = ExpansionPreflight(batch=batch,output=output/'preflight')
        # Initial two-worker check and subsequent scheduled freshness checks are
        # all charged within the same 50/50 finite preflight envelope.
        for w in ('worker-0','worker-1'):preflight.ensure(w,required_seconds=900)
        collector = ExploratoryCollector(root=ROOT,directory=output/'collection',run_id=args.run_id,
            batch=batch,preflight=preflight)
        result = collector.run()
        print(json.dumps({'status':result['status'],'tasks':result['source_attempts'],
                          'checkpoints':result['checkpoint_count']}))
    except BaseException:
        batch.abort()
        raise
    finally:
        from risk_agent.intervention.model_backed_runner import write_json,publish_manifest
        write_json(output/'batch_receipt.json',dict(batch_scope_sha256=batch.digest,
            approval_reference=batch.reference,run_id=batch.run_id,git_commit=batch.commit,
            completed_tasks=batch.index,closed=batch.closed,failed=batch.failed,
            quota=batch.quota.receipt(),research_dataset_eligible=False))
        publish_manifest(output)


if __name__ == '__main__':main()
