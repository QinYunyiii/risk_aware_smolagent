"""Synthetic transport and local fixture only, including revocation and censored outcomes."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from itertools import combinations, product
import json
from types import SimpleNamespace
import uuid

import pytest

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.offline_provider import tool_message
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.user_confirmed_admission import require_user_confirmation_witness
from risk_agent_epr.live import d15, pilot_host, pilot_delegation as policy
from risk_agent_epr.live.c6_audit import audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.contracts import D14, D15, receipt_scope, sha
from risk_agent_epr.live.pilot import checked_size, batch_limits
from risk_agent_epr.live.pilot_analysis import aggregate, verify_d14, extract_row, verify_scope
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401
from test_p2_d10c7 import run_fixture
from test_p2_d11 import example, member
from risk_agent_epr.integration.fixtures import ordinary_client, public_context, fake_candidate
from risk_agent_epr.live.c6_audit import accounting_receipt
from risk_agent_epr.live.c6_results import strict_verdict
from risk_agent_epr.live.runner import SingleTaskRunner
from risk_agent.intervention.model_backed_runner import publish_manifest, write_json
import test_p2_d10c4_admission as original
from test_p2_pilot_delegation import marker, SETTINGS


@pytest.fixture(scope="module")
def batch():
    return manifest_remote(ROOT, protocol=D15, code_freeze_commit="f"*40,
                           run_id="p2_d15_20261215T000000Z_abcdef01",
                           renderer_audit=read(ROOT/D14.manifest)["renderer_audit"])


def test_exact_approval(batch):
    assert verify_d14(ROOT)["audited"] == 24
    previous = read(ROOT/D14.manifest)
    assert batch["previous_manifest_sha256"] == sha(ROOT/D14.manifest)
    assert {k for k in policy.CONTROLS if batch[k] != previous[k]} == {
        "source_eligibility", "evaluator_only_fault", "checkpoint"}
    assert checked_size(batch) == 24 and batch["batch_limits"] == batch_limits(24)
    assert batch["batch_limits"]["model_requests"] == 456
    factors = [(r["fault_type"], r["filter_index"], r["task"]["template_id"], d15.ROWS[r["slot"]-1])
               for r in batch["roster"]]
    for rows, width in [(factors[:12], 2), (factors[12:], 2), (factors, 3)]:
        for indices in combinations(range(4), width):
            counts = Counter(tuple(row[i] for i in indices) for row in rows)
            assert len(counts) == 2**width and set(counts.values()) == {3}
    validate_remote_manifest(ROOT, batch, protocol=D15)


@pytest.mark.parametrize("key", ["schedule", "assignment", "digest", "id", "input", "swap", "budget",
                                 "index", "prompt", "clock", "approval", "template", "history", "target", "sampling"])
def test_cannot_reassign_or_expand(batch, key):
    b = deepcopy(batch)
    first, second = b["roster"][:2]
    if key == "schedule":
        b["evaluator_only_fault"]["schedule"].reverse()
    elif key == "assignment":
        first["fault_type"] = d15.F2
    elif key == "target":
        first["filter_index"] = 2
    elif key == "sampling":
        b["checkpoint"]["sampling"]["skip_earlier_errors"] = True
    elif key == "digest":
        first["task"]["fault_config_hash"] = second["task"]["fault_config_hash"]
    elif key == "id":
        first["run_id"] = second["run_id"]
    elif key == "input":
        first["task"]["fixture_hash"] = second["task"]["fixture_hash"]
    elif key == "swap":
        b["roster"][:2] = [second, first]
    elif key == "budget":
        b["batch_limits"]["model_requests"] += 1
    elif key == "index":
        b["input_index_sha256"] = "e"*64
    elif key == "prompt":
        b["prompt_hash"] = "f"*64
    elif key == "clock":
        b["proposed_grant_validity_seconds"] += 1
    elif key == "approval":
        b["approval_received"] = True
    elif key == "template":
        first["task"]["template_id"] = second["task"]["template_id"]
    else:
        b["excluded_historical_task_ids"].append(first["task"]["task_id"])
    with pytest.raises(LiveAdmissionDenied):
        policy.bind(b, D15, "a"*64)


def test_base_policy_alone_never_authorizes_d15(tmp_path):
    marker(tmp_path)
    with pytest.raises(LiveAdmissionDenied, match="delegation_d15_absent"):
        policy.for_registration(tmp_path, D15)
    with pytest.raises(LiveAdmissionDenied, match="delegation_d14_absent"):
        policy.for_registration(tmp_path, D14)


@pytest.mark.parametrize("change", ["parent", "scope", "mode", "remove"])
def test_local_binding_and_revocation(tmp_path, monkeypatch, batch, change):
    base = marker(tmp_path)
    extra = tmp_path / policy.D15_POLICY
    record = policy.d15_record(tmp_path, policy.active_policy(tmp_path), "d"*64)
    extra.write_text(json.dumps(record))
    extra.chmod(0o600)
    b = deepcopy(batch)
    digest = policy.for_registration(tmp_path, D15)
    policy.bind(b, D15, digest)
    assert policy.active_policy(tmp_path) != digest
    path = tmp_path/D15.manifest
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(b))
    with pytest.raises(LiveAdmissionDenied, match="new_registration"):
        policy.for_registration(tmp_path, D15)
    monkeypatch.setattr(pilot_host, "RemoteModelSettings", SimpleNamespace(from_yaml=lambda _: SETTINGS))
    monkeypatch.setattr(pilot_host, "secrets", SimpleNamespace(token_hex=lambda _: "fixture:"+uuid.uuid4().hex))
    grants, scope = pilot_host._confirmed(tmp_path, b, "b"*40, sha(path), None, D15.approval_prefix+"a"*16, protocol=D15)
    verify_scope(b, D15, scope, sha(path))
    assert len(grants) == 24
    grant, witness = grants[b["roster"][0]["run_id"]]
    check = dict(scope_hash=receipt_scope(grant), now=datetime.now(timezone.utc))
    assert require_user_confirmation_witness(witness, **check)["delegation_sha256"] == digest
    if change == "parent":
        base.write_text(json.dumps(policy.policy_record(tmp_path, "b"*64)))
    elif change == "scope":
        extra.write_text(json.dumps({**record, "controls_sha256": policy.CONTROLS_SHA256}))
    elif change == "mode":
        extra.chmod(0o644)
    else:
        extra.rename(extra.with_suffix(".disabled"))
    with pytest.raises(LiveAdmissionDenied):
        require_user_confirmation_witness(witness, **check)


def test_triples_and_allocation(batch):
    values = list(product([0, 1], repeat=3)) + [(None, 1, 0), (0, None, 0), (), (0, 1, None)]
    rows = [dict(example(s, v), fault_type=s["fault_type"], filter_index=s["filter_index"],
                 triggered_matching_faults=int(bool(v)), source_reason="ELIGIBLE" if v else "NO_TRIGGER")
            for s, v in zip(batch["roster"], values)]
    result = aggregate(batch, rows)
    overall = result["overall"]
    assert (overall["allocated"], overall["sources"], overall["triggered"], overall["eligible"],
            overall["complete_binary_triples"]) == (24, 12, 11, 11, 8)
    assert overall["recovery"]["counts"] == {f"{i:03b}": 1 for i in range(8)}
    assert overall["recovery"]["control_failures"] == 4
    assert overall["comparisons"]["EPR_vs_REPLAN"]["n"] == 9
    assert all(g["sources"] == 6 and g["allocated"] == 12 for g in result["by_filter_index"].values())
    assert result["independent_recovery"]["positive_in_both_blocks"] is None
    rows[0]["triggered_matching_faults"] = 0
    with pytest.raises(LiveAdmissionDenied):
        aggregate(batch, rows)


@pytest.mark.parametrize("mutation", ["subset", "lost_duplicate", "reorder", "value", "result", "wrong_source"])
def test_dependency_chain(mutation):
    rows = [{"group": "a", "region": "north"}, {"group": "b", "region": "south"},
            {"group": "a", "region": "north"}]
    selected = [rows[0], rows[2]]
    history = [dict(tool_name="read_csv", tool_arguments={"path": "data/a.csv"}, tool_result=rows),
               dict(tool_name="filter_records", tool_arguments=dict(records=deepcopy(rows), column="region",
                    operator="eq", value="north"), tool_result=deepcopy(selected)),
               dict(tool_name="filter_records", tool_arguments=dict(records=deepcopy(selected)), tool_result=None)]
    assert d15.lineage(history, 2) == "ELIGIBLE"
    first = history[1]["tool_arguments"]["records"]
    if mutation == "result":
        history[1]["tool_result"].pop()
        with pytest.raises(LiveAdmissionDenied, match="public_relation"):
            d15.lineage(history, 2)
        return
    if mutation == "wrong_source":
        history[0]["tool_arguments"]["path"] = "data/b.csv"
    elif mutation == "subset":
        first.pop()
    elif mutation == "reorder":
        first[0], first[1] = first[1], first[0]
    elif mutation == "value":
        first[0]["group"] = "c"
    else:
        history[2]["tool_arguments"]["records"].pop()
    assert d15.lineage(history, 2) != "ELIGIBLE"


def scripted_plan(messages, variant):
    ctx=public_context(messages)
    visible=ctx['evidence']['current']
    reported=[e for e in visible if e['status']=='TOOL_REPORTED' and e['metric_semantics']=='records']
    filtered=[e for e in visible if e['status']=='PUBLIC_RELATION_CHECKED' and e['metric_semantics']=='filtered_records']
    msg=fake_candidate(messages)
    candidate=msg.tool_calls[0].function.arguments['candidate']
    steps=candidate['steps']
    keep=filtered[-1] if filtered else reported[-1]
    if filtered:
        region,=keep['source_scope']
        steps[:]=[s for s in steps if s.get('predicates')!=[region]]
    steps[0]['depends_on']=[keep['evidence_id']]
    for step in steps:
        step.pop('source',None)
        step.pop('obligation_ids',None)
    candidate['preserved_evidence_ids']=[e['evidence_id'] for e in reported+filtered]
    candidate['budget_estimate'].update(tool_attempts=len(steps),agent_steps=len(steps),wall_seconds=len(steps))
    return msg


def transport(monkeypatch, spec, *, block_final=False):
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *a, **kw: spec)
    fake = fixtures.FakeCPU

    def count(wire):
        if block_final and "final_answer" in str(wire["tool_choice"]):
            return 6657
        return 6656 if "epr_candidate_plan" in str(wire.get("tools")) else 3000

    monkeypatch.setattr(fixtures, "FakeCPU", lambda jobs: fake(jobs, count=count))


@pytest.mark.parametrize("slot", range(1, 25))
def test_full_sdk(tmp_path, monkeypatch, jobs, batch, slot):
    spec = member(batch, slot)
    transport(monkeypatch, spec)
    folder, epr, _ = run_fixture(tmp_path, monkeypatch, jobs, "full", protocol=D15, candidate_factory=scripted_plan)
    audit = audit_run(folder, expected_protocol=D15)
    row = extract_row(folder, spec, audit, protocol=D15)
    receipt = read(folder/"source_eligibility.json")
    index = spec["filter_index"]
    assert row["fault_type"] == spec["fault_type"] and row["filter_index"] == index
    assert row["triggered_matching_faults"] == 1 and row["source_reason"] == "ELIGIBLE"
    assert row["cost"]["source"]["model_requests"] == index + 1
    assert row["labels"] == {"CONTINUE": 1, "EPR": 1, "REPLAN": 1}
    assert epr["tool_attempts"] == (5 if slot % 2 else 4) - index
    assert epr["budget"]["steps_verified"] and epr["final_answer_requests"] == 1
    assert not audit["real_gate_pass"] and read(folder/"accounting.json")["real_qwen_calls"] == 0
    source = next((folder/"collection/source").iterdir())
    history = read(source/"runtime.json")["tool_history"]
    events = json.loads((source/"fault_events.json").read_bytes())
    prefix = read(source/"agent_state.json")["payload"]["canonical_next_model_input"]
    fault = read(folder/"collection/fault_private.json")
    assert receipt["visible_error"] and receipt["history_hash"] == canonical_hash(history)
    for key in ("error_type", "arguments_hash", "tool_name", "call_index", "seed", "fault_id",
                "phase", "triggered", "response_received", "commit_status"):
        changed = deepcopy(events)
        changed[-1][key] = "invalid"
        with pytest.raises(LiveAdmissionDenied):
            d15._events(changed, history, fault)
    for changed in (prefix[:-1], prefix + prefix[-1:], prefix[:-1] + [{**prefix[-1], "role": "assistant"}]):
        with pytest.raises(LiveAdmissionDenied):
            d15._public(changed, history, True, spec["fault_type"])


@pytest.mark.parametrize("variant", ["window", "final", "truncated"])
def test_nonbinary(tmp_path, monkeypatch, jobs, batch, variant):
    spec = member(batch, 3)
    transport(monkeypatch, spec, block_final=variant == "final")
    _, epr, _ = run_fixture(tmp_path, monkeypatch, jobs, variant, protocol=D15, candidate_factory=scripted_plan)
    assert epr["status"] == ("TRUNCATED_OUTPUT" if variant == "truncated" else "BLOCKED_CONTEXT_BUDGET")
    assert epr["y"] is None and epr["final_answer_requests"] == 0
    assert epr["tool_attempts"] == (4 if variant == "final" else 0)
    assert epr["candidate_requests"] == int(variant != "window")


@pytest.mark.parametrize("variant, reason, count, hit", [
    ("early", "D15_NO_PRIOR_PUBLIC_RECORDS", 1, 1),
    ("none", "SOURCE_MODEL_REQUEST_LIMIT_NO_CP", 3, 0),
    ("subset", "INEXACT_RECORDS_AT_FILTER_1", 3, 1)])
def test_source_only(tmp_path, monkeypatch, jobs, batch, variant, reason, count, hit):
    spec = member(batch, 2 if variant == "subset" else 1)
    transport(monkeypatch, spec)
    parent, _, cpu = fixtures.native_parent(tmp_path, monkeypatch, jobs, protocol=D15)

    def miss(goal, **kwargs):
        client = ordinary_client(goal, initial_read=True)
        if variant == "none":
            client.script[:] = [tool_message("read_csv", dict(path=path), "read"+str(i))
                                for i, path in enumerate(["data/a.csv", "data/b.csv", "data/a.csv"])]
        if variant == "early":
            client.script[0] = tool_message("filter_records", dict(records=[], column="region",
                                            operator="eq", value="north"), "first")
        if variant == "subset":
            fn = client.script[1]

            def subset(messages, **kw):
                msg = fn(messages, **kw)
                msg.tool_calls[0].function.arguments["records"].pop()
                return msg

            client.script[1] = subset
        return client

    monkeypatch.setattr(original, "ordinary_client", miss)
    sdk = fixtures.NativeSDK(parent, cpu)
    runner = SingleTaskRunner(parent, fixture_provider=sdk)
    try:
        result = runner.run()
    finally:
        parent.renderer_lease.close()
    accounting = accounting_receipt(parent, runner)
    verdict = strict_verdict(result, eligibility=runner.eligibility, accounting_valid=accounting["valid"],
                             isolation_valid=accounting["isolation_valid"], cleanup_valid=accounting["cleanup_valid"])
    for name, value in (("final_result", result), ("accounting", accounting), ("gate_verdict", verdict),
                        ("renderer_release", parent.renderer_lease.receipt())):
        write_json(parent.output/(name+".json"), value)
    publish_manifest(parent.output)
    audit = audit_run(parent.output, expected_protocol=D15)
    row = extract_row(parent.output, spec, audit, protocol=D15)
    assert not row["eligible"] and row["labels"] == {} and row["source_reason"] == reason
    assert row["triggered_matching_faults"] == hit
    assert [phase for phase, _ in sdk.calls] == ["source"] * count
    assert (parent.output/"checkpoint_binding.json").exists() == (variant == "subset")
