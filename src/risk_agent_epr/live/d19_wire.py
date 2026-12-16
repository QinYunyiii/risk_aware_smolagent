"""Scope the planner, prefix ledger and final projection to one actual D19 branch."""
from __future__ import annotations

from dataclasses import asdict, replace
import json

from risk_agent_epr.integration.d19_branch import Planner, context_for, request, project_payloads
from risk_agent_epr.integration.d19_provenance import Policy, EventLedger, Updater, admission, Executor
from risk_agent_epr.integration.d16_projection import encode
from risk_agent_epr.integration.harness import scoped
from risk_agent_epr.models import canonical, digest
from .d19_roster import ARMS
from .contracts import require


def policy_for(phase,run_id):
    return Policy(ARMS[phase],digest([run_id,phase]))


def planner_class(phase,run_id):
    policy = policy_for(phase,run_id)
    class BoundPlanner(Planner):
        def __init__(self,root):
            super().__init__(root,policy)
    return BoundPlanner


def adapt(function,policy):
    class Prefix:
        @staticmethod
        def from_prefix(ledger):
            require(isinstance(ledger,EventLedger) and ledger.policy==policy,"d19_branch_identity")
            return ledger
    return scoped(function,build_context=context_for(policy),validate=admission,PathEvidenceLedger=Prefix,
                  RollingEvidenceUpdater=Updater,ControlledExecutor=Executor)


def prepared(context,policy):
    frame,_ = request(context,policy)
    return replace(context,planning_json=canonical(frame))


def terminal(context,updater):
    ledger = updater.evidence
    require(all(r["status"]=="PUBLICLY_SUPPORTED" for r in updater.obligations.snapshot(ledger)),
            "d19_unfinished_terminal")
    body = dict(context.body,evidence=ledger.export(),obligations=list(updater.obligations.snapshot(ledger)))
    projection = project_payloads(body,ledger,json.loads(context.source_messages_json))
    frame,index = encode(projection,final=True)
    frame.pop("reusable_prefix")
    return frame,index


def final_wire(context,prefix,agent,runtime,sent):
    from .d17 import execution_messages
    # Independent reconstruction from the authoritative prefix, actual calls and observations.
    class Prefix:
        @staticmethod
        def from_prefix(ledger):
            return EventLedger.begin(ledger,ledger.policy)
    return scoped(execution_messages,RollingEvidenceUpdater=Updater,PathEvidenceLedger=Prefix,
            arguments_for=lambda step,ledger,bindings:ledger.bind(step,bindings),
            final_projection=terminal)(context,prefix,agent,runtime,sent)


def rebuild(directory, payload, phase, run_id):
    from risk_agent_epr.integration.d16_replay import reconstruct
    from risk_agent_epr.integration.d19_view import parse
    from risk_agent_epr.public import PublicTaskView
    class Public:
        @staticmethod
        def from_public(fields):
            return parse(PublicTaskView.from_public(fields))
    context,ledger = scoped(reconstruct,PublicTaskView=Public)(directory,payload)
    return context,EventLedger.begin(ledger,policy_for(phase,run_id))


def verify_requests(directory, grant, providers, schema, wire, phase):
    from pathlib import Path
    from smolagents.models import get_tool_json_schema
    from risk_agent_epr.candidate import parse_candidate
    from risk_agent_epr.integration.d16_planner import final_messages
    from risk_agent_epr.integration.planner import CandidateTool, planning_messages
    from risk_agent_epr.models import PublicEvent, Budget
    from .c6_offline import read
    root = Path(__file__).resolve().parents[3]
    registry = providers[0]["wire"][0]["context_wire"]["tools"]
    require(digest(registry)==grant["tool_schema_hash"],"d19_source_contract")
    answer, = [t for t in registry if t["function"]["name"]=="final_answer"]
    tools = [answer,get_tool_json_schema(CandidateTool(schema))]
    path = directory/"collection"/phase
    events = [json.loads(line) for line in (path/"epr_audit.jsonl").read_text().splitlines()]
    def items(k):
        return [e["value"] for e in events if e["kind"]==k]
    original, = items("context")
    context,ledger = rebuild(directory,original,phase,grant["run_id"])
    generator = planner_class(phase,grant["run_id"])(root)
    require(generator.bound_schema(context)==schema,"d19_bound_schema")
    frame,index = request(context,ledger.policy)
    require(items("d19_plan_request")==[dict(frame=frame,policy=ledger.policy.arm,**index)],"d19_planning_sidecar")
    messages = [planning_messages(prepared(context,ledger.policy),generator.prompt)]
    final = items("d19_final_request")
    require(len(final)<=1 and (len(wire)!=2 or final),"d19_final_count")
    updater = Updater(ledger)
    if items("candidate"):
        candidate, = items("candidate")
        raw = candidate["raw"]
        plan = parse_candidate(raw)
        f = context.body["budget"]
        frame = Budget.create(f["ledger_id"],f["limits"],f["consumed"],reserved=f["reserved"],
                              minimum_followup=f["minimum_followup"])
        decision = admission(context.view,ledger,plan,frame,at_step=ledger.step,obligations=updater.obligations)
        original_decision, = items("initial_validation")
        require(digest(decision.to_dict())==digest(original_decision["result"]),"d19_independent_decision")
        dispatches,observations = items("dispatch"),items("observation")
        require(not dispatches or decision.decision=="ACCEPT","d19_no_unapproved_execution")
        calls = [json.loads(x) for x in (path/"tools.jsonl").read_text().splitlines()] if (path/"tools.jsonl").exists() else []
        bindings = {}
        for step,sent,observed,tool,bound in zip(plan.steps[:len(dispatches)],dispatches,observations,calls,
                                                  items("producer_binding"),strict=True):
            arguments = ledger.bind(step,bindings)
            require(sent["step_id"]==step.step_id==bound["step"] and bound["branch"]==asdict(ledger.policy)
                    and digest(arguments)==sent["arguments_hash"]==
                    bound["args_hash"]==digest(tool["tool_arguments"]) and tool["tool_name"]==step.operation,
                    "d19_replayed_binding")
            evidence = observed["evidence"]
            event = PublicEvent.create(sent["call_id"],len(ledger.events)+1,evidence["available_at_step"],step.operation,
                        arguments,tool["tool_result"],error=tool["error_type"] is not None,source_ref="epr_execution:"+step.step_id)
            e = updater.observe(event)
            require(event.source_hash==observed["event_hash"] and digest(e.summary())==digest(evidence)
                    and bound["producer"]==ledger.audit[-1]["parent"],"d19_replayed_producer")
            bindings[step.step_id] = e.evidence_id
        result = read(path/"result.json")
        require(bool(items("d19_execution")) == ("execution_evidence_hash" in result),"d19_receipt_membership")
        if items("d19_execution"):
            record, = items("d19_execution")
            credits = {r["obligation_id"]:[k for k in r["supporting_evidence_ids"]
                       if k in plan.preserved_evidence_ids and ledger.producers[k].origin=="history"]
                       for r in updater.obligations.snapshot(ledger)}
            require(record==dict(policy=asdict(ledger.policy),receipts=ledger.audit,credit=credits)
                    and (ledger.policy.reuse or not any(credits.values()))
                    and ledger.revision_hash==result["execution_evidence_hash"],
                    "d19_execution_proof")
        if final:
            require(len(dispatches)==len(plan.steps),"d19_terminal_step_count")
            frame,index = terminal(context,updater)
            require(final==[dict(frame=frame,index=index,wire_frame_hash=digest(frame))],"d19_terminal_sidecar")
            messages.append(final_messages(frame))
    for row,expected in zip(wire,messages[:len(wire)],strict=True):
        body = row["context_wire"]
        require(body["messages"]==[dict(role=m.role,content=m.content) for m in expected] and
                body["tools"]==tools,"d19_wire_unchanged")
