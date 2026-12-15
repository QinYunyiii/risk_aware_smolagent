"""D17 admission and independent verification of the D16 public requests."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from smolagents.memory import ActionStep
from smolagents.models import get_tool_json_schema

from risk_agent_epr.candidate import parse_candidate
from risk_agent_epr.integration.d16_planner import FINAL, PROMPT, final_messages, final_projection, projected_context
from risk_agent_epr.integration.d16_projection import VERSION, encode
from risk_agent_epr.integration.d16_replay import reconstruct, replay_execution
from risk_agent_epr.integration.executor import arguments_for
from risk_agent_epr.integration.path_evidence import PathEvidenceLedger
from risk_agent_epr.integration.planner import CandidateTool, planning_messages
from risk_agent_epr.models import PublicEvent, canonical, digest
from risk_agent_epr.updater import RollingEvidenceUpdater
from .c6_offline import read
from .contracts import D17, D18, planner_for, require, sha

D16_TESTS = "c93568940a73fb1a1be5fb7200391d9d545ec49be5a9f137e5350e51d4988dad"
D16_WINDOW = "15a9ef94627101307b973c247569a817051f86f4caf321d0ff107757eb7c3011"


def verify_d16(root: Path) -> dict:
    tests = root/"docs/phase2/audits/p2_d16_offline_20261215.json"
    window = root/"docs/phase2/audits/p2_d16_context_20261215.json"
    require(sha(tests) == D16_TESTS and sha(window) == D16_WINDOW, "d17_d16_history")
    previous = read(tests)
    cpu = read(window)
    require(previous["tests"]["engineering_checks"] == cpu["status"] == "PASS"
            and cpu["replay_sha256"] == previous["raw_replay_sha256"] and len(cpu["rows"]) == 26
            and all(r["new_tokens"] <= 6656 for r in cpu["rows"]), "d17_d16_readiness")
    for file, expected in previous["code"].items():
        if "/integration/" in file:
            require(sha(root/file) == expected, "d17_changed_d16_integration")
    return dict(tests=D16_TESTS, window=D16_WINDOW)


def request_contract(protocol=D17) -> dict:
    if protocol is D18:
        from .d18 import D17_PREFIX, D17_STOP
        return {**request_contract(), "version": VERSION + "+d18-positions-v1",
                "planning_sha256": hashlib.sha256(planner_for(protocol).prompt.encode()).hexdigest(),
                "history": [D16_TESTS, D16_WINDOW, D17_PREFIX, D17_STOP]}
    return dict(version=VERSION, planning_sha256=hashlib.sha256(PROMPT.encode()).hexdigest(),
                final_sha256=hashlib.sha256(FINAL.encode()).hexdigest(),
                tools=["final_answer", CandidateTool.name], history=[D16_TESTS, D16_WINDOW])


def execution_messages(context, prefix, agent, runtime, sent: dict) -> list:
    """Recompute from the admitted plan, actual Agent memory and local tool history before sending."""
    calls = sent["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"]
    require(len(calls) == 1 and calls[0]["function"]["name"] == CandidateTool.name, "d17_plan_call")
    args = calls[0]["function"]["arguments"]
    plan = parse_candidate((json.loads(args) if isinstance(args, str) else args)["candidate"])
    updater = RollingEvidenceUpdater(PathEvidenceLedger.from_prefix(prefix))
    start = len(prefix.events)
    actions = [(s.step_number, c) for s in agent.memory.steps if isinstance(s, ActionStep)
               for c in s.tool_calls or [] if c.name != "final_answer"]
    history = runtime.tool_history
    require(len(actions) == len(history) == start + len(plan.steps), "d17_execution_count")
    for event, (number, call), row in zip(prefix.events, actions[:start], history[:start], strict=True):
        require(call.id == event.event_id and call.name == event.tool == row.tool_name and number == event.step
                and digest(call.arguments) == digest(event.arguments) == digest(dict(row.tool_arguments))
                and digest(event.result) == digest(row.tool_result) and event.error == (row.error_type is not None),
                "d17_changed_prefix")
    bindings = {}
    for i, (step, (number, call), row) in enumerate(zip(plan.steps, actions[start:], history[start:], strict=True), start+1):
        expected = arguments_for(step, updater.evidence, bindings)
        require(call.name == row.tool_name == step.operation and row.error_type is None
                and digest(expected) == digest(call.arguments) == digest(dict(row.tool_arguments)), "d17_dispatch")
        event = PublicEvent.create(call.id, i, number, step.operation, expected, row.tool_result, error=False,
                                   source_ref="epr_execution:"+step.step_id)
        bindings[step.step_id] = updater.observe(event).evidence_id
    frame, _ = final_projection(context, updater)
    return final_messages(frame)


def verify_requests(directory: Path, grant: dict, providers: list, schema: dict, wire: list, *, protocol=D17) -> None:
    """Rebuild both projections from original sealed observations, without trusting the sidecars."""
    source, = [p for p in providers if p["phase"] == "source"]
    registry = source["wire"][0]["context_wire"]["tools"]
    require(digest(registry) == grant["tool_schema_hash"], "d17_source_registry")
    answer, = [t for t in registry if t["function"]["name"] == "final_answer"]
    tools = [answer, get_tool_json_schema(CandidateTool(schema))]
    contract = request_contract(protocol)
    require(grant["prompt_hashes"]["epr_final_answer"] == contract["final_sha256"]
            and grant["prompt_hashes"]["epr_candidate"] == contract["planning_sha256"], "d17_prompt_hash")
    path = directory/"collection/EPR/epr_audit.jsonl"
    events = [json.loads(line) for line in path.read_bytes().splitlines()]
    original, = [e["value"] for e in events if e["kind"] == "context"]
    context, ledger = reconstruct(directory, original)
    generator = planner_for(protocol)(Path(__file__).resolve().parents[3])
    require(canonical(generator.bound_schema(context)) == canonical(schema), "d17_bound_schema")
    planning, = [e["value"] for e in events if e["kind"] == "d16_planning"]
    frame, index = encode(original["planning"])
    require(digest(planning) == digest(dict(frame=frame, index=index)), "d17_planning_sidecar")
    from risk_agent_epr.integration.d18_planner import prepare_context
    request = prepare_context(context) if protocol is D18 else projected_context(context)
    messages = [planning_messages(request, generator.prompt)]
    final = [e["value"] for e in events if e["kind"] == "d16_final"]
    require(len(final) <= 1 and (len(wire) != 2 or final), "d17_final_count")
    if final:
        updater = replay_execution(directory, ledger, events)
        frame, index = final_projection(context, updater)
        require(digest(final[0]) == digest(dict(frame=frame, index=index, ledger_hash=updater.evidence.revision_hash)),
                "d17_final_sidecar")
        messages.append(final_messages(frame))
    for row, expected in zip(wire, messages[:len(wire)], strict=True):
        body = row["context_wire"]
        require(body["messages"] == [dict(role=m.role, content=m.content) for m in expected]
                and json.dumps(body["tools"]) == json.dumps(tools), "d17_public_request")
