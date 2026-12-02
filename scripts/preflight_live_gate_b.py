#!/usr/bin/env python3
"""Day 4.2 local readiness only. No executable live CLI or approval issuer."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["DRY_RUN"], default="DRY_RUN")
    parser.add_argument("--output", type=Path, required=True, help="New private audit directory")
    args = parser.parse_args()
    blocked = []

    def offline(event, values):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto", "os.system"}:
            blocked.append(event)
            raise PermissionError("Dry-run forbids external networking")
        if event == "subprocess.Popen" and list(values[1]) not in (
                ["git", "rev-parse", "HEAD"], ["git", "status", "--porcelain"]):
            blocked.append(event)
            raise PermissionError("Dry-run allows local Git identity commands only")
    sys.addaudithook(offline)
    from risk_agent.intervention.live_preflight import dry_run
    root = Path(__file__).resolve().parents[1]
    try:
        result = dry_run(root, args.output.resolve())
        print(json.dumps({k: result[k] for k in ("mode", "local_checks", "readiness", "bindings_verified",
              "authorization_status", "budget_status", "real_network_requests", "real_qwen_calls")}))
        print(json.dumps({"offline_guard_blocked_events": blocked}))
        return 0
    except Exception as exc:
        # Messages from SDK/credential resolution must not disclose a secret.
        print(json.dumps({"mode": "DRY_RUN", "status": "BLOCKED", "error_type": type(exc).__name__,
                          "real_network_requests": 0, "real_qwen_calls": 0}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
