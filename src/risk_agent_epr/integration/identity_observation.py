"""Pinned SSH continuity evidence for historical CPU-only tokenizer calibration."""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path

from risk_agent.intervention.operator_trust_store import unique_object

OBSERVATION = "docs/phase2/audits/p2_d10c5_worker0_identity_20261211.json"
OBSERVATION_SHA256 = "edf920435d8f40b8401e40a8e221cf02601398fd2c575555932ae65b67a2a3f1"


def checked_path(root: Path, name: str) -> Path:
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise ValueError("identity_evidence_path_escape")
    path = root / relative
    if not path.resolve().is_relative_to(root.resolve()) or any(
            p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(root)):
        raise ValueError("identity_evidence_symlink_or_escape")
    return path


def checked_json(path: Path, expected_sha: str) -> dict:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise ValueError("identity_evidence_hash_mismatch")
    value = json.loads(raw, object_pairs_hook=unique_object)
    if not isinstance(value, dict):
        raise ValueError("identity_evidence_object_required")
    return value


def observation_profile(root: Path, observation: Path, prepared: dict, refreshed: dict) -> dict:
    """Require a code-pinned observation and its original, hash-bound SSH records.

    This supports historical continuity, not independent signed attestation.
    No caller-supplied profile digest can substitute for this trust anchor.
    """
    root = root.resolve()
    expected_path = checked_path(root, OBSERVATION)
    if observation.absolute() != expected_path.absolute():
        raise ValueError("unpinned_worker_identity_observation")
    doc = checked_json(expected_path, OBSERVATION_SHA256)
    if (doc["independent_signed_server_attestation"] is not False
            or doc["future_live_gate_current_worker_preflight_required"] is not True):
        raise ValueError("identity_observation_trust_scope")
    manifest_spec = doc["private_evidence_manifest"]
    manifest_path = checked_path(root, manifest_spec["path"])
    manifest = checked_json(manifest_path, manifest_spec["sha256"])
    evidence_root = manifest_path.parent
    members = manifest["members"]
    if len(members) != manifest_spec["members"]:
        raise ValueError("identity_evidence_membership")
    for name, spec in members.items():
        path = checked_path(evidence_root, name)
        raw = path.read_bytes()
        if len(raw) != spec["size_bytes"] or hashlib.sha256(raw).hexdigest() != spec["sha256"]:
            raise ValueError("identity_evidence_member_hash_mismatch")
    records = {}
    for prefix in ("", "details/"):
        def load(name: str) -> dict:
            relative = prefix + name
            return checked_json(checked_path(evidence_root, relative), members[relative]["sha256"])
        receipt, observed = load("ssh_receipt.json"), load("stdout.raw")
        if (receipt["exit_code"] != 0 or receipt["ssh_attempts"] != 1
                or receipt["automatic_retries"] != 0 or receipt["ssh_alias"] != "risk-agent-remote"
                or receipt["strict_host_key_checking"] is not True
                or receipt["clear_all_forwardings"] is not True or observed["status"] != "OBSERVED"
                or any(receipt[k] != 0 for k in ("http_requests", "model_requests", "gpu_commands"))):
            raise ValueError("identity_SSH_receipt_invalid")
        for field, name in (("program_sha256", "remote_inspection.py"),
                            ("stdout_sha256", "stdout.raw"), ("stderr_sha256", "stderr.raw")):
            if receipt[field] != members[prefix + name]["sha256"]:
                raise ValueError("identity_SSH_receipt_binding")
        records[prefix] = observed
    observed, details = records[""], records["details/"]
    worker = observed["worker"]
    for historical in (prepared, refreshed):
        if any(worker[k] != historical[k] for k in ("worker_id", "pid", "hostname", "uid",
                "process_start_ticks", "process_start_time", "deployment_id", "model_id", "model_path")):
            raise ValueError("identity_historical_worker_mismatch")
        if worker["process_identity_sha256"] != historical["worker_process_identity_sha256"]:
            raise ValueError("identity_historical_process_mismatch")
    if (worker["worker_id"] != "worker-0" or worker["model_id"] != "Qwen/Qwen3-8B"
            or details["process_identity_sha256"] != worker["process_identity_sha256"]
            or worker["ownership_verified"] is not True or worker["listener_owned"] is not True
            or details["process_unchanged"] is not True
            or not all(observed["checks"].values())):
        raise ValueError("identity_worker_continuity_unverified")
    if any(details["flags"][name] for name in ("--chat-template", "--chat-template-content-format",
            "--tokenizer", "--trust-remote-code", "--skip-tokenizer-init")):
        raise ValueError("identity_unreviewed_tokenizer_override")
    started_ns = int(datetime.fromisoformat(worker["process_start_time"]).timestamp() * 1e9)
    assets = observed["tokenizer"]["files"]
    if not {"tokenizer.json", "tokenizer_config.json"} <= assets.keys():
        raise ValueError("identity_tokenizer_assets_missing")
    if any(max(r["stat"]["st_mtime_ns"], r["stat"]["st_ctime_ns"]) > started_ns for r in assets.values()):
        raise ValueError("identity_tokenizer_asset_newer_than_process")
    config_record = assets["tokenizer_config.json"]
    if hashlib.sha256(config_record["text"].encode()).hexdigest() != config_record["sha256"]:
        raise ValueError("identity_tokenizer_config_content_hash")
    template = json.loads(config_record["text"], object_pairs_hook=unique_object)["chat_template"]
    effective = observed["effective_template"]
    if (not isinstance(template, str) or effective["source"] != "tokenizer_config.json#chat_template"
            or effective["text"] != template
            or hashlib.sha256(template.encode()).hexdigest() != effective["sha256"]):
        raise ValueError("identity_effective_template_mismatch")
    marker = f"(APIServer pid={worker['pid']})"
    if not any(marker in row["line"] and "content format to be 'string'" in row["line"]
               for row in details["template_format_log_observations"]):
        raise ValueError("identity_content_format_unverified")
    versions = {}
    for package in ("vllm", "transformers", "tokenizers", "jinja2"):
        distributions = observed["runtime"]["packages"][package]["distributions"]
        if len(distributions) != 1:
            raise ValueError("identity_renderer_distribution_ambiguous")
        distribution = distributions[0]
        if max(distribution["metadata"][k] for k in ("mtime_ns", "ctime_ns")) > started_ns:
            raise ValueError("identity_renderer_newer_than_process")
        if distribution["version"] != doc["versions"][package]:
            raise ValueError("identity_renderer_version_binding")
        versions[package] = distribution["version"]
    if not details["startup_log_versions"] or any(
            r["version"] != versions["vllm"] for r in details["startup_log_versions"]):
        raise ValueError("identity_vllm_startup_version_mismatch")
    if (int(worker["selected_arguments"]["--max-model-len"]) != 8192
            or doc["tokenizer"]["content_format"] != "string"
            or doc["tokenizer"]["effective_chat_template"]["sha256"] != effective["sha256"]
            or any(doc["tokenizer"]["files"][name]["sha256"] != rec["sha256"] for name, rec in assets.items())):
        raise ValueError("identity_observation_summary_binding")
    return dict(worker_id=worker["worker_id"], model_id=worker["model_id"],
                worker_process_identity_sha256=worker["process_identity_sha256"],
                files={name:rec["sha256"] for name, rec in assets.items()},
                versions={k:v for k,v in versions.items() if k != "vllm"}, content_format="string",
                chat_template_source=effective["source"], chat_template_sha256=effective["sha256"])
