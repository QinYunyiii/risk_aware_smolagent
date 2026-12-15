"""D16 offline-only acceptance and public projection replay. Never enroll a live batch."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from prepare_p2_d10c6_remote_r1 import ROOT, freeze_tests, run_test, write_new
from run_p2_d10c5_offline_tests import offline_guard
from risk_agent_epr.live.c6_remote_tests import D16Offline, validate_remote_tests
from risk_agent_epr.live.contracts import sha


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    freeze = commands.add_parser("freeze")
    freeze.add_argument("--output", type=Path, required=True)
    for mode in ("test", "validate", "replay"):
        cmd = commands.add_parser(mode)
        cmd.add_argument("--freeze", type=Path, required=True)
        if mode == "test":
            cmd.add_argument("--suite", required=True)
        else:
            cmd.add_argument("--tests", type=Path, required=True)
        if mode != "validate":
            cmd.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    sys.addaudithook(offline_guard)
    if args.mode == "freeze":
        result = freeze_tests(args.output, D16Offline)
    elif args.mode == "test":
        return run_test(args.freeze, args.output, args.suite, D16Offline)
    else:
        result = validate_remote_tests(ROOT, args.tests, args.freeze, protocol=D16Offline)
        if args.mode == "replay":
            from risk_agent_epr.integration.d16_replay import historical_jobs
            jobs = historical_jobs(ROOT)
            args.output.mkdir(parents=True, exist_ok=False)
            # Private order-preserving wires never go into the published test receipts.
            write_new(args.output/"requests.json", dict(jobs=jobs))
            result = dict(stage=D16Offline.stage, tests=result, requests_sha256=sha(args.output/"requests.json"),
                          independent_server_attestation=False, production_nonce_claims=0, real_qwen_calls=0,
                          exact_new_token_counts_verified=False,
                          jobs=[{k: v for k, v in j.items() if k != "wire"} for j in jobs])
            write_new(args.output/"offline.json", result)
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
