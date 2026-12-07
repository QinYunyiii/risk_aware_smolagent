"""D8 production CLI (default: plan); live requires the one consumed batch grant."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=('plan','live'),default='plan')
    p.add_argument('--approved-commit');p.add_argument('--approved-manifest')
    p.add_argument('--run-id');p.add_argument('--output',type=Path)
    p.add_argument('--confirm-once-authorized-d8-pilot',action='store_true')
    args=p.parse_args()
    if args.mode=='plan':
        from risk_agent.collection.d8_cases import PILOT
        print((ROOT/PILOT).read_text());return
    if not all((args.approved_commit,args.approved_manifest,args.run_id,args.output,args.confirm_once_authorized_d8_pilot)):
        p.error('EXPLICIT_ONCE_D8_BATCH_SCOPE_REQUIRED')
    from risk_agent.collection.d8_live import execute_live
    execute_live(root=ROOT,output=args.output,run_id=args.run_id,
        approved_commit=args.approved_commit,approved_manifest=args.approved_manifest)


if __name__=='__main__':main()
