"""No live operations. Exercise the original SDK/CPU fixtures on the new roster."""
import copy
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.model_backed_runner import publish_manifest, write_json
from risk_agent.intervention.offline_provider import OfflineScriptedModel, tool_message
from risk_agent_epr.live.c6_audit import accounting_receipt, audit_run
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import manifest_remote, validate_remote_manifest
from risk_agent_epr.live.c6_results import strict_verdict
from risk_agent_epr.live.contracts import C10, D11, ORDER, bindings, checkpoint_slot, planner_for, validate_grant
from risk_agent_epr.live.pilot import HISTORY, SIZE, instance, select, verify_predecessor
from risk_agent_epr.live.pilot_analysis import aggregate, extract_row
from risk_agent_epr.live.pilot_host import require_active_member, sequence
from risk_agent_epr.live.runner import SingleTaskRunner
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c6_remote_r1 import ROOT, NativeSDK, jobs, no_network  # noqa: F401
from test_p2_d10c7 import run_fixture
from test_p2_d10c10 import response


@pytest.fixture
def batch():
    return manifest_remote(ROOT, protocol=D11, code_freeze_commit="f"*40, run_id="p2_d11_20261214T000000Z_abcdef01")


def member(batch, slot):
    return select(batch, batch["roster"][slot-1]["run_id"])


def test_predecessor_and_fixed_budget(batch):
    assert verify_predecessor(ROOT)["files"] == 137
    old = read(ROOT/C10.manifest)
    assert planner_for(D11) is planner_for(C10)
    for key in ("budget", "model", "verifier", "source_eligibility", "evaluator_only_fault", "execution_order",
                "prompt_hash", "renderer_limits", "identity_requirements"):
        assert batch[key] == old[key]
    assert batch["batch_limits"] == dict(tasks=8, sequential=True, attempts_per_slot=1, replacements=0,
        temporary_forward_ssh=1, identity_ssh=16, cpu_ssh=8, GET=8, weight_read_bytes=131052403056,
        model_requests=152, joint_tokens=947456, tool_attempts=160, agent_steps=208, wall_seconds=7200)
    assert not batch["approval_received"] and not batch["research_dataset_eligible"]
    assert [s["task"]["instance_parameter_n"] for s in batch["roster"]] == [
        24541, 95275, 41708, 79090, 30762, 29478, 35210, 39664]
    assert len({checkpoint_slot(member(batch, i), protocol=D11) for i in range(1, SIZE+1)}) == SIZE
    for k in ("task_id", "task_spec_hash", "fixture_hash", "public_task_view_hash"):
        assert len({s["task"][k] for s in batch["roster"]} | {old["task"][k]}) == SIZE+1


@pytest.mark.parametrize("value", [0, 9, -1, True, "1", None])
def test_non_slot_denied(value):
    with pytest.raises(LiveAdmissionDenied):
        instance(ROOT, value)


@pytest.mark.parametrize("key", ["slot", "task", "private_output", "batch_limits", "execution_order",
                                 "renderer_limits", "source_eligibility", "inference_policy", "analysis_plan_sha256"])
def test_tampered_member_rejected_before_ledger(batch, key):
    one = member(batch, 1)
    one[key] = 2 if key == "slot" else None
    with pytest.raises(LiveAdmissionDenied):
        validate_remote_manifest(ROOT, one, protocol=D11)


def test_no_scope_lifting(batch):
    with pytest.raises(LiveAdmissionDenied):
        planner_for(replace(D11))
    with pytest.raises(LiveAdmissionDenied):
        select(batch, "unknown")
    first = member(batch, 1)
    expected = bindings(first, "a"*64, D11.base, RemoteModelSettings.from_yaml(
        ROOT/"configs/remote_model_continue_v2_2.yaml"), protocol=D11)
    old = read(HISTORY/"parent_receipt.json")["grant"]
    with pytest.raises(LiveAdmissionDenied):
        validate_grant(old, expected, now=datetime.now(timezone.utc), fixture=False, protocol=D11)
    with pytest.raises(LiveAdmissionDenied):
        require_active_member(ROOT, first, b"{}", expected, None)


def example(spec, labels=(1, 1, 0)):
    actions = ORDER if labels else ()
    return dict(slot=spec["slot"], task_id=spec["task"]["task_id"], template=spec["task"]["template_id"],
                eligible=bool(labels), labels=dict(zip(actions, labels)), statuses=dict.fromkeys(actions, "synthetic"),
                cost={a: dict(model_requests=1, joint_tokens=140, tool_attempts=1, agent_steps=1, wall_seconds=4.25)
                      for a in ("source", *actions)}, entered_execution=bool(labels and labels[1] is not None),
                decision="ACCEPT" if labels and labels[1] is not None else "NOT_REACHED")


def test_pairwise_missing_and_rejected_retained(batch):
    rows = [example(s, y) for s, y in zip(batch["roster"], [(1, 1, 0), (0, 1, 1), (1, None, 1), (), (1, 0, 1)])]
    rows[1]["cost"]["EPR"]["joint_tokens"] = 200
    result = aggregate(batch, rows)
    assert result["pending"] == 3 and not result["coverage_at_least_five"]
    assert result["totals"]["model_requests"] == 17
    overall = result["overall"]
    assert overall["eligible"] == 4 and overall["complete_binary_triples"] == 3
    assert overall["actions"]["EPR"]["nonbinary"] == 1
    assert overall["actions"]["EPR"]["success_rate"] == 2/3
    pair = overall["comparisons"]["EPR_vs_CONTINUE"]
    assert (pair["rescue"], pair["harm"], pair["same"], pair["n"]) == (1, 1, 1, 3)
    assert pair["cost_delta"]["joint_tokens"]["mean"] == 20
    assert pair["leave_one_template_out_range"] == [-.5, 1]
    assert overall["comparisons"]["REPLAN_vs_CONTINUE"]["n"] == 4
    assert aggregate(batch, [])["overall"]["comparisons"]["EPR_vs_REPLAN"]["success_rate_delta"] is None


@pytest.mark.parametrize("variant", ["duplicate", "reorder", "missing", "label", "cap", "nan", "negative", "bool"])
def test_evidence_errors_are_not_missing_outcomes(batch, variant):
    rows = [example(s) for s in batch["roster"]]
    if variant == "duplicate":
        rows[1] = copy.deepcopy(rows[0])
    elif variant == "reorder":
        rows.reverse()
    elif variant == "missing":
        rows[0]["labels"].pop("REPLAN")
    elif variant == "label":
        rows[0]["labels"]["EPR"] = True
    else:
        rows[0]["cost"]["source"]["joint_tokens"] = dict(cap=118432, nan=float("nan"), negative=-1, bool=True)[variant]
    with pytest.raises(LiveAdmissionDenied):
        aggregate(batch, rows)


@pytest.mark.parametrize("phase", ["dispatch", "audit"])
def test_failure_stops_prefix_and_cannot_repeat(tmp_path, batch, phase):
    calls = []

    def dispatch(spec):
        calls.append(spec["slot"])
        if phase == "dispatch" and spec["slot"] == 3:
            raise RuntimeError("stop")

    def audit(spec):
        if phase == "audit" and spec["slot"] == 3:
            raise RuntimeError("stop")
        return example(spec)

    with pytest.raises(RuntimeError, match="stop"):
        sequence(batch, tmp_path, dispatch, audit)
    with pytest.raises(FileExistsError):
        sequence(batch, tmp_path, dispatch, audit)
    assert calls == [1, 2, 3]
    assert len(list(tmp_path.glob("audit_*.json"))) == 2


def test_all_slots_sequential(tmp_path, batch):
    rows = sequence(batch, tmp_path, lambda spec: None, example)
    assert rows["audited"] == 8 and rows["coverage_at_least_five"]
    assert not rows["research_dataset_eligible"]


@pytest.mark.parametrize("slot,variant", [(i, "empty") for i in range(1, 9)] + [(1, "null"), (2, "truncated")])
def test_real_engines_synthetic_transport(tmp_path, monkeypatch, jobs, batch, slot, variant):
    spec = member(batch, slot)
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *args, **kwargs: spec)
    directory, epr, _ = run_fixture(tmp_path, monkeypatch, jobs, variant, protocol=D11, candidate_factory=response)
    audit = audit_run(directory, expected_protocol=D11)
    row = extract_row(directory, spec, audit)
    assert not audit["real_gate_pass"]
    assert row["eligible"] and row["labels"]["CONTINUE"] == row["labels"]["REPLAN"] == 1
    assert row["labels"]["EPR"] == (1 if variant == "empty" else None)
    if variant == "empty":
        assert row["entered_execution"] and epr["tool_attempts"] == (5 if slot % 2 else 4)
    else:
        assert not row["entered_execution"] and row["original_gate"] == "BLOCKED"
    with pytest.raises(LiveAdmissionDenied):
        extract_row(directory, member(batch, 3 if slot != 3 else 1), audit)


@pytest.mark.parametrize("tool", ["filter_data", "final_answer"])
def test_no_fault_or_early_terminal_has_no_binary_label(tmp_path, monkeypatch, jobs, batch, tool):
    import test_p2_d10c4_admission as original
    spec = member(batch, 2)
    monkeypatch.setattr(fixtures, "manifest_remote", lambda *args, **kwargs: spec)
    args = dict(path="data/a.csv", column="region", operator="eq", value="north") if tool == "filter_data" else dict(answer={})
    monkeypatch.setattr(original, "ordinary_client", lambda *a, **kw: OfflineScriptedModel([tool_message(tool, args, "alt")]))
    parent, _, cpu = fixtures.native_parent(tmp_path, monkeypatch, jobs, protocol=D11)
    runner = SingleTaskRunner(parent, fixture_provider=NativeSDK(parent, cpu))
    try:
        result = runner.run()
    finally:
        parent.renderer_lease.close()
    assert not result["branches"] and not runner.eligibility["eligible"]
    account = accounting_receipt(parent, runner)
    verdict = strict_verdict(result, eligibility=runner.eligibility, accounting_valid=account["valid"],
                             isolation_valid=account["isolation_valid"], cleanup_valid=account["cleanup_valid"])
    for name, value in (("final_result", result), ("accounting", account), ("gate_verdict", verdict),
                        ("renderer_release", parent.renderer_lease.receipt())):
        write_json(parent.output/(name+".json"), value)
    publish_manifest(parent.output)
    audited = audit_run(parent.output, expected_protocol=D11)
    row = extract_row(parent.output, spec, audited)
    assert not row["labels"] and not row["eligible"] and set(row["cost"]) == {"source"}
    assert not audited["real_gate_pass"]
