"""Run new zero-generation historical diagnostics in a fresh private directory."""
import argparse
import json
import os
import sys
from prepare_p2_d19 import verify_suites, dependencies
from run_p2_d10c5_offline_tests import offline_guard, ROOT
from risk_agent_epr.integration.d19_diagnostics import diagnose
from risk_agent_epr.integration.identity_observation import checked_path
from risk_agent_epr.live.historical_replay import review_d18

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--tests")
    args = parser.parse_args()
    os.umask(0o077)
    sys.addaudithook(offline_guard)
    dest = checked_path(ROOT, "runs/phase2_p2_d19_offline/" + args.run_id)
    if dest.name != args.run_id or dest.exists():
        parser.error("fresh run ID required")
    if not args.smoke and (not args.tests or args.run_id != "d18_g_01"):
        parser.error("fixed diagnostic ID d18_g_01 and --tests required")
    review_d18(ROOT)
    def binding():
        if args.smoke:
            return dict(smoke=True, dependencies=dependencies(ROOT))
        path = checked_path(ROOT / "runs/phase2_p2_d19_offline", args.tests)
        return verify_suites(path, ("d19_history", "d19_deterministic"))
    print(json.dumps(diagnose(ROOT, dest, smoke=args.smoke, evidence=binding)))
