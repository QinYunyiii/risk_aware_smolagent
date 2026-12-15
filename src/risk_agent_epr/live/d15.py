"""D15 plan A. Public sampling is independent of private assignment and qualification."""
from __future__ import annotations

import ast
import csv
from io import StringIO
from collections import Counter
import json
from pathlib import Path
import re
from typing import Callable

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.collection.formal_faults import FormalFaultConfig
from risk_agent.faults import FaultInjector
from risk_agent_epr.ledger import filter_rows, Predicate
from .c6_offline import read
from .contracts import require, sha
from .d14 import BLOCK, ROWS, EVENTS, F1, F2, MESSAGES

INPUTS = "docs/phase2/audits/p2_d15_feasibility_20261215.json"
INPUTS_SHA = "8f04add749087197292c64f2f7104d1fbfc8aa9ec4172f7e3a5f78d4945aa9cc"
D17_INPUTS = "docs/phase2/audits/p2_d17_inputs_20261215.json"
D17_INPUTS_SHA = "ce20cfcea937c9476ad1075e842eb6b96dcca12163f7186c3dfe9d97ecd8ea92"
D18_INPUTS = "docs/phase2/audits/p2_d18_inputs_20261216.json"
D18_INPUTS_SHA = "fd3bde547d6aa546c579acf952e18627cd5835ca5691926c96cc9bb08c7dc6fb"
SCHEDULE = (
    (F1, 1), (F1, 2), (F2, 1), (F2, 2), (F1, 1), (F2, 1),
    (F2, 2), (F1, 2), (F2, 2), (F1, 1), (F1, 2), (F2, 1),
    (F2, 2), (F1, 1), (F1, 2), (F2, 1), (F1, 2), (F2, 2),
    (F2, 1), (F1, 1), (F2, 1), (F2, 2), (F1, 1), (F1, 2),
)
TRIGGER = "first_public_tool_error_with_prior_records"


def configuration(kind: str, index: int) -> dict:
    require(kind in (F1, F2) and type(index) is int and index in (1, 2), "d15_fault")
    value = dict(fault_id="d15_readonly_filter_fault_v1", fault_type=kind, fault_seed=20261210,
                 target_tool="filter_records", call_indices=[index],
                 parameters={"commit_status": "unknown"} if kind == F1 else {})
    FormalFaultConfig.from_case(value)
    return value


def controls() -> dict:
    return dict(
        checkpoint=dict(checkpoint_id=None, checkpoint_hash=None, source_prefix_hash=None, six_hashes=None,
            evidence_ledger_hash=None, obligation_ledger_hash=None, candidate_wire_schema_hash=None,
            sampling=dict(version="d15-first-public-tool-error-v1", public_only=True,
                rule=TRIGGER, unfinished_required=True, source_attempts=1, maximum_primary_checkpoints=1,
                skip_earlier_errors=False, alternate_task=False, retry_source=False,
                no_checkpoint_outcome="NO_ELIGIBLE_CHECKPOINT")),
        evaluator_only_fault=dict(configurations=[configuration(*item) for item in SCHEDULE],
            schedule=[dict(slot=i, block=1+(i-1)//BLOCK, fault_type=k, filter_index=n)
                      for i, (k, n) in enumerate(SCHEDULE, 1)],
            never_model_input=True, unchanged_injector=True,
            not_guaranteed_to_trigger_if_model_selects_alternative_tool=True),
        source_eligibility=dict(require_triggered_fault="assigned_by_slot", target_tool="filter_records",
            visible_error_required={k: MESSAGES[k] for k in (F1, F2)}, exact_public_record_chain=True,
            ineligible="NO_ELIGIBLE_CHECKPOINT", resample=False))


def check_roster(batch: dict) -> None:
    from .pilot import TEMPLATES
    from .contracts import D15, D17, D18
    stages = {D15.stage: (D15.namespace, INPUTS_SHA), D17.stage: (D17.namespace, D17_INPUTS_SHA),
              D18.stage: (D18.namespace, D18_INPUTS_SHA)}
    require(batch["stage"] in stages, "filter_sampling_stage")
    namespace, expected_sha = stages[batch["stage"]]
    expected = controls()
    require(batch["input_row_counts"] == list(ROWS) and batch["block_sizes"] == [BLOCK, BLOCK]
            and batch["input_index_sha256"] == expected_sha
            and canonical_hash({k: batch[k] for k in expected}) == canonical_hash(expected), "d15_design")
    for slot, (row, (kind, index)) in enumerate(zip(batch["roster"], SCHEDULE, strict=True), 1):
        task = row["task"]
        template = TEMPLATES[(slot - 1) % 2]
        require(row["run_id"] == f"{batch['batch_id']}_{slot:02d}"
                and task["task_id"] == f"{namespace}_{template}_{slot:02d}" and task["split"] == "train"
                and task["template_id"] == "iexp_" + template and row["fault_type"] == kind
                and type(row["filter_index"]) is int and row["filter_index"] == index
                and task["fault_config_hash"] == canonical_hash(configuration(kind, index))
                and task["source_fault_public_input"] is False, "d15_slot")
    for key in ("fixture_hash", "task_id", "instance_parameter_n"):
        require(len({r["task"][key] for r in batch["roster"]}) == len(SCHEDULE), "d15_unique")
    require(set(batch["excluded_historical_task_ids"]).isdisjoint(
        r["task"]["task_id"] for r in batch["roster"]), "d15_history")


def check_inputs(root: Path, batch: dict) -> None:
    check_roster(batch)
    from .contracts import D15, D17, D18
    current = batch["stage"] != D15.stage
    path = root / {D15.stage: INPUTS, D17.stage: D17_INPUTS, D18.stage: D18_INPUTS}[batch["stage"]]
    require(sha(path) == batch["input_index_sha256"], "d15_input_index")
    approved = read(path)
    schedule = approved if current else approved["alternatives"]["early_and_late"]
    candidates = approved if current else approved["candidates"]
    require(schedule["schedule"] == batch["evaluator_only_fault"]["schedule"], "d15_schedule_changed")
    for row, spec in zip(batch["roster"], candidates["roster"], strict=True):
        t = row["task"]
        require(spec == dict(slot=row["slot"], template=t["template_id"].removeprefix("iexp_"),
            rows=ROWS[row["slot"]-1], n=t["instance_parameter_n"], task_hash=t["task_spec_hash"],
            fixture_hash=t["fixture_hash"], contract_hash=t["answer_contract_hash"]), "d15_input_changed")


def _events(events: list, history: list, fault: dict) -> bool:
    """Bind even an untriggered first filter and all successful inputs to the injector log."""
    require(len(events) == len(history), "d15_event_count")
    kind = fault["fault_type"]
    counts = Counter()
    hit = False
    for event, op in zip(events, history):
        tool = op["tool_name"]
        counts[tool] += 1
        trigger = tool == "filter_records" and counts[tool] == fault["call_indices"][0]
        expected = dict(fault_id=fault["fault_id"], fault_type=kind, seed=fault["fault_seed"],
                        tool_name=tool, call_index=counts[tool], triggered=trigger,
                        arguments_hash=FaultInjector._arguments_hash(op["tool_arguments"]),
                        error_type=op["error_type"])
        if trigger:
            phase, status, received, error = EVENTS[kind]
            expected.update(phase=phase, commit_status=status, response_received=received)
            require(op["error_type"] == error and op["tool_result"] is None, "d15_error_history")
            hit = True
        elif op["error_type"] is None:
            expected.update(phase="completed", commit_status="not_applicable", response_received=True)
        else:
            expected.update(phase="tool_execution", commit_status="not_applicable", response_received=False)
        require(canonical_hash({k: event[k] for k in expected}) == canonical_hash(expected), "d15_event_mismatch")
    return hit


def _public(prefix: list, history: list, hit: bool, kind: str) -> None:
    """Only tool responses can establish visibility. Model narrative is never a receipt."""
    messages = [(m["role"], p["text"]) for m in prefix if m["role"] in ("tool-call", "tool-response")
                for p in m["content"] if p["type"] == "text"]
    visible = []
    for role, text in messages:
        if role == "tool-response":
            visible.extend(re.findall(r"(?m)^Error:\nError executing tool 'filter_records' with arguments (.+): "
                                      r"VisibleToolError: (.+)$", text))
    require(len(visible) == int(hit), "d15_visible_count")
    if not hit:
        return
    args, message = visible[0]
    require(message == MESSAGES[kind] and canonical_hash(ast.literal_eval(args)) ==
            canonical_hash(history[-1]["tool_arguments"]), "d15_visible_fault")
    calls = [ast.literal_eval(text.removeprefix("Calling tools:\n")) for role, text in messages
             if role == "tool-call" and text.startswith("Calling tools:\n")]
    public = [call for batch in calls for call in batch]
    require(len(public) == len(history), "d15_call_count")
    for call, op in zip(public, history):
        function = call["function"]
        require(function["name"] == op["tool_name"] and
                canonical_hash(function["arguments"]) == canonical_hash(op["tool_arguments"]), "d15_public_call")
    responses = [t for role, t in messages if role == "tool-response"]
    require(len(responses) == len(history) and responses[-1].startswith(f"Call id: {public[-1]['id']}\nError:\n"),
            "d15_public_responses")
    for text, op in zip(responses[:-1], history[:-1]):
        require(text.startswith("Observation:\n") and
                canonical_hash(json.loads(text[len("Observation:\n"):])) == canonical_hash(op["tool_result"]),
                "d15_public_observation")


def lineage(history: list, index: int) -> str:
    """Distinguish model-supplied subsets from a contradiction in a successful tool receipt."""
    reads = [op for op in history[:-1] if op["tool_name"] == "read_csv"
             and op["tool_arguments"].get("path") == "data/a.csv" and isinstance(op["tool_result"], list)]
    if not reads:
        return "NO_COMPLETE_PUBLIC_READ"
    rows = reads[-1]["tool_result"]
    filters = [op for op in history if op["tool_name"] == "filter_records"]
    require(len(filters) == index and filters[-1] == history[-1], "d15_filter_order")
    for i, op in enumerate(filters, 1):
        args = op["tool_arguments"]
        if canonical_hash(rows) != canonical_hash(args.get("records")):
            return f"INEXACT_RECORDS_AT_FILTER_{i}"
        if i < index:
            predicate = Predicate(args["column"], args["operator"], str(args["value"]))
            rows = filter_rows(rows, (predicate,))
            require(canonical_hash(rows) == canonical_hash(op["tool_result"]), "d15_public_relation")
    return "ELIGIBLE"


def eligibility(directory: Path, prefix: list, pair: dict | None, fault: dict, digest: str) -> dict:
    kind = fault["fault_type"]
    index, = fault["call_indices"]
    require(canonical_hash(fault) == digest == canonical_hash(configuration(kind, index)), "d15_fault_binding")
    events = json.loads((directory/"fault_events.json").read_bytes())
    history = read(directory/"runtime.json")["tool_history"]
    source = read(directory/"source_result.json")
    saved = read(directory/"agent_state.json")["payload"]["canonical_next_model_input"]
    hit = _events(events, history, fault)
    task = read(directory.parent.parent/"task_private.json")
    csv_text, = [f["content"] for f in task["files"] if f["path"] == "data/a.csv"]
    original = list(csv.DictReader(StringIO(csv_text)))
    for op in history:
        if (op["tool_name"] == "read_csv" and op["tool_arguments"].get("path") == "data/a.csv"
                and op["error_type"] is None):
            require(canonical_hash(op["tool_result"]) == canonical_hash(original), "d15_incomplete_read")
    require(hit is source["fault_triggered"] and not any(h["error_type"] for h in history[:-1]),
            "d15_first_error")
    _public(saved, history, hit, kind)
    captured = canonical_hash(prefix)
    if pair is None:
        require(source["checkpoint_id"] is None and not (directory/"capture.json").exists(), "d15_no_capture")
        reason = source["reason"] or "NO_PUBLIC_ERROR"
    else:
        capture = read(directory/"capture.json")
        require(captured == canonical_hash(saved) == pair["source_prefix_hash"]
                and capture["checkpoint_id"] == source["checkpoint_id"]
                and capture["public_triggers"] == [TRIGGER]
                and capture["feature_cutoff_tool_attempts"] == len(history)
                and capture["capture_step"] == source["cost"]["model_requests"]
                and any("Error:\n" in p["text"] for m in saved if m["role"] == "tool-response"
                        for p in m["content"] if p["type"] == "text"), "d15_capture")
        reason = lineage(history, index) if hit else "OTHER_PUBLIC_TOOL_ERROR"
    eligible = reason == "ELIGIBLE" and hit and pair is not None
    return dict(schema="p2_d15_source_eligibility_v1", eligible=eligible, fault_type=kind,
        filter_index=index, source_reason=reason, triggered_matching_faults=int(hit), visible_error=hit,
        status="ELIGIBLE_CHECKPOINT" if eligible else "NO_ELIGIBLE_CHECKPOINT", fault_config_hash=digest,
        captured_prefix_hash=captured, fault_events_hash=canonical_hash(events),
        checkpoint_binding_hash=canonical_hash(pair), history_hash=canonical_hash(history),
        source_executions=1, automatic_retries=0, research_dataset_eligible=False)



def summarize(result: dict, rows: list[dict], group: Callable) -> None:
    from .d14 import summarize as paired_summary

    for row, assignment in zip(rows, SCHEDULE):
        require((row["fault_type"], row["filter_index"]) == assignment
                and type(row["triggered_matching_faults"]) is int and row["triggered_matching_faults"] in (0, 1)
                and row["eligible"] is (row["source_reason"] == "ELIGIBLE")
                and (not row["eligible"] or row["triggered_matching_faults"] == 1), "d15_outcome_binding")

    def annotate(summary: dict, subset: list[dict]) -> None:
        summary.update(triggered=sum(r["triggered_matching_faults"] for r in subset),
                       reasons=dict(Counter(r["source_reason"] for r in subset)))

    paired_summary(result, rows, group, faults=[k for k, _ in SCHEDULE], previous_failures=4,
                   extra_strata=(("by_filter_index", ["1", "2"], [str(n) for _, n in SCHEDULE]),),
                   annotate=annotate)
    result["overall"]["allocated"] = len(SCHEDULE)
    for key in ("by_block", "by_template", "by_input_rows", "by_filter_index", "by_fault"):
        for summary in result[key].values():
            summary["allocated"] = BLOCK
