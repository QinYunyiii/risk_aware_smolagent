"""Verify the actual CPU calibration evidence offline, including rehashed corruption."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace as NS

import pytest

from risk_agent_epr.integration import cpu_calibration as cpu, c4_replay
from risk_agent_epr.integration.context_budget import ContextBlocked
from risk_agent_epr.integration.identity_observation import OBSERVATION

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_actual_CPU_receipt_reproduces_all_twelve_counts_and_window():
    meter = cpu.load_cpu_meter(ROOT,ROOT/cpu.MEASUREMENT)
    inputs = c4_replay.historical_inputs(ROOT)
    assert len(meter.calibration_records) == 12
    assert all(expected == actual for _,expected,actual in meter.calibration_records)
    assert c4_replay.measure_options(inputs,meter)["option_b"] == 4199
    window = meter.inspect(inputs.option_b)
    assert window["prompt_tokens"] + window["output_reserve"] + window["safety_margin"] == 5735
    assert window["measurement_scope"] == "FROZEN_HISTORICAL_WIRES_ONLY"
    assert not meter.measurement_evidence["new_live_input_supported"]
    changed = copy.deepcopy(inputs.option_b)
    content = changed["messages"][-1]["content"]
    if isinstance(content,list):content[0]["text"] += " additional unmeasured input"
    else:changed["messages"][-1]["content"] += " additional unmeasured input"
    with pytest.raises(ContextBlocked):
        meter.inspect(changed)


@pytest.fixture
def copied_evidence(tmp_path,monkeypatch):
    doc = ROOT/cpu.MEASUREMENT;target = tmp_path/cpu.MEASUREMENT
    target.parent.mkdir(parents=True);shutil.copyfile(doc,target)
    spec = read(doc)
    for name in spec["artifact_members"]:
        path = tmp_path/name;path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,path)
    profile = c4_replay.historical_tokenizer_identity(ROOT,identity_observation=ROOT/OBSERVATION)
    inputs = c4_replay.historical_inputs(ROOT)
    monkeypatch.setattr(c4_replay,"historical_tokenizer_identity",lambda *a,**kw:profile)
    monkeypatch.setattr(c4_replay,"historical_inputs",lambda *a:inputs)
    return tmp_path,target,tmp_path/spec["measurement_directory"]


@pytest.mark.parametrize("fault",["self_pinned_doc","raw_hash","unregistered_path","symlink"])
def test_CPU_measurement_cannot_be_replaced_by_a_caller(copied_evidence,fault):
    root,doc,directory = copied_evidence
    if fault == "self_pinned_doc":
        value = read(doc);value["context_tokens"]["option_b"] = 1;doc.write_text(json.dumps(value))
    elif fault == "raw_hash":(directory/"stdout.raw").write_text("{}")
    elif fault == "unregistered_path":
        other = doc.with_name("caller_measurement.json");shutil.copyfile(doc,other);doc = other
    else:
        raw = directory/"stdout.raw";target = raw.with_name("moved.raw");raw.rename(target);raw.symlink_to(target.name)
    with pytest.raises(ValueError):cpu.load_cpu_meter(root,doc)


def rebind(root,doc,directory,monkeypatch):
    value = read(doc)
    receipt_path = directory/"ssh_receipt.json";receipt = read(receipt_path)
    receipt["stdout_sha256"] = sha(directory/"stdout.raw")
    receipt["input_sha256"] = sha(directory/"inputs.json")
    receipt_path.write_text(json.dumps(receipt))
    for name,spec in value["artifact_members"].items():
        path = root/name;spec.update(sha256=sha(path),size_bytes=path.stat().st_size)
    doc.write_text(json.dumps(value))
    monkeypatch.setattr(cpu,"MEASUREMENT_SHA256",sha(doc))


@pytest.mark.parametrize("fault",["actual_count","wire","missing","duplicate","render_hash","cleanup","cuda",
    "asset","version","process","template","return_dict","ssh_exit","program_binding","input",
    "input_key_order","connections","conflicting_count","scope","gpu"])
def test_CPU_measurement_rejects_rehashed_semantic_corruption(copied_evidence,monkeypatch,fault):
    root,doc,directory = copied_evidence
    raw_path = directory/"stdout.raw";raw = read(raw_path)
    first = raw["measurements"][0]
    if fault == "actual_count":first["prompt_tokens"] += 1
    elif fault == "wire":first["wire_hash"] = "0" * 64
    elif fault == "missing":raw["measurements"].pop()
    elif fault == "duplicate":raw["measurements"][-1] = copy.deepcopy(first)
    elif fault == "render_hash":first["rendered_utf8_sha256"] = "invalid"
    elif fault == "cleanup":raw["checks"]["temporary_directory_removed"] = False
    elif fault == "cuda":raw["checks"]["cuda_not_initialized"] = False
    elif fault == "asset":raw["files"]["tokenizer.json"] = "0" * 64
    elif fault == "version":raw["versions"]["transformers"] = "different"
    elif fault == "process":raw["worker_process_identity_sha256"] = "0" * 64
    elif fault == "template":raw["chat_template_sha256"] = "0" * 64
    elif fault == "return_dict":raw["renderer_settings"]["return_dict"] = True
    elif fault in ("ssh_exit","program_binding"):
        p = directory/"ssh_receipt.json";receipt = read(p)
        receipt["exit_code" if fault == "ssh_exit" else "program_sha256"] = 1 if fault == "ssh_exit" else "0" * 64
        p.write_text(json.dumps(receipt))
    elif fault in ("input","input_key_order"):
        p = directory/"inputs.json";packet = read(p)
        if fault == "input":packet["jobs"][0]["wire"]["messages"][0]["content"] = "changed"
        else:
            tools = packet["jobs"][0]["wire"]["tools"];tools[0] = dict(reversed(list(tools[0].items())))
        p.write_text(json.dumps(packet))
    elif fault in ("connections","scope"):
        value = read(doc)
        if fault == "connections":value["ssh_connections"] += 1
        else:value["new_live_input_supported"] = True
        doc.write_text(json.dumps(value))
    elif fault == "conflicting_count":next(r for r in raw["measurements"] if r["name"] == "option/legacy")["prompt_tokens"] += 1
    elif fault == "gpu":raw["gpu_commands"] = 1
    raw_path.write_text(json.dumps(raw));rebind(root,doc,directory,monkeypatch)
    with pytest.raises(ValueError):cpu.load_cpu_meter(root,doc)


@pytest.mark.parametrize("fault",["success","engineering_failure","ambiguous_backend"])
def test_actual_CPU_calibration_does_not_bypass_engineering_acceptance(tmp_path,monkeypatch,capsys,fault):
    from test_p2_d10c5_acceptance import audit
    freeze = tmp_path/"freeze.json";freeze.write_text("{}")
    args = NS(tests=tmp_path,freeze=freeze,bundle=tmp_path if fault == "ambiguous_backend" else None,
              profile=None,profile_sha256=None,identity_observation=None,cpu_measurement=ROOT/cpu.MEASUREMENT)
    monkeypatch.setattr(audit.argparse.ArgumentParser,"parse_args",lambda self:args)
    def evidence(*args):
        if fault == "engineering_failure":raise ValueError("failed_JUnit")
        return {"engineering_checks":"PASS"}
    monkeypatch.setattr(audit,"test_evidence",evidence)
    audit.main();report = json.loads(capsys.readouterr().out)
    if fault == "success":
        assert report["status"] == "C5_OFFLINE_REPAIR_PASS_AWAITING_NEW_LIVE_AUTHORIZATION"
        assert report["option_b_window"]["prompt_tokens"] == 4199
        assert report["real_network_requests"] == 6 and report["real_http_requests"] == 0
        assert report["context_measurement_evidence"]["new_live_input_supported"] is False
    else:assert report["status"] == "BLOCKED"
