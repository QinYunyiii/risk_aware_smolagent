"""Read-only compatibility check for the single completed D18 batch."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from risk_agent_epr.live.c6_remote_protocol import digest
from risk_agent_epr.live.historical_replay import BINDING_HASH, review_d18

if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit("No archive or execution overrides")
    result = review_d18(ROOT)
    print(json.dumps(dict(binding=BINDING_HASH, original_review_digest=digest(result),
                          status=result["status"], audited=result["audited"], live_authority=False)))
