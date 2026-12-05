#!/usr/bin/env python3
"""Default offline B2 plan; live execution requires separate explicit B2 consent.

This CLI does not perform SSH/B0, fetch identities, renew approvals or retry.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=('plan','b2'),default='plan')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--confirm-b2',action='store_true')
    parser.add_argument('--user-approval-reference')
    parser.add_argument('--run-id')
    parser.add_argument('--budget',type=Path)
    parser.add_argument('--prerequisites',type=Path,
        help='JSON mapping each frozen candidate to existing local b0_receipt/server_evidence file paths')
    args=parser.parse_args()
    if args.mode=='b2' and (not args.confirm_b2 or not args.user_approval_reference or not args.run_id
            or args.budget is None or args.prerequisites is None):
        parser.error('Separate explicit B2 approval, unique run, budget and fresh prerequisites required')
    os.umask(0o077)
    root=Path(__file__).resolve().parents[1]
    from risk_agent.intervention.train_task_binding import load_pilot_bindings
    from risk_agent.intervention.frozen_batch_admission import frozen_batch_contracts,make_batch_approval
    from risk_agent.agent.worker_router import RemoteModelSettings
    settings=RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
    # Binding exports contain evaluator controls; keep them in a new private sibling.
    bindings=load_pilot_bindings(root,args.output.with_name(args.output.name+'_private_bindings'))
    contracts,ceilings=frozen_batch_contracts(root,bindings,settings)
    if args.mode=='plan':
        args.output.mkdir(parents=True,exist_ok=False)
        from risk_agent.intervention.model_backed_runner import write_json,publish_manifest
        write_json(args.output/'batch_plan.json',{'status':'PROPOSED_NOT_APPROVED','execute':False,
            'contracts':contracts,'source_ceilings':ceilings,'B0_B1_B2_authorized':False,'real_model_requests':0})
        publish_manifest(args.output)
        return 0
    from risk_agent.intervention.frozen_batch_launch import execute_frozen_batch
    approval=make_batch_approval(root=root,bindings=bindings,settings=settings,
        approval_reference=args.user_approval_reference,run_id=args.run_id,
        limits=json.loads(args.budget.read_text()),confirm_b2=args.confirm_b2)
    paths=json.loads(args.prerequisites.read_text())
    prerequisites={candidate:{key:Path(value).read_bytes() for key,value in row.items()} for candidate,row in paths.items()}
    report=execute_frozen_batch(root=root,bindings=bindings,settings=settings,approval=approval,
        approval_reference=args.user_approval_reference,run_id=args.run_id,prerequisites=prerequisites,output=args.output)
    print(json.dumps({'status':report['status'],'output':str(args.output)}))
    return 0 if report['status']=='ENGINEERING_COMPLETED' else 1


if __name__=='__main__':raise SystemExit(main())
