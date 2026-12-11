"""Consume a pinned CPU rendering observation for the frozen historical wires only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from .context_budget import ContextMeter, render_hash
from .identity_observation import checked_json, checked_path, OBSERVATION

MEASUREMENT = "docs/phase2/audits/p2_d10c5_cpu_measurement_20261211.json"
MEASUREMENT_SHA256 = "b78201f1ea31d558615976e1cea569698bd82188dc1009aa115e2c51c993c616"


def measurement_jobs(inputs) -> list[dict]:
    jobs = [dict(name=f"calibration/{i:02}", wire=wire, wire_hash=render_hash(wire),
                 expected_prompt_tokens=count) for i,(wire,count) in enumerate(inputs.calibration,1)]
    jobs.extend(dict(name="option/"+name, wire=wire, wire_hash=render_hash(wire)) for name,wire in (
        ("legacy",inputs.legacy), ("option_a",inputs.option_a), ("option_b",inputs.option_b)))
    for variant, stages in inputs.components.items():
        jobs.extend(dict(name="component/"+variant+"/"+name, wire=wire, wire_hash=render_hash(wire))
                    for name,wire in stages.items())
    return jobs


def load_cpu_meter(root: Path, measurement: Path) -> ContextMeter:
    """No SSH is performed here. Unmeasured or changed inputs always fail closed."""
    from .c4_replay import historical_inputs, historical_tokenizer_identity

    root = root.resolve()
    expected_path = checked_path(root, MEASUREMENT)
    if measurement.absolute() != expected_path.absolute():
        raise ValueError("unpinned_CPU_measurement")
    doc = checked_json(expected_path, MEASUREMENT_SHA256)
    if (doc["measurement_scope"] != "FROZEN_HISTORICAL_WIRES_ONLY"
            or doc["new_live_input_supported"] is not False
            or doc["independent_server_attestation"] is not False
            or doc["future_live_worker_preflight_required"] is not True):
        raise ValueError("CPU_measurement_trust_scope")
    profile = historical_tokenizer_identity(root, identity_observation=root/OBSERVATION)
    inputs = historical_inputs(root)
    jobs = measurement_jobs(inputs)
    members = doc["artifact_members"]
    for name, spec in members.items():
        raw = checked_path(root,name).read_bytes()
        if len(raw) != spec["size_bytes"] or hashlib.sha256(raw).hexdigest() != spec["sha256"]:
            raise ValueError("CPU_measurement_artifact_hash")
    directory = checked_path(root,doc["measurement_directory"])
    def read(name):
        path = directory/name
        return checked_json(path,members[path.relative_to(root).as_posix()]["sha256"])
    packet, receipt, observed = read("inputs.json"), read("ssh_receipt.json"), read("stdout.raw")
    if (packet["profile"] != profile or packet["jobs"] != jobs
            or any(render_hash(actual["wire"]) != expected["wire_hash"]
                   for actual,expected in zip(packet["jobs"],jobs,strict=True))):
        raise ValueError("CPU_measurement_input_binding")
    connections = 0
    for name in doc["ssh_receipts"]:
        connection = checked_json(checked_path(root,name),members[name]["sha256"])
        if (type(connection["ssh_attempts"]) is not int or connection["ssh_attempts"] != 1
                or connection["automatic_retries"] != 0):
            raise ValueError("CPU_measurement_connection_accounting")
        connections += connection["ssh_attempts"]
    if type(doc["ssh_connections"]) is not int or doc["ssh_connections"] != connections:
        raise ValueError("CPU_measurement_connection_accounting")
    for field,name in (("input_sha256","inputs.json"),("program_sha256","remote_program.py"),
                       ("stdout_sha256","stdout.raw"),("stderr_sha256","stderr.raw")):
        if receipt[field] != members[(directory/name).relative_to(root).as_posix()]["sha256"]:
            raise ValueError("CPU_measurement_receipt_binding")
    if (receipt["exit_code"] != 0 or receipt["ssh_attempts"] != 1 or receipt["automatic_retries"] != 0
            or receipt["ssh_alias"] != "risk-agent-remote" or receipt["strict_host_key_checking"] is not True
            or receipt["clear_all_forwardings"] is not True
            or any(receipt[k] != 0 for k in ("http_requests","model_requests","gpu_commands","dependency_downloads"))):
        raise ValueError("CPU_measurement_SSH_boundary")
    log = (directory/"ssh_client.log").read_text(errors="replace")
    if 'using "publickey"' not in log or "is known and matches the " not in log:
        raise ValueError("CPU_measurement_SSH_authentication")
    required_checks = {"process_unchanged","assets_unchanged","renderer_metadata_unchanged",
                       "model_libraries_not_imported","cuda_not_initialized","cuda_hidden",
                       "network_and_non_temp_file_writes_guarded","temporary_directory_removed"}
    if (observed["status"] != "CALIBRATED" or observed["calibration_matches"] is not True
            or type(observed["calibration_requests"]) is not int or observed["calibration_requests"] != 12
            or not required_checks <= observed["checks"].keys()
            or any(observed["checks"][k] is not True for k in required_checks)
            or observed["independent_server_attestation"] is not False
            or observed["future_live_worker_preflight_required"] is not True):
        raise ValueError("CPU_measurement_calibration_or_cleanup_unverified")
    if (observed["input_sha256"] != receipt["input_sha256"]
            or observed["worker_process_identity_sha256"] != profile["worker_process_identity_sha256"]
            or observed["worker_id"] != profile["worker_id"] or observed["model_id"] != profile["model_id"]
            or observed["files"] != profile["files"]
            or any(observed["versions"][k] != v for k,v in profile["versions"].items())
            or observed["versions"]["vllm"] != "0.34.0"
            or observed["runtime_executable"] != packet["worker"]["argv_python"]
            or observed["chat_template_sha256"] != profile["chat_template_sha256"]
            or observed["content_format"] != profile["content_format"]
            or observed["renderer_settings"] != dict(add_generation_prompt=True,return_dict=False,
                                                     local_files_only=True,trust_remote_code=False)
            or any(observed[k] != 0 for k in ("http_requests","model_requests","gpu_commands",
                                            "dependency_downloads","persistent_remote_files_written"))):
        raise ValueError("CPU_measurement_identity_or_renderer_mismatch")
    rows = observed["measurements"]
    if len(rows) != len(jobs) or [r["name"] for r in rows] != [j["name"] for j in jobs]:
        raise ValueError("CPU_measurement_job_membership")
    counts, calibration = {}, []
    for row, job in zip(rows,jobs,strict=True):
        count, key = row["prompt_tokens"], row["wire_hash"]
        if (key != job["wire_hash"] or type(count) is not int or count < 0
                or any(not re.fullmatch(r"[0-9a-f]{64}",row[k]) for k in
                       ("rendered_utf8_sha256","token_ids_sha256"))):
            raise ValueError("CPU_measurement_wire_or_count")
        if key in counts and counts[key] != count:
            raise ValueError("CPU_measurement_conflicting_count")
        counts[key] = count
        if "expected_prompt_tokens" in job:
            expected = job["expected_prompt_tokens"]
            if (type(row["expected_prompt_tokens"]) is not int or row["expected_prompt_tokens"] != expected
                    or count != expected or row["matches_history"] is not True):
                raise ValueError("CPU_measurement_historical_count_mismatch")
            calibration.append((key,expected,count))
    def count(wire):
        key = render_hash(wire)
        if key not in counts:
            raise ValueError("wire_not_in_calibrated_historical_CPU_measurement")
        return counts[key]
    identity = hashlib.sha256(json.dumps(profile,sort_keys=True).encode()).hexdigest()
    return ContextMeter(identity,count,True,True,tuple(calibration),
        dict(scope="FROZEN_HISTORICAL_WIRES_ONLY",backend="PINNED_SSH_CPU_RENDER",
             measurement_sha256=MEASUREMENT_SHA256,ssh_connections=doc["ssh_connections"],
             new_live_input_supported=False))
