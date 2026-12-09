"""Offline fixture checks and frozen historical-path replay. There is no live mode."""
from pathlib import Path
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))


def main():
    from risk_agent_epr.offline import FILENAMES, build, check_consistency, install_offline_guard, schema_validate
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("build", "validate"), default="validate")
    parser.add_argument("--audit-id", default="d10b_offline_20261209_001")
    args = parser.parse_args()
    if not args.audit_id.replace("_", "").isalnum():
        parser.error("audit-id must be a single safe component")
    install_offline_guard(ROOT)
    destination = ROOT/"docs/phase2/audits"
    if args.mode == "build":
        docs = build(ROOT, ROOT/"runs/phase2_p2_d10b_epr_offline"/args.audit_id)
        for key, name in FILENAMES.items():
            (destination/name).write_text(json.dumps(docs[key], indent=2, ensure_ascii=False, allow_nan=False)+"\n")
    else:
        docs = {k: json.loads((destination/n).read_text()) for k, n in FILENAMES.items()}
    print(json.dumps(dict(schema=schema_validate(ROOT, list(docs.values())),
                         consistency=check_consistency(ROOT, docs), status=docs["metrics"]["status"],
                         experiment_network_operations=0), ensure_ascii=False))


if __name__ == "__main__":
    main()
