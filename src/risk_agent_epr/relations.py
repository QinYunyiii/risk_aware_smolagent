"""Public final-output relations using only this branch's observations so far.

No reference answers or historical labels; these checks do not replace a Verifier.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
import re

from .ledger import EvidenceLedger, aggregate, equal, filter_rows
from .models import Issue, Predicate
from .public import PublicTaskView


def final_relation(view: PublicTaskView, ledger: EvidenceLedger, output) -> tuple[Issue, ...]:
    def issue(code: str, explanation: str, uncertainty=None, ids=()) -> Issue:
        return Issue(code, explanation, affected_evidence_ids=tuple(ids),
                     affected_obligation_ids=tuple(o.obligation_id for o in view.obligations),
                     source_refs=(view.public_definition_ref,), uncertainty=uncertainty)
    if view.goal_kind == "UNKNOWN":
        return (issue("UNKNOWN_PUBLIC_GOAL", "No supported public relation", "UNKNOWN"),)
    if not isinstance(output, dict):
        return (issue("FINAL_OBJECT_REQUIRED", "The public contract requires a JSON mapping"),)
    current = [e for e in ledger.current.values() if e.status not in ("ERROR_ONLY", "INVALIDATED", "CONFLICTED", "UNKNOWN")]
    if view.goal_kind in ("REFERENCE_IDENTITY", "MANIFEST_REPORT"):
        reads = {e.data_owner: e for e in current if e.metric_semantics == "file_text"}
        issues = []
        for key, path in output.items():
            if not isinstance(path, str) or path not in reads:
                issues.append(issue("UNKNOWN_UNREAD_OUTPUT_FILE", "Output refers to a file not observed in this branch", "UNKNOWN"))
                continue
            evidence = reads[path]
            fields = dict(line.split("=", 1) for line in evidence.payload.splitlines() if "=" in line)
            if view.goal_kind == "REFERENCE_IDENTITY":
                expected_ticket = view.parameters["ticket"].casefold()
                ok = (isinstance(key, str) and key == key.lower() and key.casefold().startswith(expected_ticket)
                      and fields.get("ticket", "").casefold() == key.casefold()
                      and fields.get("confirmed", "").casefold() == "yes")
                if not ok:
                    issues.append(issue("FILE_IDENTITY_CONFLICT", "Selected entry contradicts the publicly read ticket/confirmation", ids=(evidence.evidence_id,)))
            else:
                # Index parsing is deliberately conservative: require a visible
                # record/path association, never infer it from the final output.
                index = reads.get("docs/index.txt")
                if not index:
                    issues.append(issue("UNKNOWN_MISSING_INDEX", "No public index observation", "UNKNOWN"))
                elif not (fields.get("record") == key and fields.get("status") == "approved"
                          and str(key) in index.payload and path in index.payload):
                    issues.append(issue("FILE_IDENTITY_CONFLICT", "Report header/status or index association does not support selection", ids=(evidence.evidence_id,)))
        # Entrywise consistency cannot prove that every reference was discovered.
        if not issues:
            issues.append(issue("UNKNOWN_FILE_ENUMERATION_COMPLETENESS", "Selected entries are locally consistent; exhaustive discovery is not proved", "UNKNOWN"))
        return tuple(issues)
    data = {}
    for owner in {s for o in view.obligations for s in o.required_source}:
        if not any(e.data_owner == owner for e in current):
            return (issue("REQUIRED_SOURCE_UNOBSERVED", "A required source has never been observed in this branch; another source's coincident numbers are not provenance"),)
        rows = [e for e in current if e.data_owner == owner and e.metric_semantics == "records"]
        if not rows:
            return (issue("UNKNOWN_MISSING_PUBLIC_ROWS", "Full public rows needed for this final relation are unavailable", "UNKNOWN"),)
        data[owner] = rows[-1].payload
    try:
        a = data.get("data/a.csv", data.get(view.parameters.get("source")))
        b = data.get("data/b.csv")
        if view.goal_kind in ("DUAL_PREDICATE_MEAN", "FILTERED_TOTAL_COUNT"):
            params = view.parameters
            rows = filter_rows(a, (Predicate("region", "eq", params["region"]), Predicate("value", "gte", params["threshold"])))
            target = aggregate(rows, "value", "region", "mean") if view.goal_kind == "DUAL_PREDICATE_MEAN" else {
                "totals": aggregate(rows, "value", "region", "sum"), "counts": aggregate(rows, "value", "region", "row_count")}
        elif view.goal_kind == "MEAN_WITH_COUNT_GATE":
            means, counts = aggregate(a, "value", "group", "mean"), aggregate(b, "value", "group", "row_count")
            target = {g: mean for g, mean in means.items() if counts.get(g, 0) >= 2}
        elif view.goal_kind == "CROSSFILE_SUM_COUNT":
            sums_a, sums_b = aggregate(a, "units", "group", "sum"), aggregate(b, "units", "group", "sum")
            counts_a, counts_b = aggregate(a, "units", "group", "row_count"), aggregate(b, "units", "group", "row_count")
            target = {g: {"units": total, "a_count": counts_a[g], "b_count": counts_b[g]}
                      for g, total in sums_a.items() if g in sums_b and equal(total, sums_b[g]) and counts_a[g] != counts_b[g]}
        elif view.goal_kind == "CROSSLEDGER_BALANCE":
            sums_a, sums_b = aggregate(a, "value", "group", "sum"), aggregate(b, "value", "group", "sum")
            target = {g: value-sums_b.get(g, 0) for g, value in sums_a.items()}
        elif view.goal_kind == "COUNT_MEAN_JOIN":
            counts, means = aggregate(a, "value", "group", "row_count"), aggregate(b, "value", "group", "mean")
            target = {g: {"count_a": count, "mean_b": means[g]} for g, count in counts.items() if g in means}
        else:
            return (issue("UNKNOWN_PUBLIC_GOAL", "Public relation unsupported", "UNKNOWN"),)
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return (issue("UNKNOWN_RELATION_INPUT_TYPE", "Public rows do not support this relation", "UNKNOWN"),)
    if not equal(output, target):
        return (issue("PUBLIC_OUTPUT_RELATION_CONFLICT", "Final output contradicts this branch's observed public rows and constraints"),)
    return ()
