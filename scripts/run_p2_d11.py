"""The default mode reads the proposal only. No task or transport overrides."""
import argparse
import json
from pathlib import Path
import signal
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("plan", "check", "live", "audit"), default="plan")
    mode = parser.parse_args().mode
    from risk_agent_epr.live.c6_offline import read
    from risk_agent_epr.live.contracts import D11, sha
    from risk_agent_epr.live.pilot_host import prepare, run
    from risk_agent_epr.live.pilot_analysis import review

    def interrupt(*_):
        raise KeyboardInterrupt

    if mode == "live":
        signal.signal(signal.SIGHUP, interrupt)
        signal.signal(signal.SIGTERM, interrupt)
        run(ROOT)
    if mode in ("audit", "live"):
        report = review(ROOT)
        print(json.dumps(report if mode == "audit" else {k: report[k] for k in
              ("status", "audited", "coverage_at_least_five", "totals")}, indent=2))
        raise SystemExit(int(report["status"] != "COMPLETE"))
    batch = prepare(ROOT)[0] if mode == "check" else read(ROOT/D11.manifest)
    print(json.dumps(dict(stage=D11.stage, mode=mode, batch=batch["batch_id"], limits=batch["batch_limits"],
          manifest_sha256=sha(ROOT/D11.manifest), actual_terminal_confirmation_required=True,
          real_network_operations=0, production_nonce_claims=0, research_dataset_eligible=False), indent=2))


if __name__ == "__main__":
    main()
