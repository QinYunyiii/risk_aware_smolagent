"""D14 evaluator-only assignments and same-checkpoint recovery accounting."""
from __future__ import annotations

import ast
from pathlib import Path
import re
from typing import Callable

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.collection.formal_faults import FormalFaultConfig
from risk_agent.faults import FaultInjector
from .c6_offline import read
from .contracts import ORDER, require, sha

F1, F2, F5 = "F1_TIMEOUT", "F2_API_503", "F5_REPEATED_ACTION"
SCHEDULE = (F1, F2, F5) * 4 + (F2, F5, F1) * 4
ROWS = (12, 16, 16, 12) * 6
BLOCK = 12
INPUTS = "docs/phase2/audits/p2_d14_feasibility_20261215.json"
INPUTS_SHA = "d9d9b8da5e4a8ac58a11c530d95874c4d08eac7e2bcc86d6f39e299bc7a2b706"
MESSAGES = {
    F1: "Timeout: tool request timed out; completion status is unknown.",
    F2: "503 Service Unavailable: operation was not started.",
    F5: "No progress: operation was not performed.",
}
EVENTS = {
    F1: ("request", "unknown", False, "InjectedTimeoutError"),
    F2: ("before_execution", "not_started", True, "InjectedServiceUnavailableError"),
    F5: ("visible_no_progress_without_execution", "not_started", True, "NoProgressFailure"),
}


def configuration(kind: str) -> dict:
    parameters = {F1: {"commit_status": "unknown"}, F2: {},
                  F5: {"variant": "visible_no_progress_without_execution"}}
    value = dict(fault_id="d14_readonly_source_fault_v1", fault_type=kind, fault_seed=20261210,
                 target_tool="read_csv", call_indices=[1], parameters=parameters[kind])
    FormalFaultConfig.from_case(value)
    return value


def controls() -> dict:
    return dict(
        evaluator_only_fault=dict(configurations={k: configuration(k) for k in MESSAGES},
            schedule=list(SCHEDULE), never_model_input=True, unchanged_injector=True,
            not_guaranteed_to_trigger_if_model_selects_alternative_tool=True),
        source_eligibility=dict(first_public_boundary_unchanged=True, require_triggered_fault="assigned_by_slot",
            target_tool="read_csv", call_index=1, visible_error_required=dict(MESSAGES),
            ineligible="NO_ELIGIBLE_CHECKPOINT", resample=False))


def check_roster(batch: dict) -> None:
    from .pilot import TEMPLATES
    require(batch["input_row_counts"] == list(ROWS) and batch["block_sizes"] == [BLOCK, BLOCK]
            and batch["input_index_sha256"] == INPUTS_SHA
            and canonical_hash({k: batch[k] for k in controls()}) == canonical_hash(controls()), "d14_design")
    ids, files, parameters = set(), set(), set()
    for slot, (row, kind) in enumerate(zip(batch["roster"], SCHEDULE, strict=True), 1):
        task = row["task"]
        template = TEMPLATES[(slot - 1) % 2]
        require(row["run_id"] == f"{batch['batch_id']}_{slot:02d}"
                and task["task_id"] == f"d14_{template}_{slot:02d}" and task["split"] == "train"
                and task["template_id"] == "iexp_" + template and row["fault_type"] == kind
                and task["fault_config_hash"] == canonical_hash(configuration(kind))
                and task["source_fault_public_input"] is False, "d14_slot")
        ids.add(task["task_id"])
        files.add(task["fixture_hash"])
        parameters.add(task["instance_parameter_n"])
    require(len(ids) == len(files) == len(parameters) == len(SCHEDULE)
            and ids.isdisjoint(batch["excluded_historical_task_ids"]), "d14_unique")


def check_inputs(root: Path, batch: dict) -> None:
    check_roster(batch)
    path = root / INPUTS
    require(sha(path) == INPUTS_SHA, "d14_input_index")
    for row, spec in zip(batch["roster"], read(path)["prospective_inputs"]["roster"], strict=True):
        t = row["task"]
        require(spec == dict(slot=row["slot"], template=t["template_id"].removeprefix("iexp_"),
            rows=ROWS[row["slot"]-1], n=t["instance_parameter_n"], task_hash=t["task_spec_hash"],
            fixture_hash=t["fixture_hash"], contract_hash=t["answer_contract_hash"]), "d14_input_changed")


def _visible(prefix: list) -> list[tuple[str, str]]:
    """Match the tool adapter's error line, never instructions or model narrative."""
    found = []
    for message in prefix:
        if message.get("role") != "tool-response":
            continue
        for part in message.get("content") or []:
            if not isinstance(part, dict) or part.get("type") != "text":
                continue
            pattern = (r"(?m)^Error:\nError executing tool 'read_csv' with arguments (.+): "
                       r"VisibleToolError: (.+)$")
            for match in re.finditer(pattern, part.get("text", "")):
                arguments = ast.literal_eval(match[1])
                require(isinstance(arguments, dict), "d14_tool_arguments")
                found.append((match[2], FaultInjector._arguments_hash(arguments)))
    return found


def eligibility(events: list, prefix: list, pair: dict | None, fault: dict, digest: str) -> dict:
    kind = fault["fault_type"]
    require(kind in MESSAGES and canonical_hash(fault) == digest == canonical_hash(configuration(kind)),
            "d14_fault_binding")
    require(all(type(e["triggered"]) is bool for e in events), "d14_fault_flags")
    triggered = [e for e in events if e["triggered"]]
    visible = _visible(prefix)
    require(len(triggered) <= 1 and (not visible or triggered), "d14_trigger_count")
    if triggered:
        event, = triggered
        phase, status, received, error = EVENTS[kind]
        expected = dict(fault_id=fault["fault_id"], fault_type=kind, seed=fault["fault_seed"],
            tool_name="read_csv", call_index=1, triggered=True, phase=phase, commit_status=status,
            response_received=received, error_type=error)
        require(canonical_hash({k: event.get(k) for k in expected}) == canonical_hash(expected),
                "d14_event_mismatch")
        if pair is not None:
            require(visible == [(MESSAGES[kind], event["arguments_hash"])], "d14_visible_error")
    captured = canonical_hash(prefix)
    require(pair is None or pair.get("source_prefix_hash") == captured, "d14_prefix")
    eligible = bool(triggered and pair is not None)
    return dict(schema="p2_d14_source_eligibility_v1", eligible=eligible, fault_type=kind,
        status="ELIGIBLE_CHECKPOINT" if eligible else "NO_ELIGIBLE_CHECKPOINT",
        fault_config_hash=digest, triggered_matching_faults=len(triggered), visible_error=bool(visible),
        captured_prefix_hash=captured, fault_events_hash=canonical_hash(events),
        checkpoint_binding_hash=canonical_hash(pair), source_executions=1,
        automatic_retries=0, research_dataset_eligible=False)


def recovery(rows: list[dict]) -> dict:
    """Separate independent rescue, shared rescue and harm among control successes."""
    cells = {f"{i:03b}": [] for i in range(8)}
    missing, ineligible = [], []
    for row in rows:
        values = [row["labels"].get(a) for a in ORDER]
        if not row["eligible"]:
            ineligible.append(row["slot"])
        elif None in values:
            missing.append(row["slot"])
        else:
            cells["".join(map(str, values))].append(row["slot"])
    n = {k: len(v) for k, v in cells.items()}
    failed = sum(v for k, v in n.items() if k[0] == "0")
    return dict(slots_by_pattern=cells, counts=n, nonbinary=missing, no_checkpoint=ineligible,
                total_binary=sum(n.values()), control_failures=failed, epr_only=n["010"], replan_only=n["001"],
                shared=n["011"], neither=n["000"], rescue_net=n["010"] - n["001"],
                control_success_net=n["110"] - n["101"],
                epr_only_rate=n["010"]/failed if failed else None,
                replan_only_rate=n["001"]/failed if failed else None)


def summarize(result: dict, rows: list[dict], group: Callable, *, faults=SCHEDULE,
              previous_failures: int = 3, extra_strata=(), annotate=None) -> None:
    def attach(summary: dict, subset: list[dict]) -> dict:
        info = recovery(subset)
        require(info["total_binary"] == summary["complete_binary_triples"], "d14_triples")
        if annotate is not None:
            annotate(summary, subset)
        summary["recovery"] = info
        return summary

    overall = attach(result["overall"], rows)["recovery"]
    for field, keys, values in (
        ("by_template", list(result["by_template"]), [r["template"] for r in rows]),
        ("by_input_rows", ["12", "16"], list(map(str, ROWS))),
        ("by_block", ["1", "2"], ["1"] * BLOCK + ["2"] * BLOCK),
        ("by_fault", list(dict.fromkeys(faults)), faults),
        *extra_strata,
    ):
        groups = result.setdefault(field, {})
        for key in keys:
            subset = [r for r, val in zip(rows, values) if val == key]
            groups[key] = attach(groups[key] if key in groups else group(subset, recovery=True), subset)
    blocks = [s["recovery"] for s in result["by_block"].values()]
    evaluable = not result["pending"] and all(b["control_failures"] for b in blocks)
    result["independent_recovery"] = dict(
        label_order=list(ORDER), previous_control_failures=previous_failures,
        more_control_failures=overall["control_failures"] > previous_failures if not result["pending"] else None,
        positive_in_both_blocks=all(b["rescue_net"] > 0 for b in blocks) if evaluable else None,
        evaluable=bool(evaluable), descriptive_only=True)
