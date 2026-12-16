"""Offline-only staged D19 collection, independent receipts and validation."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from prepare_p2_d10c6_remote_r1 import ROOT, freeze_tests, run_test, write_new, offline_guard
from risk_agent_epr.integration.harness import scoped
from risk_agent_epr.integration.identity_observation import checked_path
from risk_agent_epr.live.c6_offline import read, legacy_audit
from risk_agent_epr.live.c6_remote_protocol import digest
from risk_agent_epr.live.c6_remote_proposal import remote_dependencies
from risk_agent_epr.live.c6_remote_tests import remote_suites, validate_remote_tests
from risk_agent_epr.live.contracts import D18, require, sha
from risk_agent_epr.live.historical_replay import BINDING, BINDING_HASH, checked

HISTORY = "runs/phase2_p2_d18_offline/20261216_01/freeze/freeze.json"
ORIGINAL = "b07e4378cc7c57bd211ade8087a505788993a4e587d2bb4ff37704e7fc05ccac"
NAMES = ("history", "deterministic", "tasks", "provenance", "protocol", "statistics")


class Offline:
    stage = "P2-D19-OFFLINE"


def previous(root, protocol):
    return read(checked(root, HISTORY, ORIGINAL))["suites"]


def suites(root, protocol):
    groups = remote_suites(root, D18)
    for name in NAMES:
        path = "tests/test_p2_d19_" + name + ".py"
        if (root / path).is_file():
            groups["d19_" + name] = [path]
    require("d19_history" in groups, "missing_history_tests")
    return groups


def dependencies(root):
    checked(root, BINDING, BINDING_HASH)
    return {**remote_dependencies(root), BINDING: BINDING_HASH}


def receipt(path, data):
    if data["suite"].startswith("d19_"):
        archived = data["suite"] in ("d19_history", "d19_deterministic")
        data.update(synthetic_fixture_only=not archived, archived_d18_read_only=archived)
    write_new(path, data)


def verify_suites(directory, names):
    path = directory / "freeze/freeze.json"
    frozen = read(path)
    require(frozen["stage"] == Offline.stage and frozen["code_hashes"] == dependencies(ROOT), "d19_source_drift")
    auditor = legacy_audit(ROOT)
    hashes = {}
    for name in names:
        spec = frozen["suites"][name]
        file = directory / name / "test_receipt.json"
        r = read(file)
        archived = name in ("d19_history", "d19_deterministic")
        require(spec["nodeids_sha256"] == digest(spec["nodeids"]) == r["nodeids_sha256"]
                and r["suite"] == name and r["exit_code"] == r["production_nonce_claims"] == r["real_network_operations"] == 0
                and r["freeze_sha256"] == sha(path) and r["code_hashes_sha256"] == digest(frozen["code_hashes"])
                and r["synthetic_fixture_only"] is (not archived) and r.get("archived_d18_read_only", False) is archived,
                "d19_receipt_binding")
        auditor.validate_junit((file.parent / "junit.xml").read_bytes(), spec["nodeids"], r["junit_sha256"])
        hashes[name] = sha(file)
    return dict(freeze=sha(path), dependencies=digest(frozen["code_hashes"]), receipts=hashes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["freeze", "run", "validate"])
    parser.add_argument("directory")
    parser.add_argument("--suite")
    args = parser.parse_args()
    sys.addaudithook(offline_guard)
    os.umask(0o077)
    base = ROOT / "runs/phase2_p2_d19_offline"
    require(Path(args.directory).name == args.directory and args.directory not in ("", ".", ".."), "offline_id")
    directory = checked_path(base, args.directory)
    freeze = directory / "freeze/freeze.json"
    adapter = dict(remote_suites=suites, previous_suites=previous, remote_dependencies=dependencies)
    if args.mode == "freeze":
        directory.mkdir(parents=True, exist_ok=False)
        summary = scoped(freeze_tests, **adapter)(freeze.parent, Offline)
        frozen = read(freeze)
        ids = [n for item in frozen["suites"].values() for n in item["nodeids"]]
        require(len(ids) == len(set(ids)), "duplicate_node")
        print(json.dumps(summary))
        return
    if args.mode == "run":
        require(args.suite in suites(ROOT, Offline), "unknown_offline_suite")
        scoped(run_test, write_new=receipt, **adapter)(freeze, directory / args.suite, args.suite, Offline)
        return
    # Reuse the complete receipt/legacy seven-scenario validation, with the D19 set.
    verify_suites(directory, suites(ROOT, Offline))
    result = scoped(validate_remote_tests,
                    **adapter)(ROOT, directory, freeze, protocol=Offline)
    result["total_tests"] = sum(row["tests"] for row in result["suites"].values())
    result["receipt_sha256"] = {k: sha(directory / k / "test_receipt.json") for k in result["suites"]}
    result["full_d19_collection"] = len(result["suites"]) == 25 + len(NAMES)
    write_new(directory / "validation.json", result)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
