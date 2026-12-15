"""Read-only projection replay. Model outputs, tool responses and D15 labels stay sealed."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

from smolagents.models import get_clean_message_list, get_tool_json_schema, tool_role_conversions

from risk_agent_epr.ledger import EvidenceLedger
from risk_agent_epr.models import PublicEvent, canonical, digest
from risk_agent_epr.public import PUBLIC_FIELDS, PublicTaskView
from risk_agent_epr.updater import RollingEvidenceUpdater
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.contracts import D15, require, sha
from risk_agent_epr.live.pilot_analysis import verify_d15
from .context import PublicContext, expand_projection
from .context_budget import render_hash
from .d16_planner import D16PlanGenerator, projected_context, final_messages, final_projection
from .d16_projection import decode
from .path_evidence import PathEvidenceLedger
from .planner import CandidateTool, planning_messages


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def reconstruct(directory: Path, original: dict) -> tuple[PublicContext, EvidenceLedger]:
    body = original["public"]
    view = PublicTaskView.from_public({k: body["public_view"][k] for k in PUBLIC_FIELDS})
    task_id = body["public_task"]["task_id"]
    payload = read(directory/"collection/source"/task_id/"agent_state.json")["payload"]
    messages = payload["canonical_next_model_input"]
    hashes = original["hashes"]
    require(digest(body) == hashes["context_hash"] and view.view_hash == hashes["public_task_view_hash"]
            and digest(original["planning"]) == hashes["planning_projection_hash"]
            and digest(messages) == hashes["source_prefix_hash"], "d16_source_binding")
    context = PublicContext(view, canonical(messages), canonical(body), canonical(hashes), canonical(original["planning"]))
    ledger = EvidenceLedger(view, checkpoint_id=body["evidence"]["checkpoint_id"])
    for op in expand_projection(original["planning"])["operations"]:
        event = PublicEvent.create(op["call_id"], op["sequence"], op["step"], op["tool"],
            op["arguments"], op["result"], error=op["error"], source_ref=op["source_ref"],
            file_version=op["file_version"])
        require(event.source_hash == op["source_hash"], "d16_source_event")
        ledger.append(event)
    require(ledger.revision_hash == hashes["evidence_ledger_hash"]
            and digest(ledger.export()) == digest(body["evidence"]), "d16_rebuilt_ledger")
    return context, ledger


def replay_execution(directory: Path, ledger: EvidenceLedger, events: list[dict]) -> RollingEvidenceUpdater:
    updater = RollingEvidenceUpdater(PathEvidenceLedger.from_prefix(ledger))
    dispatches = [e["value"] for e in events if e["kind"] == "dispatch"]
    observed = [e["value"] for e in events if e["kind"] == "observation"]
    tools = _rows(directory/"collection/EPR/tools.jsonl")
    for dispatch, item, tool in zip(dispatches, observed, tools, strict=True):
        evidence = item["evidence"]
        require(digest(tool["tool_arguments"]) == dispatch["arguments_hash"], "d16_dispatch")
        event = PublicEvent.create(dispatch["call_id"], evidence["event_sequence"], evidence["available_at_step"],
            tool["tool_name"], tool["tool_arguments"], tool["tool_result"], error=tool["error_type"] is not None,
            source_ref="epr_execution:"+dispatch["step_id"])
        require(event.source_hash == item["event_hash"] and digest(updater.observe(event).summary()) == digest(evidence),
                "d16_observation")
    require(updater.evidence.revision_hash == read(directory/"collection/EPR_result.json")["execution_evidence_hash"],
            "d16_execution_history")
    return updater


def _wire(old: dict, messages: list, declaration: dict) -> dict:
    final, = [tool for tool in old["tools"] if tool["function"]["name"] == "final_answer"]
    clean = get_clean_message_list(messages, role_conversions=tool_role_conversions,
                                   convert_images_to_image_urls=True, flatten_messages_as_text=False)
    return {**old, "messages": clean, "tools": [final, declaration]}


def replay_slot(root: Path, directory: Path, slot: int) -> list[dict]:
    events = _rows(directory/"collection/EPR/epr_audit.jsonl")
    require(all(e["value_hash"] == digest(e["value"]) for e in events), "d16_event_hashes")
    original, = [e["value"] for e in events if e["kind"] == "context"]
    context, ledger = reconstruct(directory, original)
    planner = D16PlanGenerator(root)
    planning = projected_context(context)
    schema = planner.bound_schema(context)
    declaration = get_tool_json_schema(CandidateTool(schema))
    records = read(directory/"renderer_release.json")["measurement_records"]
    jobs = []
    for event in events:
        if event["kind"] not in ("context_budget", "context_budget_blocked"):
            continue
        observed = event["value"]
        measured, = [m for m in records if m["request"]["request_id"] == observed["remote_request_id"]]
        old = measured["request"]["wire"]
        require(render_hash(old) == observed["wire_hash"] == measured["response"]["wire_hash"]
                and observed["prompt_tokens"] == measured["response"]["prompt_tokens"], "d16_meter_binding")
        role = observed["role"]
        if role == "planning":
            frame = json.loads(planning.planning_json)
            messages = planning_messages(planning, planner.prompt)
        else:
            require(role == "final" and len(jobs) == 1, "d16_replay_role")
            updater = replay_execution(directory, ledger, events)
            frame, index = final_projection(context, updater)
            require(len(expand_projection(decode(frame, index))["operations"]) == len(updater.evidence.events),
                    "d16_final_event_count")
            messages = final_messages(frame)
        wire = _wire(old, messages, declaration)
        require(wire["tool_choice"]["function"]["name"] == ("epr_candidate_plan" if role == "planning" else "final_answer"),
                "d16_replay_choice")
        jobs.append(dict(slot=slot, role=role, old_tokens=observed["prompt_tokens"], old_hash=render_hash(old),
                         old_bytes=len(canonical(old).encode()), new_bytes=len(canonical(wire).encode()),
                         new_hash=render_hash(wire), prefix=frame["reusable_prefix"] if role == "planning" else [],
                         wire=wire))
    return jobs


def historical_jobs(root: Path) -> list[dict]:
    verify_d15(root)
    batch = read(root/D15.manifest)
    directory = root/batch["private_output"]
    jobs = []
    for row in read(directory/"report.json")["rows"]:
        if not row["eligible"]:
            continue
        slot = row["slot"]
        task = directory/"tasks"/batch["roster"][slot-1]["run_id"]
        require(sha(task/"artifact_manifest.json") == row["root_sha256"], "d16_history")
        jobs.extend(replay_slot(root, task, slot))
    require(Counter(j["role"] for j in jobs) == {"planning": 19, "final": 7}
            and len({(j["slot"], j["role"]) for j in jobs}) == 26
            and sum(j["old_tokens"] > 6656 for j in jobs) == 14, "d16_historical_coverage")
    return jobs
