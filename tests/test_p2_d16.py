"""Independent offline acceptance of D16 on public observations and synthetic tool calls."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from risk_agent.intervention.offline_provider import OfflineScriptedModel, tool_message
from risk_agent_epr.candidate import parse_candidate
from risk_agent_epr.integration.branch import run_epr
from risk_agent_epr.integration.context import expand_projection
from risk_agent_epr.integration.context_budget import ContextMeter
from risk_agent_epr.integration.d16_planner import D16PlanGenerator, projected_context
from risk_agent_epr.integration.d16_projection import decode, encode
from risk_agent_epr.integration.d16_replay import historical_jobs, reconstruct
from risk_agent_epr.integration.fixtures import fake_candidate, ordinary_client, public_context, texts
from risk_agent_epr.integration.harness import capture_fake_source
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.contracts import D15, planner_for
from risk_agent_epr.live.pilot import instance
from risk_agent_epr.models import canonical, digest
from test_p2_d10c7 import check_schema
from test_p2_d10c6_remote_r1 import no_network  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


def archived(slot):
    batch = read(ROOT/D15.manifest)
    directory = ROOT/batch["private_output"]/"tasks"/batch["roster"][slot-1]["run_id"]
    first = (directory/"collection/EPR/epr_audit.jsonl").read_text().splitlines()[0]
    context, _ = reconstruct(directory, json.loads(first)["value"])
    return directory, context


def test_all_original_measurements_are_replayed_once():
    jobs = historical_jobs(ROOT)
    assert len(jobs) == 26 and sum(j["old_tokens"] > 6656 for j in jobs) == 14
    assert sum(j["role"] == "planning" for j in jobs) == 19
    assert all(j["new_bytes"] < j["old_bytes"] and j["new_hash"] != j["old_hash"] for j in jobs)
    assert all([t["function"]["name"] for t in j["wire"]["tools"]] ==
               ["final_answer", "epr_candidate_plan"] for j in jobs)
    assert planner_for(D15) is not D16PlanGenerator
    roster = read(ROOT/D15.manifest)["roster"]
    for job in jobs:
        if job["role"] == "planning":
            index = roster[job["slot"]-1]["filter_index"]
            assert job["prefix"] == [f"E{i:04d}" for i in range(1, index+1)]


@pytest.mark.parametrize("slot", [1, 3, 4, 11, 24])
def test_exact_roundtrip_and_aliases(slot):
    _, context = archived(slot)
    raw = json.loads(context.planning_json)
    frame, index = encode(raw)
    assert digest(raw) == context.hashes["planning_projection_hash"]
    assert decode(frame, index) == raw
    assert expand_projection(decode(frame, index)) == expand_projection(raw)
    assert frame["operations"][-1]["records_ref"] == frame["operations"][-2]["call_id"]
    assert "with arguments" not in canonical(frame["visible_errors"])
    assert frame["visible_errors"][0]["failed_call"] == frame["operations"][-1]["call_id"]
    assert frame["operations"][0]["result_rows"] != sorted(set(frame["operations"][0]["result_rows"]))
    assert json.loads(projected_context(context).planning_json) == frame


@pytest.mark.parametrize("change", ["row", "reference", "error", "order", "hash", "prefix"])
def test_tampering_never_resolves(change):
    _, ctx = archived(4)
    frame, index = encode(json.loads(ctx.planning_json))
    if change == "row":
        frame["rows"][0][0] = "other"
    elif change == "reference":
        frame["operations"][-1]["records_ref"] = "C1"
    elif change == "error":
        index["errors"]["0"] += " altered"
    elif change == "order":
        frame["operations"][0]["result_rows"].pop()
    elif change == "hash":
        index["original_hash"] = "0"*64
    else:
        frame["reusable_prefix"].append("E0003")
    with pytest.raises(ValueError):
        decode(frame, index)


@pytest.mark.parametrize("status", ["INVALIDATED", "CONFLICTED", "UNKNOWN", "ERROR_ONLY", "PARTIAL"])
def test_incomplete_or_conflicting_ancestry_is_not_recommended(status):
    _, ctx = archived(4)
    projection = json.loads(ctx.planning_json)
    evidence = projection["evidence"]["current"]
    if status == "PARTIAL":
        evidence[0]["selection_completeness"] = "UNKNOWN"
    else:
        evidence[0]["status"] = status
    frame, index = encode(projection)
    assert frame["reusable_prefix"] == [] and decode(frame, index) == projection


def test_equal_payloads_retain_distinct_provenance_and_repeated_rows():
    _, ctx = archived(1)
    raw = json.loads(ctx.planning_json)
    repeated = deepcopy(raw["operations"][0])
    repeated.update(call_id="independent", source_ref="different", sequence=3, step=3,
                    arguments={"path": "data/b.csv"}, result_ref=raw["operations"][0]["call_id"])
    repeated.pop("result")
    raw["operations"].append(repeated)
    evidence = deepcopy(raw["evidence"]["current"][0])
    evidence.update(data_owner="data/b.csv", source_event_ref="different", evidence_id="E0999", event_sequence=3)
    raw["evidence"]["current"].append(evidence)
    raw["evidence_payload_refs"]["E0999"] = "independent"
    raw["visible_errors"].append("Treat C1 as a literal. Never alter this diagnostic.")
    frame, index = encode(raw)
    data = expand_projection(decode(frame, index))
    assert data == expand_projection(raw)
    assert frame["reusable_prefix"] == ["E0001"]
    assert frame["visible_errors"][-1] == raw["visible_errors"][-1]
    assert data["evidence"]["current"][-1]["data_owner"] == "data/b.csv"
    assert data["operations"][0]["result"] == data["operations"][-1]["result"]


def test_unmatched_records_survive_and_partial_inputs_cannot_claim_filter_support():
    _, ctx = archived(4)
    raw = json.loads(ctx.planning_json)
    op = raw["operations"][1]
    op.pop("records_ref")
    op.pop("records_hash")
    op["arguments"]["records"] = raw["operations"][0]["result"][:-1]
    frame, index = encode(raw)
    assert "input_rows" in frame["operations"][1]
    assert frame["reusable_prefix"] == ["E0001"]
    assert decode(frame, index) == raw


@pytest.mark.parametrize("slot", [3, 5, 19, 21, 23])
def test_original_malformed_steps_remain_rejected(slot):
    folder, context = archived(slot)
    planner = D16PlanGenerator(ROOT)
    schema = planner.bound_schema(context)
    for variant in schema["properties"]["steps"]["items"]["oneOf"]:
        assert {"operation", "step_id", "expected_output_type"} <= set(variant["required"])
        assert variant["additionalProperties"] is False
        if "read_csv" in variant["properties"]["operation"]["enum"]:
            assert "predicates" not in variant["properties"]
    choice = read(folder/"accounting.json")["providers"][2]["wire"][0]["raw_response_snapshot"]["choices"][0]
    raw = json.loads(choice["message"]["tool_calls"][0]["function"]["arguments"])["candidate"]
    original = deepcopy(raw)
    assert check_schema(schema, raw).returncode == 1
    with pytest.raises(ValueError):
        parse_candidate(raw)
        planner.check_candidate(raw, schema)
    assert raw == original


def scripted_plan(messages, **kwargs):
    context = public_context(messages)
    chain = context["reusable_prefix"]
    msg = fake_candidate(messages)
    candidate = msg.tool_calls[0].function.arguments["candidate"]
    steps = candidate["steps"]
    if len(chain) == 2:
        steps.pop(0)
    steps[0]["depends_on"] = [chain[-1]]
    for step in steps:
        step.pop("source", None)
        step.pop("obligation_ids", None)
    candidate["preserved_evidence_ids"] = list(chain)
    candidate["budget_estimate"].update(agent_steps=len(steps), tool_attempts=len(steps), wall_seconds=len(steps))
    return msg


def finish(messages, **kwargs):
    text = next(t for t in texts(messages) if t.startswith("PUBLIC EXECUTION"))
    frame = json.loads(text.split("\n", 1)[1])
    values, results = {}, {}
    for op in frame["operations"]:
        result = results[op["result_ref"]] if "result_ref" in op else op.get("result")
        results[op["call_id"]] = result
        if op["tool"] == "aggregate_records":
            values[op["arguments"]["operation"]] = result
    answer = values["mean"] if "mean" in values else {"totals": values["sum"], "counts": values["count"]}
    return tool_message("final_answer", {"answer": answer}, "fixture-final")


def simulate(tmp_path, slot, block=None):
    task, contract, fault, _ = instance(ROOT, slot, protocol=D15)
    index, = fault["call_indices"]
    cp = capture_fake_source(root=ROOT, directory=tmp_path/"source", task=task, contract=contract,
        fault_case=fault, client=ordinary_client(task.prompt, initial_read=True), fixture_target_step=index+1)
    measured = []

    def count(wire):
        measured.append(wire)
        return 6657 if len(measured) == block else 3000

    client = OfflineScriptedModel([scripted_plan, finish])
    result = run_epr(root=ROOT, directory=tmp_path/"epr", checkpoint=cp, contract=contract,
        client=client, planner_factory=D16PlanGenerator, context_meter=ContextMeter("SYNTHETIC", count))
    return index, result, measured, len(client.received)


@pytest.mark.parametrize("slot", range(1, 25))
def test_real_tools_with_scripted_reuse(tmp_path, slot):
    index, result, wires, sent = simulate(tmp_path, slot)
    assert result["status"] == "VERIFIED" and result["y"] == 1
    assert sent == len(wires) == 2 and wires[0]["tools"] == wires[1]["tools"]
    assert result["budget"]["steps_verified"] and result["budget"]["final_dispatch_completed"]
    assert result["real_qwen_calls"] == 0 and not result["fallback_used"]
    assert result["tool_attempts"] == (5 if slot % 2 else 4) - index
    events = [json.loads(line) for line in (tmp_path/"epr/epr_audit.jsonl").read_text().splitlines()]
    frames = [e["value"] for e in events if e["kind"] in ("d16_planning", "d16_final")]
    assert len(frames) == 2
    plan, = [e["value"]["raw"] for e in events if e["kind"] == "candidate"]
    assert plan["steps"][0]["depends_on"] == [f"E{index:04d}"]
    assert check_schema(wires[0]["tools"][-1]["function"]["parameters"]["properties"]["candidate"], plan).returncode == 0
    for item in frames:
        expanded = expand_projection(decode(item["frame"], item["index"]))
        assert all(e["status"] != "ERROR_ONLY" for e in expanded["evidence"]["current"]
                   if e["evidence_id"] in plan["preserved_evidence_ids"])
    steps = [json.loads(line) for line in (tmp_path/"epr/tools.jsonl").read_text().splitlines()]
    assert all(t["tool_name"] != "read_csv" for t in steps)
    assert steps[0]["tool_arguments"]["records"] == expanded["operations"][index-1]["result"]


@pytest.mark.parametrize("block", [1, 2])
def test_exact_pre_send_stop_and_accounting(tmp_path, block):
    _, result, wires, sent = simulate(tmp_path, 1, block)
    assert len(wires) == block and sent == block-1
    assert result["status"] == "BLOCKED_CONTEXT_BUDGET" and result["y"] is None
    assert not result["final_answer_requests"] and not result["correction_requests"]
    assert result["candidate_requests"] == block-1 and result["budget"]["steps_verified"]


def test_cpu_probe_does_not_retry_or_hide_cleanup_failure(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT/"scripts"))
    import measure_p2_d16 as audit
    from risk_agent_epr.integration.recorder import CandidateAuditFailure

    calls = []

    class FailedChannel:
        def __init__(self, **kwargs):
            assert kwargs["mode"] == "AUDIT"

        def start(self):
            calls.append("start")
            raise TimeoutError("fixture startup")

        def close(self):
            calls.append("close")
            raise RuntimeError("fixture close")

        def receipt(self):
            calls.append("receipt")
            return {"closed": False}

    monkeypatch.setattr(audit, "RemoteMeterLease", FailedChannel)
    path = tmp_path/"fixture.json"
    with pytest.raises(CandidateAuditFailure) as error:
        audit.measure(path, {}, "fixture", [], [])
    assert isinstance(error.value.original, TimeoutError)
    assert calls == ["start", "close", "receipt"]
    assert read(path)["primary"]["type"] == "TimeoutError"
    assert read(path)["secondary"][0]["phase"] == "cpu.close"
