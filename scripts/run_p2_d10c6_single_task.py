"""C6 defaults to plan. Live requires readiness and an actual WSL terminal event."""
from __future__ import annotations
import os
os.environ['CUDA_VISIBLE_DEVICES'] = ''
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=('plan','live'),default='plan')
    args = parser.parse_args()
    from risk_agent_epr.live.c6_host import plan,run_from_terminal
    print(json.dumps(plan(ROOT) if args.mode == 'plan' else run_from_terminal(ROOT),ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
