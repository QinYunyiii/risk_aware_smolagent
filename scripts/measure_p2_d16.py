"""Two bounded CPU-only D16 audits on sealed public inputs. Default to local verification."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time

from prepare_p2_d10c6_remote_r1 import ROOT, write_new
from run_p2_d10c5_offline_tests import offline_guard
from risk_agent_epr.integration.context_budget import CONTEXT_WINDOW, OUTPUT_RESERVE, SAFETY_MARGIN
from risk_agent_epr.integration.d16_replay import historical_jobs
from risk_agent_epr.integration.recorder import CandidateAuditFailure
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_audit import verify_renderer_accounting
from risk_agent_epr.live.c6_remote_meter import RemoteMeterLease, program_sha
from risk_agent_epr.live.c6_remote_protocol import STARTUP_SECONDS, digest, identity_projection, wire_hash
from risk_agent_epr.live.c6_remote_spec import calibration_jobs, remote_spec
from risk_agent_epr.live.c6_remote_tests import D16Offline, validate_remote_tests
from risk_agent_epr.live.contracts import D15, require, sha

LIMIT = CONTEXT_WINDOW - OUTPUT_RESERVE - SAFETY_MARGIN
ROLES = {"planning": 19, "final": 7}


def sealed_inputs(tests: Path) -> tuple[list, dict, str]:
    evidence = validate_remote_tests(ROOT, tests, tests/"freeze/freeze.json", protocol=D16Offline)
    replay = tests/"replay"
    audit = read(replay/"offline.json")
    jobs = historical_jobs(ROOT)
    require(evidence == audit["tests"] and audit["requests_sha256"] == sha(replay/"requests.json")
            and audit["jobs"] == [{k: v for k, v in j.items() if k != "wire"} for j in jobs]
            and json.dumps(jobs) == json.dumps(read(replay/"requests.json")["jobs"]), "d16_replay_binding")
    batch = read(ROOT/D15.manifest)
    spec = remote_spec(ROOT)
    require(spec == batch["renderer_spec"] and program_sha() == batch["renderer_program_sha256"],
            "d16_historical_renderer")
    workers = set()
    for row in batch["roster"]:
        ch = read(ROOT/batch["private_output"]/"tasks"/row["run_id"]/"renderer_release.json")
        require(ch["identity"]["tokenizer_identity_hash"] == digest(identity_projection(spec))
                and ch["worker_expected_sha"] == ch["identity"]["worker_process_identity_sha256"],
                "d16_history_identity")
        workers.add(ch["worker_expected_sha"])
    worker, = workers
    require(bool(worker), "d16_worker_absent")
    return jobs, spec, worker


def measure(path: Path, spec: dict, worker: str, probes: list, jobs: list) -> None:
    failure = CandidateAuditFailure()
    started = time.monotonic()
    lease = RemoteMeterLease(root=ROOT, directory=path.parent/path.stem, spec=spec, mode="AUDIT",
                             worker_expected_sha=worker, remaining=lambda: STARTUP_SECONDS-(time.monotonic()-started))
    try:
        lease.start().calibrate(probes)
        for job in jobs:
            lease.measure(job["wire"])
    except BaseException as exc:
        failure.set_primary(exc, "d16_cpu_renderer")
        raise
    finally:
        failure.attempt("cpu.close", lease.close)
        channel = failure.attempt("cpu.receipt", lease.receipt)
        failure.attempt("persist:cpu", lambda: write_new(path, dict(channel=channel, primary=failure.primary,
                                                                    secondary=failure.audit_errors)))
        failure.raise_if_failed()


def reconcile(path: Path, spec: dict, worker: str, probes: list, jobs: list) -> tuple[dict, list]:
    record = read(path)
    ch = record["channel"]
    ledger = verify_renderer_accounting(ch, [])
    require(record["primary"] is None and record["secondary"] == [] and ch["synthetic_fixture"] is False
            and ch["hello"]["mode"] == "AUDIT" and ch["worker_expected_sha"] == worker
            and ch["identity"] == ch["hello"]["identity"]
            and ch["spec_sha256"] == digest(spec) and ch["program_sha256"] == program_sha()
            and ch["identity"]["tokenizer_identity_hash"] == digest(identity_projection(spec))
            and ch["hello"]["loaded"]["files"] == spec["files"]
            and ledger["live_RPC"] == len(jobs), "d16_channel_binding")
    records = ch["measurement_records"]
    for probe, item in zip(probes, records[:17], strict=True):
        response = item["response"]
        require(probe["wire_hash"] == response["wire_hash"]
                and (probe["expected"] is None or response["prompt_tokens"] == probe["expected"])
                and all(probe.get("expected_"+k, response[k]) == response[k]
                        for k in ("token_ids_sha256", "rendered_utf8_sha256")), "d16_calibration")
    rows = []
    for item, job in zip(records[17:], jobs, strict=True):
        response = item["response"]
        tokens = response["prompt_tokens"]
        require(0 < tokens and response["wire_hash"] == job["new_hash"] == wire_hash(job["wire"])
                and json.dumps(item["request"]["wire"]) == json.dumps(job["wire"]), "d16_measured_input")
        rows.append(dict(**{k: v for k, v in job.items() if k != "wire"}, new_tokens=tokens,
                         headroom=LIMIT-tokens, token_ids_sha256=response["token_ids_sha256"],
                         rendered_utf8_sha256=response["rendered_utf8_sha256"]))
    return dict(receipt_sha256=sha(path), clean_close=True, accounting=ledger), rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tests", type=Path, required=True)
    parser.add_argument("--measure", action="store_true", help="Open two serial CPU SSH leases once")
    args = parser.parse_args()
    os.umask(0o077)
    if not args.measure:
        sys.addaudithook(offline_guard)
    tests = args.tests.resolve()
    require(tests.parent == ROOT/"runs/phase2_p2_d16_offline", "d16_private_directory")
    jobs, spec, worker = sealed_inputs(tests)
    probes = calibration_jobs(ROOT)
    folder = tests/"cpu"
    if args.measure:
        folder.mkdir(exist_ok=False)
    channels, rows = {}, []
    for role, size in ROLES.items():
        group = [job for job in jobs if job["role"] == role]
        require(len(group) == size, "d16_channel_size")
        path = folder/(role+".json")
        if args.measure:
            measure(path, spec, worker, probes, group)
        channels[role], results = reconcile(path, spec, worker, probes, group)
        rows.extend(results)
    passed = all(row["headroom"] >= 0 and row["new_tokens"] < row["old_tokens"] for row in rows)
    result = dict(stage=D16Offline.stage, scope="CPU_AUDIT_ONLY", status="PASS" if passed else "BLOCKED",
                  replay_sha256=sha(tests/"replay/offline.json"), spec_sha256=digest(spec),
                  tokenizer_identity_hash=digest(identity_projection(spec)), worker_process_identity_sha256=worker,
                  chat_template_sha256=spec["chat_template_sha256"], renderer_sha256=program_sha(),
                  versions=spec["versions"], independent_server_attestation=False, research_dataset_eligible=False,
                  context_window=CONTEXT_WINDOW, output_reserve=OUTPUT_RESERVE, safety_margin=SAFETY_MARGIN,
                  input_limit=LIMIT, channels=channels, rows=rows, real_qwen_calls=0, HTTP=0, production_nonce_claims=0)
    if args.measure:
        write_new(folder/"summary.json", result)
    else:
        require(read(folder/"summary.json") == result, "d16_summary_mismatch")
    print(json.dumps(dict(status=result["status"], measured=len(rows), minimum_headroom=min(r["headroom"] for r in rows))))
    require(passed, "d16_window_or_reduction")


if __name__ == "__main__":
    main()
