"""Exact C4 entry; command-line consent flags and approval JSON are insufficient."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))


def main(*, confirmation_witness=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=('plan','live'),default='plan')
    parser.add_argument('--grant',type=Path)
    args=parser.parse_args()
    from risk_agent_epr.live.contracts import MANIFEST, require
    if args.mode=='plan':
        print(json.dumps(dict(status='AWAITING_NEW_SCOPED_USER_CONFIRMATION',
            manifest=MANIFEST, real_operations=0, nonce_claimed=False, run_created=False)))
        return
    require(confirmation_witness is not None,'trusted_user_event_witness_required_not_CLI_consent')
    require(args.grant is not None,'one_bound_grant_required')
    from risk_agent_epr.live.runner import execute_live
    execute_live(root=ROOT,grant_bytes=args.grant.read_bytes(),confirmation_witness=confirmation_witness)


if __name__=='__main__':main()
