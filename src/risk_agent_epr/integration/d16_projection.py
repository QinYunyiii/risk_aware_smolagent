"""Reversible encoding of the public ledger for D16, without evaluator or model access."""
from __future__ import annotations

import ast
import json
import re

from risk_agent_epr.ledger import filter_rows
from risk_agent_epr.models import Predicate, canonical, digest
from .context import expand_projection

VERSION = "d16-records-v1"


def _same(a, b) -> bool:
    return canonical(a) == canonical(b)


def _error_reference(text: str, operations: list[dict]) -> dict | str:
    """Only replace an exact echo of one observed call. Preserve every other diagnostic."""
    match = re.fullmatch(r"Error executing tool '([^']+)' with arguments (.+?): (VisibleToolError: .+)",
                         text, re.DOTALL)
    if not match or len(match[2]) > 131072:
        return text
    try:
        arguments = ast.literal_eval(match[2])
        ids = [op["call_id"] for op in operations if op["error"] and op["tool"] == match[1]
               and _same(op["arguments"], arguments)]
    except (SyntaxError, ValueError, TypeError, RecursionError):
        return text
    if len(ids) != 1:
        return text
    return dict(failed_call=ids[0], tool=match[1], error=match[3])


def _recommend(expanded: dict) -> list[str]:
    """Suggest only an unambiguous complete prefix. Never invent an input or rewrite a plan."""
    obligations = expanded["obligations"]
    goals = [o for o in obligations if o["required_semantics"] in ("sum", "mean", "row_count")]
    if not goals or any(o["required_source"] != goals[0]["required_source"] for o in obligations):
        return []
    paths, scope = goals[0]["required_source"], goals[0]["required_scope"]
    if len(paths) != 1 or any(o["required_scope"] != scope for o in goals):
        return []
    operations = expanded["operations"]
    current = [e for e in expanded["evidence"]["current"] if e["data_owner"] == paths[0]]
    if any(e["status"] in ("INVALIDATED", "CONFLICTED") or e["invalidation_ref"] for e in current):
        return []
    usable = {}
    for e in sorted(current, key=lambda item: item["event_sequence"]):
        seq = e["event_sequence"]
        if type(seq) is not int or not 1 <= seq <= len(operations):
            return []
        op = operations[seq-1]
        args, rows = op["arguments"], e["payload"]
        if (op["error"] or not isinstance(rows, list) or not _same(op["result"], rows)
                or op["sequence"] != seq or op["file_version"] not in (None, e["file_version"])):
            continue
        parents = e["transformation_lineage"]
        if (op["tool"] == "read_csv" and args.get("path") == paths[0] and not parents
                and e["status"] == "TOOL_REPORTED" and e["metric_semantics"] == "records"
                and e["selection_completeness"] == "REPORTED_FULL_SOURCE" and not e["source_scope"]):
            usable[e["evidence_id"]] = e
        elif (op["tool"] == "filter_records" and len(parents) == 1 and parents[0] in usable
              and e["metric_semantics"] == "filtered_records" and e["status"] == "PUBLIC_RELATION_CHECKED"
              and e["selection_completeness"] == "PUBLIC_TRANSFORM_COMPLETE"):
            parent = usable[parents[0]]
            predicate = {k: args.get(k) for k in ("column", "operator", "value")}
            chain = [*parent["source_scope"], predicate]
            if (parent["file_version"] != e["file_version"] or parent["event_sequence"] >= seq
                    or not _same(args.get("records"), parent["payload"])
                    or not _same(chain, e["source_scope"]) or not _same(chain, scope[:len(chain)])):
                continue
            try:
                expected = filter_rows(parent["payload"], (Predicate(**predicate),))
            except (TypeError, KeyError, ValueError, ArithmeticError):
                continue
            if _same(expected, rows):
                usable[e["evidence_id"]] = e
    if not usable:
        return []
    # A matching path alone is insufficient when there are competing source versions.
    roots = {(e["file_version"], e["payload_sha256"]) for e in usable.values() if not e["source_scope"]}
    if len(roots) != 1:
        return []
    tail = max(usable.values(), key=lambda e: (len(e["source_scope"]), e["event_sequence"]))
    chain = [tail["evidence_id"]]
    while usable[chain[-1]]["transformation_lineage"]:
        chain.append(usable[chain[-1]]["transformation_lineage"][0])
    return chain[::-1]


def encode(projection: dict, *, final: bool = False) -> tuple[dict, dict]:
    """Keep rows and semantics on the wire. Store redundant audit metadata locally."""
    expanded = expand_projection(projection)
    frame = json.loads(canonical(projection))
    frame["version"] = VERSION
    frame["reusable_prefix"] = _recommend(expanded)
    index = dict(original_hash=digest(projection), operations=[], evidence=[], obligations=[], errors={},
                 source_prefix_hash=frame.pop("source_prefix_hash"))
    if final:
        # Planning reservations are historical and would misstate the current budget.
        # The execution ledger and the original task still determine the answer.
        index["planning_budget"] = frame.pop("budget")
        index["view"] = frame.pop("public_view")
        index["revision_hash"] = frame["evidence"].pop("revision_hash")
    for obligation in frame["obligations"]:
        # Stable constraint IDs remain visible. Shared qualification is sent once.
        meta = {k: obligation.pop(k) for k in list(obligation)
                if k == "public_constraint_ref"}
        if "status_scope" in obligation and frame.setdefault("status_scope", obligation["status_scope"]) == obligation["status_scope"]:
            meta["status_scope"] = obligation.pop("status_scope")
        index["obligations"].append(meta)
    rows, lookup = [], {}

    def ids(records: list) -> list[int]:
        references = []
        for row in records:
            key = canonical(row)
            if key not in lookup:
                lookup[key] = len(rows)
                rows.append(row)
            references.append(lookup[key])
        return references

    for op in frame["operations"]:
        index["operations"].append({k: op.pop(k) for k in
                                    ("source_hash", "result_hash", "records_hash", "source_ref") if k in op})
        if isinstance(op.get("result"), list):
            op["result_rows"] = ids(op.pop("result"))
        if isinstance(op["arguments"].get("records"), list):
            op["input_rows"] = ids(op["arguments"].pop("records"))
    if rows and all(isinstance(r, dict) and r.keys() == rows[0].keys() for r in rows):
        frame["row_columns"] = sorted(rows[0])
        rows = [[r[k] for k in frame["row_columns"]] for r in rows]
    frame["rows"] = rows
    for e in frame["evidence"]["current"]:
        index["evidence"].append({k: e.pop(k) for k in list(e) if e[k] is None or k in
                                  ("source_hash", "operation_fingerprint", "payload_sha256", "source_event_ref")})
    for i, text in enumerate(frame["visible_errors"]):
        ref = _error_reference(text, expanded["operations"])
        if isinstance(ref, dict):
            index["errors"][str(i)] = text
            frame["visible_errors"][i] = ref
    # Opaque provider IDs often recur in arguments, payloads and error attribution.
    index["call_ids"] = [op["call_id"] for op in frame["operations"]]
    _rename_calls(frame, {key: f"C{i}" for i, key in enumerate(index["call_ids"], 1)})
    index["wire_hash"] = digest(frame)
    if not _same(decode(frame, index), projection):
        raise ValueError("d16_projection_roundtrip")
    return frame, index


def _rename_calls(frame: dict, table: dict) -> None:
    # Only protocol slots are references. Never rewrite a user value or a record key.
    for op in frame["operations"]:
        for k in ("call_id", "records_ref", "result_ref"):
            if k in op:
                op[k] = table[op[k]]
    for error in frame["visible_errors"]:
        if isinstance(error, dict):
            error["failed_call"] = table[error["failed_call"]]
    frame["evidence_payload_refs"] = {k: table[v] for k, v in frame["evidence_payload_refs"].items()}


def decode(frame: dict, index: dict) -> dict:
    """Recover the exact v3 projection, including the original spelling of error arguments."""
    if frame["version"] != VERSION or digest(frame) != index["wire_hash"]:
        raise ValueError("d16_projection_binding")
    result = json.loads(canonical(frame))
    result["version"] = "epr-planning-v3"
    _rename_calls(result, {f"C{i}": key for i, key in enumerate(index["call_ids"], 1)})
    rows = result.pop("rows")
    if "row_columns" in result:
        columns = result.pop("row_columns")
        rows = [dict(zip(columns, row, strict=True)) for row in rows]
    result["source_prefix_hash"] = index["source_prefix_hash"]
    if "planning_budget" in index:
        result["budget"] = index["planning_budget"]
        result["public_view"] = index["view"]
        result["evidence"]["revision_hash"] = index["revision_hash"]
    result.pop("status_scope", None)
    for obligation, meta in zip(result["obligations"], index["obligations"], strict=True):
        obligation.update(meta)

    def records(refs: list) -> list:
        if any(type(i) is not int or not 0 <= i < len(rows) for i in refs):
            raise ValueError("d16_row_reference")
        return [json.loads(canonical(rows[i])) for i in refs]

    for op, meta in zip(result["operations"], index["operations"], strict=True):
        op.update(meta)
        if "result_rows" in op:
            op["result"] = records(op.pop("result_rows"))
        if "input_rows" in op:
            op["arguments"]["records"] = records(op.pop("input_rows"))
    for e, meta in zip(result["evidence"]["current"], index["evidence"], strict=True):
        e.update(meta)
    for i, text in index["errors"].items():
        result["visible_errors"][int(i)] = text
    if result.pop("reusable_prefix") != _recommend(expand_projection(result)):
        raise ValueError("d16_prefix_binding")
    if digest(result) != index["original_hash"]:
        raise ValueError("d16_projection_hash")
    return result
