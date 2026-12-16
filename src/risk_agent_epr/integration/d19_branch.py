"""Offline D19 integration with function-local bindings. No admission or provider fallback."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

from risk_agent_epr.models import canonical, digest
from .branch import run_epr
from .c7_planner import C7PlanGenerator
from .context import build_context, compact_projection, expand_projection, prefix_ledger
from .d16_planner import TABLE, final_messages
from .d16_projection import encode
from .d19_provenance import Credits, EventLedger, Executor, Policy, Updater, admission
from .d19_view import view
from .harness import scoped
from .planner import PlanGenerator

PROMPT = """Submit exactly one epr_candidate_plan call. No repair. Use only the public goal and observations.
Copy checkpoint_id, view_hash as public_view_hash, ledger_id as budget_ledger_id, and consumed as consumed_budget.
Address all obligation IDs. Include every retained historical ID in preserved_evidence_ids or use [].
Use consecutive step IDs S1 to S5. Emit one closed operation per step. A read_csv or filter_data takes source.
A filter_records or aggregate_records takes depends_on with ONE permitted evidence ID or earlier step ID.
Each filter uses one predicate with string value. Reads and filters return array. Aggregates return object.
Use column, group_by and metric_semantics for aggregates. Count rows with row_count and a numeric column.
Each aggregate must use precisely its requested population. Fresh acquisition is always allowed.
Set tool_attempts and agent_steps to the number of steps, model_requests and joint_tokens to 0,
wall_seconds positive. A separate request handles the answer. """ + TABLE


def context_for(policy):
    def prefix(*args):
        return EventLedger.begin(prefix_ledger(*args),policy)
    return scoped(build_context,public_view=view,prefix_ledger=prefix,ObligationLedger=Credits)


def project_payloads(body, ledger, messages):
    projection = compact_projection(body,ledger,messages)
    before = expand_projection(projection)
    # Record-value compression is storage only. Keep producer and consumer IDs explicit.
    refs = projection["evidence_payload_refs"]
    for event, op in zip(ledger.events,projection["operations"],strict=True):
        eid = f"E{event.sequence:04d}"
        refs[eid] = event.event_id
        if event.sequence > ledger.cutoff and "records_ref" in op:
            parent, = ledger.edges[eid]
            op["records_ref"] = ledger.producers[parent].event_id
    after = expand_projection(projection)
    if before["operations"] != after["operations"] or before["evidence"] != after["evidence"]:
        raise ValueError("projection changed observations")
    return projection


def request(context, policy):
    public = json.loads(context.planning_json)
    if digest(public) != context.hashes["planning_projection_hash"]:
        raise ValueError("context binding")
    frame, index = encode(public)
    frame.pop("reusable_prefix")
    frame["historical_execution_and_credit"] = policy.reuse
    frame["obligation_ids"] = [o["obligation_id"] for o in frame["obligations"]]
    if policy.strong:
        frame["plan_constraints"] = dict(
            populations=[{k:o[k] for k in ("required_scope","required_semantics","column","group_by")}
                         for o in frame["obligations"] if o["group_by"]],
            permitted_inputs=[e["evidence_id"] for e in frame["evidence"]["current"]
                          if policy.reuse and e["status"] in ("TOOL_REPORTED","PUBLIC_RELATION_CHECKED")
                          and e["selection_completeness"] in ("REPORTED_FULL_SOURCE","PUBLIC_TRANSFORM_COMPLETE")],
            path_options=["read_csv","filter_data"], max_steps=5)
    else:
        del frame["obligations"]
        frame.pop("status_scope",None)
    return frame, dict(encoding=index,request_sha256=digest(frame))


class Planner(C7PlanGenerator):
    def __init__(self, root, policy):
        super().__init__(root)
        self.policy = policy
        self.prompt = PROMPT + (" Historical payloads and completed obligations may be reused."
                               if policy.reuse else " Historical observations are for verification only. Use [] for preserved_evidence_ids. Acquire fresh data for execution and recompute every obligation.")

    def bound_schema(self, context):
        schema = super().bound_schema(context)
        props = schema["properties"]
        variants = props["steps"]["items"]["oneOf"]
        variants[:] = [v for v in variants if "aggregate_data" not in v["properties"]["operation"]["enum"]]
        if not self.policy.reuse:
            props["preserved_evidence_ids"] = {"const":[]}
        if self.policy.strong:
            props["addressed_obligation_ids"] = {"const":[o.obligation_id for o in context.view.obligations]}
            fields = props["steps"]["items"]["properties"]
            fields["metric_semantics"] = {"enum":[o.required_semantics for o in context.view.obligations if o.group_by]}
            fields["column"] = {"const":"value"}
            fields["group_by"] = {"const":"group"}
            fields["source"] = {"const":context.view.obligations[0].required_source[0]}
        return schema

    def check_candidate(self,raw,schema):
        super().check_candidate(raw,schema)
        fields = schema["properties"]
        for key in ("addressed_obligation_ids","preserved_evidence_ids"):
            if "const" in fields[key] and raw[key] != fields[key]["const"]:
                raise ValueError("unavailable obligation or credit")
        for i,step in enumerate(raw["steps"],1):
            if step["step_id"] != f"S{i}":
                raise ValueError("nonsequential step")
            if self.policy.strong:
                for k, rule in fields["steps"]["items"]["properties"].items():
                    if k in step and (("const" in rule and step[k] != rule["const"]) or
                                      ("enum" in rule and step[k] not in rule["enum"])):
                        raise ValueError("scope constraint mismatch")

    def planning_tools(self,agent):
        return [agent.tools["final_answer"],self.tool]

    def generate(self, *, context, recorder, **kwargs):
        frame, meta = request(context,self.policy)
        recorder.append("d19_plan_request",dict(frame=frame,policy=self.policy.arm,**meta))
        return PlanGenerator.generate(self,context=replace(context,planning_json=canonical(frame)),recorder=recorder,**kwargs)

    def final_request(self, context, updater, agent, recorder):
        ledger = updater.evidence
        if (ledger.policy != self.policy or ledger.checkpoint_id != context.body["evidence"]["checkpoint_id"]
                or ledger.view.view_hash != context.view.view_hash
                or digest([e.summary() for e in ledger.history[:len(context.body["evidence"]["revisions"])]])
                != digest(context.body["evidence"]["revisions"])):
            raise ValueError("final prefix changed")
        body = dict(context.body,evidence=ledger.export(),obligations=list(updater.obligations.snapshot(ledger)))
        projection = project_payloads(body,ledger,json.loads(context.source_messages_json))
        frame,index = encode(projection,final=True)
        frame.pop("reusable_prefix")
        recorder.append("d19_final_request",dict(frame=frame,index=index,wire_frame_hash=digest(frame)))
        return final_messages(frame),self.planning_tools(agent)


def run_offline(*, arm: str, directory: Path, **kwargs):
    if arm not in ("C","D","E","F"):
        raise ValueError("offline ablation arm required")
    policy = Policy(arm,digest([arm,str(directory.resolve()),kwargs["checkpoint"].checkpoint_id]))
    class BoundPrefix:
        @staticmethod
        def from_prefix(ledger):
            if not isinstance(ledger,EventLedger) or ledger.policy != policy:
                raise PermissionError("branch mismatch")
            return ledger
    runner = scoped(run_epr,build_context=context_for(policy),validate=admission,PathEvidenceLedger=BoundPrefix,
                    RollingEvidenceUpdater=Updater,ControlledExecutor=Executor)
    return runner(directory=directory,planner_factory=lambda root:Planner(root,policy),**kwargs)
