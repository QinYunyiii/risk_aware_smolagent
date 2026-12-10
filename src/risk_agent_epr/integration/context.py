"""Explicit public projection from restored Agent state, never from a TaskSpec."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json

from smolagents.memory import ActionStep
from risk_agent.agent import AgentStateAdapter
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent_epr.ledger import EvidenceLedger, ObligationLedger
from risk_agent_epr.models import PublicEvent, canonical, digest
from risk_agent_epr.public import PublicTaskView

CONTEXT_VERSION = "p2-d10c-public-context-v1"
CONTEXT_FIELDS = frozenset({"public_task", "public_view", "evidence", "obligations", "budget",
                            "visible_errors", "source_prefix_hash", "version"})


def public_view(public_task, tools, checkpoint_id: str) -> PublicTaskView:
    registry = {t.name: dict(description=t.description, inputs=t.inputs,
                output_type=t.output_type, output_schema=getattr(t, "output_schema", None)) for t in tools}
    return PublicTaskView.from_public(dict(task_id=public_task.task_id, template_id=public_task.template_id,
        domain=public_task.domain, public_goal=public_task.prompt, public_tool_contracts=registry,
        answer_contract_ref=public_task.task_id+":original_answer_contract", public_definition_ref=public_task.task_id+":original_public_goal"))


def prefix_ledger(view: PublicTaskView, checkpoint_id: str, agent, runtime) -> EvidenceLedger:
    """Only public tool arguments/results/errors, matched to actual memory calls."""
    ledger = EvidenceLedger(view, checkpoint_id=checkpoint_id)
    calls = [(s.step_number, c) for s in agent.memory.steps if isinstance(s, ActionStep)
             for c in s.tool_calls or [] if c.name != "final_answer"]
    for index, entry in enumerate(runtime.tool_history, 1):
        match = next((i for i, (step, call) in enumerate(calls)
                      if call.name == entry.tool_name and call.arguments == entry.tool_arguments), None)
        if match is None:
            raise ValueError("public_history_not_linked_to_agent_memory")
        step, call = calls.pop(match)
        if step > agent.step_number:
            raise ValueError("future_source_observation")
        ledger.append(PublicEvent.create(call.id, index, step, entry.tool_name, dict(entry.tool_arguments),
            entry.tool_result, error=entry.error_type is not None, source_ref=f"{checkpoint_id}:source_tool:{index}"))
    return ledger


@dataclass(frozen=True)
class PublicContext:
    view: PublicTaskView
    source_messages_json: str
    body_json: str
    hashes_json: str
    planning_json: str

    @property
    def hashes(self) -> dict:
        return json.loads(self.hashes_json)

    @property
    def body(self) -> dict:
        return json.loads(self.body_json)


def build_context(*, public_task, agent, runtime, tools, checkpoint_id, budget,
                  ledger=None, code_version=CONTEXT_VERSION) -> tuple[PublicContext, EvidenceLedger, ObligationLedger]:
    # public_task is PublicAnswerTask, not the evaluator TaskSpec.
    view = public_view(public_task, tools, checkpoint_id)
    ledger = ledger or prefix_ledger(view, checkpoint_id, agent, runtime)
    if ledger.view.view_hash != view.view_hash or ledger.step > agent.step_number:
        raise ValueError("public_ledger_view_or_time_mismatch")
    obligations = ObligationLedger(view)
    obligation_snapshot = obligations.update(ledger)
    snapshot = AgentStateAdapter.capture(agent)
    messages = snapshot.payload["canonical_next_model_input"]
    source_hash = canonical_hash(messages)
    body = dict(public_task=asdict(public_task), public_view={**view.summary(), "public_goal": view.public_goal,
        "public_tool_contracts": json.loads(view.public_tool_contracts_json)}, evidence=ledger.export(),
        obligations=list(obligation_snapshot), budget=dict(ledger_id=budget.ledger_id,
            limits=json.loads(budget.limits_json), consumed=json.loads(budget.consumed_json),
            reserved=json.loads(budget.reserved_json), minimum_followup=json.loads(budget.minimum_followup_json),
            remaining=budget.remaining),
        visible_errors=[str(s.error) for s in agent.memory.steps if isinstance(s, ActionStep) and s.error is not None],
        source_prefix_hash=source_hash, version=CONTEXT_VERSION)
    if set(body) != CONTEXT_FIELDS:
        raise ValueError("public_context_allowlist_mismatch")
    hashes = dict(source_prefix_hash=source_hash, public_task_view_hash=view.view_hash,
        evidence_ledger_hash=ledger.revision_hash, obligation_ledger_hash=digest(obligation_snapshot),
        budget_ledger_hash=digest(body["budget"]), context_hash=digest(body), build_code_version=code_version)
    planning = compact_projection(body, ledger, messages)
    hashes["planning_projection_hash"] = digest(planning)
    return PublicContext(view, canonical(messages), canonical(body), canonical(hashes), canonical(planning)), ledger, obligations


def compact_projection(body: dict, ledger: EvidenceLedger, source_messages: list) -> dict:
    """Project the public frame once. Original observations remain recoverable by ID."""
    view = body["public_view"]
    operations = []
    payloads = {}
    for event in ledger.events:
        arguments = dict(event.arguments)
        # Reference identical prior public rows; keep the first occurrence inline.
        records = arguments.get("records")
        if isinstance(records, list) and digest(records) in payloads:
            arguments["records"] = {"from_event": payloads[digest(records)]}
        operations.append(dict(call_id=event.event_id, source_ref=event.source_ref, source_hash=event.source_hash,
            step=event.step, sequence=event.sequence, tool=event.tool, arguments=arguments,
            error=event.error, result=event.result))
        payloads[digest(event.result)] = event.event_id
    # Prior model text can contain partial work. Keep its attribution distinct from tool evidence.
    notes = []
    for i, message in enumerate(source_messages):
        content = message["content"]
        if message["role"] == "assistant" and content:
            if isinstance(content, list) and all(part == {"type":"text", "text":""} for part in content):
                continue
            notes.append(dict(source_message=i, content=content))
    return dict(prior_assistant_notes=notes, version="epr-planning-v2", public_task=body["public_task"],
        public_view={k: view[k] for k in ("view_hash", "allowed_operations", "answer_contract_ref",
                                         "public_definition_ref", "goal_kind", "extraction_status")},
        evidence=dict(checkpoint_id=ledger.checkpoint_id, current=body["evidence"]["current"],
                      revision_hash=ledger.revision_hash),
        operations=operations, obligations=body["obligations"], budget=body["budget"],
        visible_errors=body["visible_errors"], source_prefix_hash=body["source_prefix_hash"])
