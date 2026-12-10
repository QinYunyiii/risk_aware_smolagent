"""Verify the C4 archive, reconstruct planning inputs and report local calibration."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from risk_agent_epr.integration.c4_replay import RUN, historical_inputs, measure_options, verify_inventory
from risk_agent_epr.integration.context_budget import ContextMeter, ContextBlocked, load_pinned_meter
from risk_agent_epr.models import digest


def test_evidence(directory):
    xml = (directory / "junit.xml").read_bytes()
    cases = ElementTree.fromstring(xml).findall(".//testcase")
    historical = [c for c in cases if "test_p2_d10c5_" not in c.attrib["classname"]]
    unsuccessful = [c.attrib["name"] for c in cases if any(c.find(kind) is not None for kind in ("failure","error","skipped"))]
    rows = [json.loads(p.read_text()) for p in sorted((directory/"pytest").glob("*/c5_scenario.json"))
            if not p.parent.is_symlink()]
    expected = {"valid","reject","truncated","over_budget","audit_failure","cleanup_failure","count_failure"}
    if len(rows) != len(expected) or {r["scenario"] for r in rows} != expected:
        raise ValueError("incomplete_seven_scenario_receipts")
    return dict(historical=len(historical), new=len(cases)-len(historical), unsuccessful=unsuccessful,
                junit_sha256=hashlib.sha256(xml).hexdigest(), scenarios=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tests", type=Path, help="C5 acceptance directory with junit.xml and pytest/")
    parser.add_argument("--bundle", type=Path, help="read-only local tokenizer bundle")
    parser.add_argument("--profile", type=Path, help="audited JSON file hashes, renderer versions and content format")
    parser.add_argument("--profile-sha256", help="trusted identity of the profile")
    args = parser.parse_args()
    supplied = (args.bundle, args.profile, args.profile_sha256)
    if any(supplied) and not all(supplied):
        parser.error("bundle, profile and trusted profile digest must be supplied together")
    before = verify_inventory(ROOT / RUN)
    historical = historical_inputs(ROOT)
    fixture = json.loads((ROOT/"tests/fixtures/p2_d10c5/truncated_response.json").read_text())
    meter = ContextMeter("UNBOUND_TOKENIZER", None)
    reason = None
    if all(supplied):
        raw = args.profile.read_bytes()
        if hashlib.sha256(raw).hexdigest() != args.profile_sha256:
            raise ValueError("tokenizer_profile_hash_mismatch")
        meter = load_pinned_meter(args.bundle, json.loads(raw), historical.calibration)
    measured = measure_options(historical, meter)
    try:
        window = meter.inspect(historical.option_b)
    except ContextBlocked as blocked:
        window = blocked.receipt
        reason = str(blocked)
    tests = test_evidence(args.tests) if args.tests else None
    after = verify_inventory(ROOT / RUN)
    if after != before:
        raise ValueError("C4_changed_during_audit")
    report = dict(stage="P2-D10-C5", evidence_role="OFFLINE_ENGINEERING_ONLY",
        status="BLOCKED" if reason else "CONTEXT_VERIFIED_PENDING_OFFLINE_ACCEPTANCE_REVIEW",
        reason=reason, research_dataset_eligible=False, c4_inventory_before=before, c4_inventory_after=after,
        historical_prompt_tokens=dict(source=2581, epr=7232), reconstructed_requests=len(historical.calibration),
        context_options=measured, option_b_window=window, source_prefix_hash=historical.compact["source_prefix_hash"],
        planning_projection_hash=digest(historical.compact), historical_wire_schema_hash=digest(historical.legacy["tools"]),
        obligations=[o["obligation_id"] for o in historical.compact["obligations"]],
        evidence_ids=[e["evidence_id"] for e in historical.compact["evidence"]["current"]],
        original_sdk_snapshot_sha256=fixture["source_sha256"], derived_response_sha256=fixture["derived_response_sha256"],
        tests=tests, real_model_calls=0, real_network_requests=0, production_nonce_claims=0)
    print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
