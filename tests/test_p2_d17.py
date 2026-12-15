"""D17 uses the full parent, synthetic SSH and SDK, local tools and the unchanged verifier."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from types import SimpleNamespace
import uuid

import pytest

from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.user_confirmed_admission import require_user_confirmation_witness
from risk_agent_epr.integration.d16_planner import D16PlanGenerator
from risk_agent_epr.live import d17, pilot_host, pilot_delegation as policy
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import D15, D17, planner_for, receipt_scope, sha
from risk_agent_epr.live.pilot import checked_size, batch_limits
from risk_agent_epr.live.pilot_analysis import verify_d15, extract_row, verify_scope, aggregate
import test_p2_d10c4_admission as original
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401
from test_p2_d10c7 import run_fixture
from test_p2_d11 import member
from test_p2_d15 import transport
from test_p2_d16 import finish, scripted_plan
from test_p2_pilot_delegation import marker, SETTINGS

pytestmark = pytest.mark.timeout(180)


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT, protocol=D17, code_freeze_commit="f"*40,
                           run_id="p2_d17_20261215T000000Z_abcdef01",
                           renderer_audit=read(ROOT/D15.manifest)["renderer_audit"])


def test_roster_changes_only_instances_and_epr_requests(batch):
    assert verify_d15(ROOT)["audited"] == 24
    assert d17.verify_d16(ROOT)["window"] == d17.D16_WINDOW
    previous = read(ROOT/D15.manifest)
    assert batch["previous_manifest_sha256"] == sha(ROOT/D15.manifest)
    assert {k for k in policy.CONTROLS if batch[k] != previous[k]} == {"prompt_hash"}
    assert checked_size(batch) == 24 and batch["batch_limits"] == batch_limits(24)
    assert planner_for(D17) is D16PlanGenerator and planner_for(D15) is not D16PlanGenerator
    for field in ("instance_parameter_n", "task_id", "fixture_hash"):
        assert {r["task"][field] for r in batch["roster"]}.isdisjoint(r["task"][field] for r in previous["roster"])
    for row, old in zip(batch["roster"], previous["roster"], strict=True):
        assert all(row[k] == old[k] for k in ("slot", "filter_index", "fault_type"))
        assert row["prompt_hashes"]["original_replan"] == old["prompt_hashes"]["original_replan"]
    validate_remote_manifest(ROOT, batch, protocol=D17)


@pytest.mark.parametrize("field", ["prompt", "final", "contract", "fault", "limit", "index", "order", "registry"])
def test_cannot_expand_scope(batch, field):
    b = deepcopy(batch)
    if field == "prompt":
        b["prompt_hash"] = "0"*64
    elif field == "final":
        b["roster"][0]["prompt_hashes"]["epr_final_answer"] = "0"*64
    elif field == "contract":
        b["epr_request_contract"]["tools"].append("read_csv")
    elif field == "fault":
        b["roster"][0]["filter_index"] = 2
    elif field == "limit":
        b["batch_limits"]["model_requests"] += 1
    elif field == "index":
        b["input_index_sha256"] = "0"*64
    elif field == "order":
        b["roster"].reverse()
    else:
        b["roster"][0]["tool_schema_hash"] = "0"*64
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, b, protocol=D17)
    if field != "registry":
        with pytest.raises(LiveAdmissionDenied):
            policy.bind(b, D17, "a"*64)


def test_legacy_delegation_cannot_authorize_d17(tmp_path):
    marker(tmp_path)
    path = tmp_path/policy.D15_POLICY
    path.write_text(json.dumps(policy.d15_record(tmp_path, policy.active_policy(tmp_path), "b"*64)))
    path.chmod(0o600)
    with pytest.raises(LiveAdmissionDenied, match="delegation_d17_absent"):
        policy.for_registration(tmp_path, D17)
    path.rename(tmp_path/policy.D17_POLICY)
    with pytest.raises(LiveAdmissionDenied, match="delegation_d17_scope"):
        policy.for_registration(tmp_path, D17)


def test_new_grants_and_revocation(tmp_path, monkeypatch, batch):
    marker(tmp_path)
    extra = tmp_path/policy.D17_POLICY
    record = policy.d17_record(tmp_path, policy.active_policy(tmp_path), "d"*64)
    extra.write_text(json.dumps(record))
    extra.chmod(0o600)
    b = deepcopy(batch)
    digest = policy.for_registration(tmp_path, D17)
    policy.bind(b, D17, digest)
    path = tmp_path/D17.manifest
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(b))
    with pytest.raises(LiveAdmissionDenied, match="new_registration"):
        policy.for_registration(tmp_path, D17)
    monkeypatch.setattr(pilot_host, "RemoteModelSettings", SimpleNamespace(from_yaml=lambda _: SETTINGS))
    monkeypatch.setattr(pilot_host, "secrets", SimpleNamespace(token_hex=lambda _: "fixture:"+uuid.uuid4().hex))
    grants, scope = pilot_host._confirmed(tmp_path, b, "b"*40, sha(path), None, D17.approval_prefix+"a"*16, protocol=D17)
    verify_scope(b, D17, scope, sha(path))
    assert len(grants) == len({g["nonce"] for g, _ in grants.values()}) == 24
    grant, witness = grants[b["roster"][0]["run_id"]]
    check = dict(scope_hash=receipt_scope(grant), now=datetime.now(timezone.utc))
    assert require_user_confirmation_witness(witness, **check)["delegation_sha256"] == digest
    extra.rename(extra.with_suffix(".disabled"))
    with pytest.raises(LiveAdmissionDenied):
        require_user_confirmation_witness(witness, **check)


def plan(messages, variant):
    msg = scripted_plan(messages)
    steps = msg.tool_calls[0].function.arguments["candidate"]["steps"]
    if variant == "missing_operation":
        steps[0].pop("operation")
    if variant == "extra_field":
        steps[0]["source"] = "data/a.csv"
    return msg


def simulate(tmp_path, monkeypatch, jobs, spec, variant):
    transport(monkeypatch, spec, block_final=variant == "final")
    monkeypatch.setattr(original, "final_from_observations", finish)
    return run_fixture(tmp_path, monkeypatch, jobs, variant, protocol=D17, candidate_factory=plan)


@pytest.mark.parametrize("slot", range(1, 25))
def test_full_transport(tmp_path, monkeypatch, jobs, batch, slot):
    spec = member(batch, slot)
    folder, epr, _ = simulate(tmp_path, monkeypatch, jobs, spec, "full")
    audit = audit_run(folder, expected_protocol=D17)
    row = extract_row(folder, spec, audit, protocol=D17)
    index = spec["filter_index"]
    assert row["filter_index"] == index and row["triggered_matching_faults"] == 1
    assert row["labels"] == {"CONTINUE": 1, "EPR": 1, "REPLAN": 1}
    assert epr["tool_attempts"] == (5 if slot % 2 else 4) - index
    assert epr["budget"]["steps_verified"] and epr["final_answer_requests"] == 1
    assert not audit["real_gate_pass"] and read(folder/"accounting.json")["real_qwen_calls"] == 0
    if slot == 1:
        assert aggregate(batch, [row])["overall"]["complete_binary_triples"] == 1
    providers = read(folder/"accounting.json")["providers"]
    planning, final = providers[2]["wire"]
    for wire in (planning, final):
        assert [t["function"]["name"] for t in wire["context_wire"]["tools"]] == d17.request_contract()["tools"]
    for i in (0, 1, 3):
        assert len(providers[i]["wire"][0]["context_wire"]["tools"]) > 2
    grant = read(folder/"parent_receipt.json")["grant"]
    schema = read(folder/"actual_dynamic_schema.json")["schema"]
    for key in ("tools", "messages"):
        changed = deepcopy([planning, final])
        changed[1]["context_wire"][key].reverse()
        with pytest.raises(LiveAdmissionDenied, match="d17_public_request"):
            d17.verify_requests(folder, grant, providers, schema, changed)


@pytest.mark.parametrize("variant", ["window", "final", "truncated", "missing_operation", "extra_field"])
def test_nonbinary(tmp_path, monkeypatch, jobs, batch, variant):
    _, epr, _ = simulate(tmp_path, monkeypatch, jobs, member(batch, 1), variant)
    expected = {"window": "BLOCKED_CONTEXT_BUDGET", "final": "BLOCKED_CONTEXT_BUDGET",
                "truncated": "TRUNCATED_OUTPUT"}.get(variant, "CANDIDATE_PARSE_FAILURE")
    assert epr["status"] == expected and epr["y"] is None
    assert epr["tool_attempts"] == (4 if variant == "final" else 0)
    assert epr["candidate_requests"] == int(variant != "window")
    assert epr["final_answer_requests"] == epr["correction_requests"] == 0
