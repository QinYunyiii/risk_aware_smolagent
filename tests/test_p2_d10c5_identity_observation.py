"""Pinned real identity evidence, offline tamper checks; no server connections."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace as NS

import pytest

from risk_agent_epr.integration import identity_observation as identity
from risk_agent_epr.integration.c4_replay import RUN, historical_tokenizer_identity

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def historical():
    run = ROOT / RUN
    return (read(run / "preflight/epoch_01/prepare/stdout.raw")["metadata"],
            read(next(run.glob("preflight/epoch_01/*/refresh/stdout.raw")))["metadata"])


@pytest.fixture
def evidence(tmp_path):
    doc = ROOT / identity.OBSERVATION
    copied = tmp_path / identity.OBSERVATION
    copied.parent.mkdir(parents=True)
    shutil.copyfile(doc, copied)
    manifest = Path(read(doc)["private_evidence_manifest"]["path"])
    shutil.copytree((ROOT / manifest).parent, (tmp_path / manifest).parent)
    return tmp_path, copied, (tmp_path / manifest).parent


def test_explicit_pinned_continuity_observation_matches_historical_worker():
    before = sha(ROOT / RUN / "artifact_manifest.json")
    profile = historical_tokenizer_identity(ROOT, identity_observation=ROOT / identity.OBSERVATION)
    assert profile["worker_id"] == "worker-0" and profile["model_id"] == "Qwen/Qwen3-8B"
    assert profile["versions"] == {"transformers":"5.22.2", "tokenizers":"0.23.3", "jinja2":"3.1.6"}
    assert profile["content_format"] == "string"
    assert set(profile["files"]) == {"tokenizer.json", "tokenizer_config.json", "vocab.json", "merges.txt"}
    assert before == sha(ROOT / RUN / "artifact_manifest.json")


@pytest.mark.parametrize("fault", ["self_pinned_document", "raw_hash", "unregistered_path", "symlink"])
def test_caller_cannot_substitute_identity_evidence(evidence, fault):
    root, doc, private = evidence
    if fault == "self_pinned_document":
        value = read(doc);value["versions"]["transformers"] = "caller-selected"
        doc.write_text(json.dumps(value))
    elif fault == "raw_hash":
        (private / "stdout.raw").write_text("{}")
    elif fault == "unregistered_path":
        other = doc.with_name("caller_identity.json");shutil.copyfile(doc, other);doc = other
    else:
        raw = private / "stdout.raw";target = private / "moved.raw"
        raw.rename(target);raw.symlink_to(target.name)
    with pytest.raises(ValueError):
        identity.observation_profile(root, doc, *historical())


def rebind_test_fixture(root, doc, private, monkeypatch):
    """Model a newly trusted fixture so semantic checks run beyond outer hashes."""
    manifest_path = private / "evidence_manifest.json"
    manifest = read(manifest_path)
    for prefix in ("", "details/"):
        receipt_path = private / prefix / "ssh_receipt.json"
        receipt = read(receipt_path)
        receipt["stdout_sha256"] = sha(private / prefix / "stdout.raw")
        receipt_path.write_text(json.dumps(receipt))
    for name, spec in manifest["members"].items():
        path = private / name
        spec.update(sha256=sha(path), size_bytes=path.stat().st_size)
    manifest_path.write_text(json.dumps(manifest))
    value = read(doc);value["private_evidence_manifest"]["sha256"] = sha(manifest_path)
    doc.write_text(json.dumps(value))
    monkeypatch.setattr(identity, "OBSERVATION_SHA256", sha(doc))


@pytest.mark.parametrize("fault", ["worker", "process", "receipt", "program_binding", "template",
    "format", "asset_time", "renderer_time", "distribution", "version", "window", "override",
    "trust_scope", "historical_process"])
def test_identity_binding_rejects_rehashed_semantic_corruption(evidence, monkeypatch, fault):
    root, doc, private = evidence
    main_path, details_path = private / "stdout.raw", private / "details/stdout.raw"
    main, details = read(main_path), read(details_path)
    if fault == "worker": main["worker"]["pid"] += 1
    elif fault == "process": details["process_identity_sha256"] = "0" * 64
    elif fault == "receipt":
        path = private / "ssh_receipt.json";value = read(path);value["exit_code"] = 1;path.write_text(json.dumps(value))
    elif fault == "program_binding":
        path = private / "ssh_receipt.json";value = read(path);value["program_sha256"] = "0" * 64;path.write_text(json.dumps(value))
    elif fault == "template": main["effective_template"]["text"] += "different"
    elif fault == "format": details["template_format_log_observations"] = []
    elif fault == "asset_time": main["tokenizer"]["files"]["tokenizer.json"]["stat"]["st_ctime_ns"] = 10**20
    elif fault == "renderer_time": main["runtime"]["packages"]["tokenizers"]["distributions"][0]["metadata"]["ctime_ns"] = 10**20
    elif fault == "distribution": main["runtime"]["packages"]["tokenizers"]["distributions"] *= 2
    elif fault == "version": main["runtime"]["packages"]["tokenizers"]["distributions"][0]["version"] = "wrong"
    elif fault == "window": main["worker"]["selected_arguments"]["--max-model-len"] = "131072"
    elif fault == "override": details["flags"]["--chat-template"] = True
    elif fault == "trust_scope":
        value = read(doc);value["independent_signed_server_attestation"] = True;doc.write_text(json.dumps(value))
    main_path.write_text(json.dumps(main));details_path.write_text(json.dumps(details))
    rebind_test_fixture(root, doc, private, monkeypatch)
    prepared, refreshed = historical()
    if fault == "historical_process":
        refreshed = copy.deepcopy(refreshed);refreshed["worker_process_identity_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        identity.observation_profile(root, doc, prepared, refreshed)


@pytest.mark.parametrize("fault", ["success", "missing", "wire", "expected", "actual", "duplicate"])
def test_audit_binds_each_calibration_record_to_the_archived_request(tmp_path, monkeypatch, capsys, fault):
    from test_p2_d10c5_acceptance import audit
    from risk_agent_epr.integration.context_budget import ContextMeter, render_hash
    records = [(render_hash(w), n, n) for w,n in audit.historical_inputs(ROOT).calibration]
    if fault == "missing": records.pop()
    elif fault == "wire": records[0] = ("0" * 64, *records[0][1:])
    elif fault == "expected": records[0] = (records[0][0], records[0][1] + 1, records[0][2] + 1)
    elif fault == "actual": records[0] = (*records[0][:2], records[0][2] + 1)
    elif fault == "duplicate": records[-1] = records[0]
    freeze = tmp_path / "freeze.json";freeze.write_text("{}")
    args = NS(tests=tmp_path,freeze=freeze,bundle=tmp_path,profile=tmp_path,profile_sha256=None,identity_observation=None)
    monkeypatch.setattr(audit.argparse.ArgumentParser, "parse_args", lambda self:args)
    monkeypatch.setattr(audit, "test_evidence", lambda *a:{"engineering_checks":"PASS"})
    meter = ContextMeter("SYNTHETIC_RENDERER", lambda _:6656, True, True, tuple(records))
    monkeypatch.setattr(audit, "meter_from_profile", lambda *a,**kw:meter)
    audit.main()
    report = json.loads(capsys.readouterr().out)
    if fault == "success":
        assert report["status"] == "C5_OFFLINE_REPAIR_PASS_AWAITING_NEW_LIVE_AUTHORIZATION"
        assert len(report["tokenizer_calibration"]) == 12
    else:
        assert report["status"] == "BLOCKED"
        assert "historical_request_calibration_binding_required" in report["reasons"]
