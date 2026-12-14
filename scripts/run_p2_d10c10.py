"""Show the C10 proposal. The live gate confirms shared infrastructure use."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from risk_agent_epr.live.c6_remote_host import plan, run_from_terminal
from risk_agent_epr.live.contracts import C10


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("plan", "live"), default="plan")
    entry = run_from_terminal if parser.parse_args().mode == "live" else plan
    print(json.dumps(entry(ROOT, protocol=C10), ensure_ascii=False, indent=2))
