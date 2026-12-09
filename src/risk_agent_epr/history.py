"""Read-only public projection of frozen paths; no labels imported here.

History parsing is outside the algorithm. This module never imports Agent,
CheckpointManager, TaskSpec loader, Fault adapters or Verifier. Files are checked
against the original manifest and the D10-A fragment hashes before projection.
"""
from __future__ import annotations

from dataclasses import asdict, replace
import json
from pathlib import Path
import yaml

from risk_agent_d10a.evidence import EvidenceStore, digest as historical_digest

from .ledger import EvidenceLedger, ObligationLedger
from .models import Budget, CandidatePlan, PlanStep, Predicate, PublicEvent, canonical, digest
from .public import PublicTaskView
from .validator import validate
from .updater import RollingEvidenceUpdater


class PublicHistoryReader:
    def __init__(self, root: Path):
        self.root = root
        self.store = EvidenceStore(root)
        envelope = json.loads((root/"docs/phase2/audits/p2_d10a_evidence_preservation.json").read_text())
        # The historical JSON envelope mixes public references and posthoc
        # analysis. Project it immediately; do not retain its outcome/usage fields.
        inventories = []
        for row in envelope["checkpoints"]:
            projected = {k: row[k] for k in ("checkpoint_id", "task_id", "checkpoint_step", "source_provider_refs")}
            projected["snapshot_refs"] = [r for r in row["snapshot_refs"] if envelope["reference_catalog"][r]["path"].endswith(("/agent_state.json", "/runtime_state.json"))]
            projected["public_evidence"] = [{k: e[k] for k in ("source_ref", "step") if k in e} for e in row["public_evidence"]]
            inventories.append(projected)
        timelines = {cp: {action: [{k: e[k] for k in ("kind", "source_ref", "step") if k in e}
                                  for e in events if e["kind"] in ("tool", "terminal")]
                          for action, events in actions.items()} for cp, actions in envelope["event_timelines"].items()}
        self.document = dict(checkpoints=inventories, event_timelines=timelines,
            preaction_features=[{k: row[k] for k in ("checkpoint_id", "template_id", "domain")} for row in envelope["preaction_features"]])
        permitted = {e["source_ref"] for row in inventories for e in row["public_evidence"]}
        permitted.update(r for row in inventories for r in row["snapshot_refs"])
        permitted.update(e["source_ref"] for actions in timelines.values() for events in actions.values() for e in events)
        self.catalog = {key: envelope["reference_catalog"][key] for key in permitted}
        del envelope
        self.metadata = {row["checkpoint_id"]: {k: row[k] for k in ("template_id", "domain")}
                         for row in self.document["preaction_features"]}
        self.limits = yaml.safe_load((root/"configs/p2_d9_budget_plan_v1.yaml").read_text())["source_and_each_branch_total"]

    def fragment(self, ref_id: str):
        reference = self.catalog[ref_id]
        if reference["phase"] == "LABEL_ONLY_POSTHOC" or reference["path"].endswith("/results.json"):
            raise ValueError("Historical label files are outside PublicHistoryReader")
        path = self.store.verify(reference["path"])
        if self.store.members[reference["path"]]["sha256"] != reference["sha256"]:
            raise ValueError("D10-A reference differs from the frozen artifact")
        value = self.store.read(path)
        if reference["selector"]:
            for component in reference["selector"][1:].split("/"):
                component = component.replace("~1", "/").replace("~0", "~")
                value = value[int(component)] if isinstance(value, list) else value[component]
        if historical_digest(value) != reference["fragment_sha256"]:
            raise ValueError("D10-A fragment hash mismatch")
        return value

    def public_event(self, ref_id: str, sequence: int, step: int) -> PublicEvent:
        row = self.fragment(ref_id)
        # error_type is used only to distinguish failure from a data result;
        # its internal injected-fault name and all other metadata are discarded.
        return PublicEvent.create(self.catalog[ref_id]["event_id"] or ref_id, sequence, step,
            row["tool_name"], row["tool_arguments"], row["tool_result"],
            source_ref=ref_id, error=row["error_type"] is not None)

    def prefix(self, inventory: dict) -> tuple[PublicTaskView, EvidenceLedger, ObligationLedger, Budget]:
        cp = inventory["checkpoint_id"]
        goal_ref = inventory["public_evidence"][0]["source_ref"]
        goal_value = self.fragment(goal_ref)
        public_goal = goal_value if isinstance(goal_value, str) else goal_value["task_prompt"]
        agent_ref = next(r for r in inventory["snapshot_refs"] if self.catalog[r]["path"].endswith("/agent_state.json"))
        payload = self.fragment(agent_ref)["payload"]
        registry = {t["name"]: {k: t.get(k) for k in ("description", "inputs", "output_type", "output_schema")}
                    for t in payload["tool_registry"]}
        answer_index = next(i for i, t in enumerate(payload["tool_registry"]) if t["name"] == "final_answer")
        view = PublicTaskView.from_public(dict(task_id=inventory["task_id"], **self.metadata[cp],
            public_goal=public_goal, public_tool_contracts=registry,
            answer_contract_ref=agent_ref+f"#/payload/tool_registry/{answer_index}/inputs/answer",
            public_definition_ref=goal_ref))
        ledger = EvidenceLedger(view, checkpoint_id=cp)
        for public in inventory["public_evidence"][1:]:
            ledger.append(self.public_event(public["source_ref"], len(ledger.events)+1, public["step"]))
        obligations = ObligationLedger(view)
        obligations.update(ledger)
        runtime_ref = next(r for r in inventory["snapshot_refs"] if self.catalog[r]["path"].endswith("/runtime_state.json"))
        runtime = self.fragment(runtime_ref)["budget"]
        limits = {"model_requests": self.limits["model_requests"], "joint_tokens": runtime["max_tokens"],
                  "tool_attempts": runtime["max_tool_calls"], "wall_seconds": runtime["max_latency_seconds"],
                  "agent_steps": payload["agent"]["max_steps"]}
        consumed = dict(model_requests=len(inventory["source_provider_refs"]), joint_tokens=runtime["tokens_used"],
                        tool_attempts=runtime["tool_calls_used"], wall_seconds=runtime["latency_seconds_used"],
                        agent_steps=inventory["checkpoint_step"])
        budget = Budget.create(cp+":shared_source_plus_branch", limits, consumed)
        return view, ledger, obligations, budget


def observed_step(event: PublicEvent, ledger: EvidenceLedger) -> PlanStep:
    """Project actual public arguments, not an invented natural-language plan."""
    args = event.arguments
    parent, relation = None, None
    if isinstance(args.get("records"), list):
        parent, relation = ledger.resolve_records(args["records"])
    source = args.get("path", parent.data_owner if parent else "UNKNOWN")
    predicates = ()
    if event.tool in ("filter_data", "filter_records"):
        predicates = (Predicate(str(args.get("column", "UNKNOWN")), str(args.get("operator", "UNKNOWN")), str(args.get("value", "UNKNOWN"))),)
    semantics = ("row_count" if args.get("operation") == "count" else str(args.get("operation", "UNKNOWN")))
    # A typed aggregate is associated with the public quantity it could serve.
    # Scope failures are checked by the validator, not fixed by this adapter.
    obligation_ids = tuple(o.obligation_id for o in ledger.view.obligations
        if o.required_source == (source,) and o.required_semantics == semantics
        and (not o.column or o.column == args.get("value_column")))
    return PlanStep("S"+str(event.sequence), event.tool, source,
        (parent.evidence_id,) if parent else (), predicates, semantics,
        args.get("value_column"), args.get("group_by"), "units" if args.get("value_column") == "units" and semantics == "sum" else None,
        obligation_ids, "UNKNOWN", reason="public_subset_selection_not_recorded" if relation == "PUBLIC_SUBSET_NOT_COMPLETENESS_PROOF" else None,
        input_payload_hash=digest(args["records"]) if "records" in args and relation != "PUBLIC_SUBSET_NOT_COMPLETENESS_PROOF" else None)


def observed_plan(cp: str, view: PublicTaskView, ledger: EvidenceLedger, budget: Budget,
                  steps: tuple[PlanStep, ...], *, plan_id: str, final_json: str | None = None,
                  terminal=False) -> CandidatePlan:
    return CandidatePlan(plan_id, cp, view.view_hash, (), tuple(o.obligation_id for o in view.obligations), steps,
        budget.ledger_id, budget.consumed_json, "{}", "OBSERVED_TERMINAL" if terminal else "OBSERVED_IN_PROGRESS", final_json)


def replay(root: Path) -> tuple[list[dict], list[dict], list[dict], dict]:
    reader = PublicHistoryReader(root)
    prefixes, paths, results = [], [], []
    for inventory in reader.document["checkpoints"]:
        cp = inventory["checkpoint_id"]
        view, prefix, obligation_prefix, budget = reader.prefix(inventory)
        prefix_hash = digest([view.view_hash, prefix.export(), budget.consumed_json])
        prefixes.append(dict(checkpoint_id=cp, task_id=view.task_id, template_id=view.template_id,
            public_view=view.summary(), source_prefix_hash=prefix_hash, evidence=prefix.export(),
            obligations=obligation_prefix.history[-1], budget=dict(ledger_id=budget.ledger_id,
                limits=json.loads(budget.limits_json), consumed=json.loads(budget.consumed_json)),
            immutable_source_only=True))
        for action, timeline in reader.document["event_timelines"][cp].items():
            if not timeline:
                continue
            updater = RollingEvidenceUpdater(prefix)
            ledger, obligation_ledger = updater.evidence, updater.obligations
            steps: tuple[PlanStep, ...] = ()
            checks = []
            path_id = cp+":"+action
            for entry in timeline:
                if entry["kind"] != "tool":
                    continue
                event = reader.public_event(entry["source_ref"], len(ledger.events)+1, entry["step"])
                step = observed_step(event, ledger)
                steps += (step,)
                candidate = observed_plan(cp, view, ledger, budget, steps, plan_id=path_id+":before:"+str(event.sequence))
                before = validate(view, ledger, candidate, budget, at_step=max(ledger.step, event.step))
                evidence = updater.observe(event)
                checks.append(dict(event_id=event.event_id, source_ref=event.source_ref,
                    event_hash=event.source_hash, sequence=event.sequence, step=event.step,
                    before_observation=before.to_dict(), after_evidence_status=evidence.status,
                    after_lock_eligibility=evidence.lock_eligibility, after_ledger_hash=ledger.revision_hash))
            terminal = next((entry for entry in reversed(timeline) if entry["kind"] == "terminal"), None)
            output_json = None
            if terminal:
                output_json = canonical(reader.fragment(terminal["source_ref"]).get("output"))
            candidate = observed_plan(cp, view, ledger, budget, steps, plan_id=path_id,
                final_json=output_json, terminal=terminal is not None)
            final = validate(view, ledger, candidate, budget, at_step=ledger.step)
            paths.append(dict(path_id=path_id, checkpoint_id=cp, action=action,
                candidate_kind="OBSERVED_ACTION_PATH_NOT_A_VERBAL_PLAN", source_prefix_hash=prefix_hash,
                candidate=candidate.summary(), event_checks=checks, output_ref=terminal["source_ref"] if terminal else None,
                budget_scope="Historical replay diagnoses structure only; no new execution or cost charged; Source floor unchanged"))
            results.append(dict(path_id=path_id, checkpoint_id=cp, action=action, source_prefix_hash=prefix_hash,
                result=final.to_dict(), rolling_check_count=len(checks),
                detected_codes=sorted({i["violation_code"] for c in checks for i in c["before_observation"]["issues"]}
                                      | {i.violation_code for i in final.issues}),
                evidence_revision_count=len(ledger.history), final_obligation_snapshot=obligation_ledger.history[-1],
                prediction_frozen_before_labels=True, labels_used_by_algorithm=False))
    return prefixes, paths, results, reader.store.verify_all()
