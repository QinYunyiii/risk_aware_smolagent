"""Branch-local grants for execution, separate from immutable observation and verification."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
import re

from risk_agent_epr.ledger import ObligationLedger, matches
from risk_agent_epr.models import Issue, ValidationResult, canonical, digest
from risk_agent_epr.updater import RollingEvidenceUpdater
from risk_agent_epr.validator import validate
from .executor import ControlledExecutor, arguments_for, residual
from .harness import scoped
from .path_evidence import PathEvidenceLedger


@dataclass(frozen=True)
class Policy:
    arm: str
    branch: str

    def __post_init__(self):
        if self.arm not in ("C","D","E","F","G1","G2") or not self.branch:
            raise ValueError("invalid D19 policy")

    @property
    def reuse(self):
        return self.arm in ("C","E","G1","G2")

    @property
    def strong(self):
        return self.arm in ("C","D","G1")


@dataclass(frozen=True)
class Producer:
    checkpoint: str
    branch: str
    arm: str
    event_id: str
    event_hash: str
    evidence_id: str
    revision: int
    step: int
    sequence: int
    owner: str
    version: str
    origin: str
    production_step: str
    evidence_hash: str


def exact(obligation, owner, scope, semantics, column, group_by, unit=None):
    if semantics in ("sum", "row_count", "mean") and set(scope) != set(obligation.required_scope):
        return False
    return matches(obligation, owner, scope, semantics, column, group_by, unit)


class EventLedger(PathEvidenceLedger):
    """Resolve a new records input using its dispatch receipt, never reverse lookup by value."""
    @classmethod
    def begin(cls, prefix, policy):
        ledger = cls.from_prefix(prefix)
        ledger.cutoff = len(prefix.events)
        ledger.policy = policy
        ledger.pending = None
        ledger.producers, ledger.edges, ledger.audit = {}, {}, []
        for i, event in enumerate(prefix.events,1):
            eid = f"E{i:04d}"
            e = prefix.current[eid]
            if event.sequence != i or event.step != e.available_at_step or e.event_sequence != i:
                raise ValueError("invalid source evidence sequence")
            ledger.producers[eid] = ledger.identity(e, event, "source")
            ledger.edges[eid] = tuple(e.transformation_lineage)
        return ledger

    def identity(self, e, event, step):
        return Producer(self.checkpoint_id, self.policy.branch, self.policy.arm, event.event_id, event.source_hash,
                        e.evidence_id, e.revision, event.step, event.sequence, e.data_owner,
                        e.file_version or "snapshot:"+self.checkpoint_id,
                        "history" if event.sequence <= self.cutoff else "new", step, digest(e.summary()))

    def clone(self):
        raise PermissionError("new branch must start from the original prefix")

    def authorize(self, eid, *, verify=False, seen=()):
        if eid in seen or eid not in self.producers or eid not in self.current:
            raise PermissionError("unbound evidence")
        e = self.current[eid]
        token = self.producers[eid]
        event = self.events[e.event_sequence-1]
        current = self.identity(e, event, "source" if event.sequence <= self.cutoff else
                                event.source_ref.removeprefix("epr_execution:"))
        if (token != current or e.status not in ("TOOL_REPORTED","PUBLIC_RELATION_CHECKED")
                or e.selection_completeness not in ("REPORTED_FULL_SOURCE","PUBLIC_TRANSFORM_COMPLETE")
                or e.data_owner == "UNKNOWN" or e.invalidation_ref is not None
                or event.error or digest(event.result) != digest(e.payload)):
            raise PermissionError("producer identity, version or validity changed")
        if not verify and token.origin == "history" and not self.policy.reuse:
            raise PermissionError("historical execution and credit disabled")
        expected_edges = () if event.tool == "filter_data" and token.origin == "new" else e.transformation_lineage
        if self.edges[eid] != expected_edges:
            raise PermissionError("execution lineage changed")
        for parent in self.edges[eid]:
            source = self.authorize(parent, verify=verify, seen=(*seen,eid))
            if source.sequence >= token.sequence or token.owner != source.owner or token.version != source.version:
                raise PermissionError("invalid execution ancestry")
        return token

    def bind(self, step, bindings):
        if not re.fullmatch(r"S[1-5]",step.step_id) or step.step_id in bindings:
            raise PermissionError("invalid or duplicate production step")
        if self.pending is not None:
            raise PermissionError("unconsumed dispatch")
        source = None
        if step.depends_on:
            ref, = step.depends_on
            if ref.startswith("E"):
                source = self.authorize(ref)
                if source.origin != "history":
                    raise PermissionError("new evidence must use a declared step")
            else:
                if ref not in bindings:
                    raise PermissionError("step not produced")
                source = self.authorize(bindings[ref])
                if source.origin != "new" or source.production_step != ref:
                    raise PermissionError("step alias")
        arguments = arguments_for(step, self, bindings)
        if ("records" in arguments) != (source is not None):
            raise PermissionError("unbound records")
        self.pending = (step, source, digest(arguments), self.revision_hash)
        return arguments

    def resolve_records(self, rows):
        if self.pending is None or self.pending[1] is None:
            raise PermissionError("dispatch proof required")
        source = self.pending[1]
        if self.authorize(source.evidence_id) != source:
            raise PermissionError("producer changed")
        e = self.current[source.evidence_id]
        if canonical(rows) != e.payload_json:
            raise PermissionError("input differs from bound producer")
        return e, "EXACT_PUBLIC_DATAFLOW"

    def append(self, event):
        if self.pending is None:
            raise PermissionError("missing dispatch receipt")
        step, source, args_hash, revision = self.pending
        if (revision != self.revision_hash or event.source_ref != "epr_execution:"+step.step_id
                or step.operation != event.tool or digest(event.arguments) != args_hash
                or event.sequence != len(self.events)+1 or event.step <= self.step
                or (source and event.file_version is not None and event.file_version != source.version)):
            raise PermissionError("mismatched event")
        item = super().append(event)
        self.pending = None
        identity = self.identity(item,event,step.step_id)
        self.producers[item.evidence_id] = identity
        self.edges[item.evidence_id] = (source.evidence_id,) if source else ()
        proof = []
        if event.tool == "filter_data":
            proof = [asdict(self.authorize(k,verify=True)) for k in item.transformation_lineage]
        self.audit.append(dict(producer=asdict(identity), parent=asdict(source) if source else None,
                     verification_only=proof, history_payload=bool(source and source.origin=="history"),
                     new_step_transfer=bool(source and source.origin=="new"),
                     path_acquisition=event.tool in ("read_csv","filter_data"),
                     recomputation=not event.error and any(e.tool == event.tool and
                          e.arguments_json == event.arguments_json and not e.error for e in self.events[:self.cutoff])))
        return item


class Credits(ObligationLedger):
    def snapshot(self, evidence):
        rows = scoped(ObligationLedger.snapshot, matches=exact)(self, evidence)
        for row in rows:
            ids = []
            for eid in row["supporting_evidence_ids"]:
                try:
                    evidence.authorize(eid)
                except PermissionError:
                    continue
                ids.append(eid)
            if not ids and row["status"] == "PUBLICLY_SUPPORTED":
                row["status"] = "UNRESOLVED"
            row["supporting_evidence_ids"] = ids
        return rows


class Updater(RollingEvidenceUpdater):
    def __init__(self, ledger):
        self.evidence = ledger
        self.obligations = Credits(ledger.view)
        self.obligations.update(ledger)


def admission(view, ledger, plan, budget, *, at_step, obligations=None):
    verdict = scoped(validate,matches=exact)(view, ledger, plan, budget, at_step=at_step, obligations=obligations)
    if verdict.decision != "ACCEPT":
        return verdict
    def reject(code):
        return ValidationResult("REJECT",(Issue(code,"D19 execution policy"),),(), ledger.revision_hash)
    estimate = json.loads(plan.budget_estimate_json)
    if (plan.phase != "PROPOSED" or plan.final_output_json or not 1 <= len(plan.steps) <= 5
            or any(estimate[k] != len(plan.steps) for k in ("agent_steps","tool_attempts"))
            or estimate["joint_tokens"] or estimate["model_requests"] or estimate["wall_seconds"] <= 0):
        return reject("INVALID_CONTROLLED_PLAN")
    if not isinstance(ledger, EventLedger):
        return reject("UNBOUND_POLICY")
    try:
        for eid in plan.preserved_evidence_ids:
            ledger.authorize(eid)
        scopes = {eid: set(e.source_scope) for eid,e in ledger.current.items()
                  if e.metric_semantics in ("records","filtered_records")}
        required = {p for o in view.obligations for p in o.required_scope}
        metrics = {o.required_semantics:o for o in view.obligations if o.group_by}
        emitted = set()
        for step in plan.steps:
            if not re.fullmatch(r"S[1-5]",step.step_id) or step.reason_evidence_ids:
                return reject("INVALID_STEP_REFERENCE")
            if step.operation in ("read_csv","filter_data"):
                if step.source != view.obligations[0].required_source[0] or step.depends_on:
                    return reject("INVALID_PATH")
                if step.operation == "filter_data" and not any(
                    e.data_owner == step.source and e.metric_semantics == "records" and e.status == "TOOL_REPORTED"
                    for e in ledger.current.values()):
                    return reject("NO_PUBLIC_PATH_VERIFICATION")
                scope = set()
            elif step.operation in ("filter_records","aggregate_records") and len(step.depends_on) == 1:
                parent, = step.depends_on
                if parent not in scopes:
                    return reject("UNBOUND_RECORD_INPUT")
                if parent.startswith("E"):
                    ledger.authorize(parent)
                scope = scopes[parent].copy()
            else:
                return reject("UNSUPPORTED_D19_OPERATION")
            if step.operation.startswith("filter"):
                if len(step.predicates) != 1 or step.predicates[0] in scope or step.predicates[0] not in required:
                    return reject("REPEATED_OR_IRRELEVANT_FILTER")
                scope.update(step.predicates)
            if step.operation == "aggregate_records":
                metric = step.metric_semantics
                if (metric not in metrics or metric in emitted or not exact(metrics[metric],
                        view.obligations[0].required_source[0],scope,metric,step.column,step.group_by)):
                    return reject("DUPLICATE_OR_WRONG_METRIC_SCOPE")
                emitted.add(metric)
            else:
                scopes[step.step_id] = scope
    except PermissionError:
        return reject("EXECUTION_EVIDENCE_DENIED")
    return verdict


def project(plan, remaining, bindings, updater, budget):
    projected, frame = residual(plan, remaining, bindings, updater, budget)
    ledger = updater.evidence
    permitted = tuple(eid for eid in projected.preserved_evidence_ids
                      if ledger.policy.reuse or ledger.producers[eid].origin == "new")
    return replace(projected, preserved_evidence_ids=permitted), frame


class Executor(ControlledExecutor):
    """Use the protected dispatcher, changing only the local residual and binding functions."""
    def execute(self, plan, *, admission_decision, before_dispatch=None):
        ledger = self.updater.evidence
        if (not isinstance(ledger,EventLedger) or ledger.revision_hash != admission_decision.ledger_revision_hash
                or self.bindings or ledger.pending or len(ledger.events) != ledger.cutoff):
            raise PermissionError("fresh admitted prefix required")
        original = ledger.policy
        def preflight(step, arguments):
            if before_dispatch:
                before_dispatch(step,arguments)
            if (ledger.policy != original or ledger.pending is None or ledger.pending[0] != step
                    or ledger.pending[3] != ledger.revision_hash):
                raise PermissionError("branch changed before dispatch")
            parent = ledger.pending[1]
            if parent and ledger.authorize(parent.evidence_id) != parent:
                raise PermissionError("changed parent")
            self.recorder.append("producer_binding", dict(step=step.step_id, branch=asdict(original),
                                 producer=asdict(parent) if parent else None, args_hash=digest(arguments)))
        execute = scoped(ControlledExecutor.execute, validate=admission, residual=project,
                         arguments_for=lambda step,ledger,bindings:ledger.bind(step,bindings))
        status = execute(self,plan,admission_decision=admission_decision,before_dispatch=preflight)
        credits = {r["obligation_id"]:[eid for eid in r["supporting_evidence_ids"]
                   if eid in plan.preserved_evidence_ids and ledger.producers[eid].origin == "history"]
                   for r in self.updater.obligations.snapshot(ledger)}
        self.recorder.append("d19_execution",dict(policy=asdict(original), receipts=ledger.audit, credit=credits))
        if status == "EXECUTED" and any(r["status"] != "PUBLICLY_SUPPORTED"
                                       for r in self.updater.obligations.snapshot(ledger)):
            raise PermissionError("unsupported terminal obligation")
        return status


def opportunities(ledger, frame):
    """Pre-arm, feasibility under identical tool/step/model reserves and a public population."""
    largest = max((o.required_scope for o in ledger.view.obligations if o.group_by),key=len)
    goals = [o for o in ledger.view.obligations if o.group_by]
    payload, credit = [], []
    for eid,e in ledger.current.items():
        if e.data_owner != goals[0].required_source[0] or e.metric_semantics not in ("records","filtered_records"):
            continue
        if (e.status not in ("TOOL_REPORTED","PUBLIC_RELATION_CHECKED")
                or e.selection_completeness not in ("REPORTED_FULL_SOURCE","PUBLIC_TRANSFORM_COMPLETE")
                or not set(e.source_scope) <= set(largest)):
            continue
        # A narrower scope cannot supply a wider population. Count only usable
        # chains, including an available root for the other requested population.
        missing = sum(not set(e.source_scope) <= set(o.required_scope) for o in goals)
        tools = len(largest)-len(e.source_scope)+len(goals)+missing
        remaining = frame.remaining
        if (tools > min(5,remaining["tool_attempts"]) or remaining["agent_steps"] < tools+2
                or remaining["joint_tokens"] < 18432 or remaining["model_requests"] < 2
                or remaining["wall_seconds"] < 60+tools):
            continue
        payload.append(eid)
        if e.lock_eligibility == "VERIFIED_PRESERVE" and any(exact(o,e.data_owner,e.source_scope,
                e.metric_semantics,e.column,e.group_by,e.unit) for o in ledger.view.obligations):
            credit.append(eid)
    return dict(payload=payload,credit=credit)
