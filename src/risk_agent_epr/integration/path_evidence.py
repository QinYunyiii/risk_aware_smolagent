"""Versioned local proof for a real path-based filter, without extra tool calls.

The original event remains TOOL_REPORTED. A separate append-only proof revision
compares its actual result to prior publicly observed full rows of the same source.
It proves a relationship between observations, never freshness or hidden truth.
"""
from dataclasses import replace
from risk_agent_epr.ledger import EvidenceLedger, equal, filter_rows
from risk_agent_epr.models import Predicate, digest


class PathEvidenceLedger(EvidenceLedger):
    @classmethod
    def from_prefix(cls, prefix):
        ledger = cls(prefix.view, checkpoint_id=prefix.checkpoint_id)
        ledger._events, ledger._revisions = prefix.events, prefix.history
        return ledger

    def clone(self):
        return type(self).from_prefix(self)

    def append(self, event):
        prior = tuple(self.current.values())
        evidence = super().append(event)
        if event.error or event.tool != "filter_data" or evidence.status != "TOOL_REPORTED":
            return evidence
        roots = [e for e in prior if e.data_owner == evidence.data_owner and e.metric_semantics == "records"
                 and e.status == "TOOL_REPORTED" and e.selection_completeness == "REPORTED_FULL_SOURCE"]
        if not roots:
            return evidence
        if len({digest(e.payload) for e in roots}) != 1:
            return evidence
        parent = roots[-1]
        args = event.arguments
        predicate = Predicate(args["column"], args["operator"], args["value"])
        try:
            consistent = equal(filter_rows(parent.payload, (predicate,)), event.result)
        except (TypeError, ValueError, KeyError, ArithmeticError):
            return evidence
        proof = replace(evidence, revision=evidence.revision+1,
            source_event_ref=event.source_ref+":public-filter-relation:"+parent.evidence_id,
            source_hash=digest([event.source_hash, parent.source_hash, "d10c-path-filter-public-relation-v1"]),
            transformation_lineage=(parent.evidence_id,),
            status="PUBLIC_RELATION_CHECKED" if consistent else "CONFLICTED",
            lock_eligibility="VERIFIED_PRESERVE" if consistent else "NOT_LOCKABLE",
            selection_completeness="PUBLIC_TRANSFORM_COMPLETE" if consistent else "UNKNOWN",
            verification_scope="filter_data result vs prior public full rows and predicate; no current-file freshness or truth guarantee",
            invalidation_ref=None if consistent else event.source_ref)
        self._revisions += (proof,)
        return proof
