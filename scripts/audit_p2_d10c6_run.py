"""Read-only audit of a sealed C6 run; never updates y or invokes a model."""
import argparse
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))


def main(expected_protocol=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    args = parser.parse_args()
    from risk_agent_epr.live.c6_audit import audit_run
    try:
        result = audit_run(args.directory.resolve(),expected_protocol=expected_protocol)
    except Exception as exc:
        print(json.dumps(dict(status='BLOCKED',reason=str(exc),exception_type=type(exc).__name__,labels_rewritten=False)))
        raise SystemExit(1)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if result['verdict']['status'] != 'PASS' or (expected_protocol and not result['real_gate_pass']):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
