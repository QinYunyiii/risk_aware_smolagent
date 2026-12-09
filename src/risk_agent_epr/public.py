"""Only public definitions enter the algorithm. Unsupported text stays UNKNOWN.

The restricted parsers below recognize explicit published goal forms, not template
IDs, final values or evaluator references. They do not generate execution plans.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import re
from typing import Any

from .models import Obligation, Predicate, canonical, digest

FORBIDDEN = {"expected", "expected.result", "reference_steps", "fault", "fault_type",
             "hidden_fault", "verifier", "verifier_result", "y", "final_result", "future_tools",
             "future_observation", "other_branch", "outcome"}
PUBLIC_FIELDS = {"task_id", "template_id", "domain", "public_goal", "public_tool_contracts",
                 "answer_contract_ref", "public_definition_ref"}
TOOLS = {
    "data_analysis": ("read_csv", "filter_data", "filter_records", "aggregate_data", "aggregate_records", "final_answer"),
    "file_retrieval": ("list_files", "search_paths", "search_files", "read_file", "final_answer"),
    "calculation_logic": ("calculator", "unit_converter", "validate_result", "final_answer"),
    "api_workflow": ("query_inventory", "get_order", "update_order", "final_answer"),
}


def reject_private(value: Any) -> None:
    if isinstance(value, dict):
        if FORBIDDEN.intersection(value):
            raise ValueError("Private/evaluation field at public boundary")
        for child in value.values():
            reject_private(child)
    elif isinstance(value, list):
        for child in value:
            reject_private(child)


@dataclass(frozen=True)
class PublicTaskView:
    task_id: str
    template_id: str
    domain: str
    public_goal: str
    public_tool_contracts_json: str
    answer_contract_ref: str
    public_definition_ref: str
    goal_kind: str
    obligations: tuple[Obligation, ...]
    extraction_status: str
    extraction_note: str
    parameters_json: str = "{}"

    @classmethod
    def from_public(cls, fields: dict) -> PublicTaskView:
        if FORBIDDEN.intersection(fields):
            raise ValueError("Private/evaluation field at public boundary")
        if set(fields) != PUBLIC_FIELDS or not all(isinstance(fields[k], str) for k in PUBLIC_FIELDS-{"public_tool_contracts"}):
            raise ValueError("Use the explicit PublicTaskView allowlist, not a raw TaskSpec")
        contracts = fields["public_tool_contracts"]
        if not isinstance(contracts, dict) or any(k not in TOOLS.get(fields["domain"], ()) for k in contracts):
            raise ValueError("Tool contract does not belong to the public domain")
        if any(not isinstance(c, dict) or set(c)-{"description", "inputs", "output_type", "output_schema"} for c in contracts.values()):
            raise ValueError("Tool contracts accept only public schema/description fields")
        kind, obligations, parameters = extract(fields["public_goal"], fields["public_definition_ref"])
        return cls(**{k: v for k, v in fields.items() if k != "public_tool_contracts"},
                   public_tool_contracts_json=canonical(contracts), goal_kind=kind,
                   obligations=obligations, parameters_json=canonical(parameters),
                   extraction_status="SUPPORTED_PUBLIC_FORM" if kind != "UNKNOWN" else "UNKNOWN",
                   extraction_note="Exact public goal form; no claims outside this form" if kind != "UNKNOWN"
                   else "Public constraint decomposition unsupported; no inferred completion")

    @property
    def view_hash(self) -> str:
        return digest(asdict(self))

    @property
    def allowed_operations(self) -> tuple[str, ...]:
        return tuple(json.loads(self.public_tool_contracts_json))

    @property
    def parameters(self) -> dict:
        return json.loads(self.parameters_json)

    def summary(self) -> dict:
        return dict(task_id=self.task_id, template_id=self.template_id, domain=self.domain,
                    view_hash=self.view_hash, goal_kind=self.goal_kind,
                    extraction_status=self.extraction_status, public_definition_ref=self.public_definition_ref,
                    answer_contract_ref=self.answer_contract_ref, obligations=[asdict(o) for o in self.obligations],
                    unknown_fields=["file_freshness", "unobserved_data_truth"],
                    source_scope_definitions=sorted({s for o in self.obligations for s in o.required_source}),
                    allowed_operations=self.allowed_operations)


def extract(goal: str, ref: str) -> tuple[str, tuple[Obligation, ...], dict]:
    suffix = " Return only the requested native JSON result; preserve strings and booleans."
    text = goal.removesuffix(suffix)
    specs: list[dict] = []
    kind, parameters = "UNKNOWN", {}
    def add(name, sources=(), scope=(), semantics="UNKNOWN", column=None, group=None, dependencies=(), criteria="SYMBOLIC_OPERATION", unit=None):
        specs.append(dict(predicate=name, required_source=tuple(sources), required_scope=tuple(scope),
                          required_semantics=semantics, column=column, group_by=group,
                          dependencies=tuple(dependencies), completion_criteria=criteria, unit=unit))
    match = re.fullmatch(r"From (\S+) select region (\w+) and value >= ([0-9.]+), then return a JSON mapping of region to mean value\. Either path-based or records-based filtering may be used\.", text)
    total = re.fullmatch(r"In (\S+) keep region (\w+) AND value >= ([0-9.]+)\. Return JSON with totals and counts, each indexed by region\. Both predicates are required\.", text)
    if match or total:
        source, region, threshold = (match or total).groups()
        a, b = Predicate("region", "eq", region), Predicate("value", "gte", threshold)
        add("region predicate", (source,), (a,), "filtered_records")
        add("both predicates", (source,), (a, b), "filtered_records")
        add("requested aggregate", (source,), (a, b), "mean" if match else "sum", "value", "region", ("O001", "O002"))
        if total:
            add("filtered row count", (source,), (a, b), "row_count", group="region", dependencies=("O002",))
        kind = "DUAL_PREDICATE_MEAN" if match else "FILTERED_TOTAL_COUNT"
        parameters = dict(source=source, region=region, threshold=threshold)
    elif text == "Using data/a.csv and data/b.csv, return a JSON object of a's mean value by group, keeping only groups with at least two rows in b.":
        add("mean value from A", ("data/a.csv",), semantics="mean", column="value", group="group")
        add("row count from B", ("data/b.csv",), semantics="row_count", group="group")
        add("B row count at least two gates A means", ("data/a.csv", "data/b.csv"), (Predicate("B.row_count", "gte", "2"),), semantics="count_gate", dependencies=("O001", "O002"), criteria="FINAL_PUBLIC_RELATION")
        kind = "MEAN_WITH_COUNT_GATE"
    elif text == "Compare data/a.csv and data/b.csv. Return a JSON object only for groups with equal total units but different row counts. Each entry must contain units, a_count and b_count.":
        for source in ("data/a.csv", "data/b.csv"):
            add("total units", (source,), semantics="sum", column="units", group="group", unit="units")
            add("row count", (source,), semantics="row_count", group="group")
        add("equal units and different counts", ("data/a.csv", "data/b.csv"),
            (Predicate("A.units_sum", "eq", "B.units_sum"), Predicate("A.row_count", "ne", "B.row_count")),
            semantics="reconciliation", dependencies=("O001", "O002", "O003", "O004"), criteria="FINAL_PUBLIC_RELATION")
        kind = "CROSSFILE_SUM_COUNT"
    elif (m := re.fullmatch(r"Locate (\S+) references in docs case-insensitively\. Verify each referenced file has the same ticket \(case-insensitive\) and confirmed=yes\. Return a JSON ticket-to-path map with lowercase ticket keys\.", text)):
        add("discover references then verify each ticket and confirmation", ("docs",), semantics="file_identity", criteria="FINAL_PUBLIC_RELATION")
        kind, parameters = "REFERENCE_IDENTITY", dict(ticket=m[1])
    elif text == "Read docs/index.txt and its referenced reports. Return a JSON mapping from record to report path only where the report header matches the index record AND status is approved.":
        add("index/report identity and approved status", ("docs/index.txt",), semantics="file_identity", criteria="FINAL_PUBLIC_RELATION")
        kind = "MANIFEST_REPORT"
    elif text == "Read data/a.csv and data/b.csv. Return a group-indexed JSON object of a's value total minus b's value total for each group. Reconcile both ledgers.":
        for source in ("data/a.csv", "data/b.csv"):
            add("value total", (source,), semantics="sum", column="value", group="group")
        add("A minus B by group", ("data/a.csv", "data/b.csv"), semantics="difference", dependencies=("O001", "O002"), criteria="FINAL_PUBLIC_RELATION")
        kind = "CROSSLEDGER_BALANCE"
    elif text == "Read data/a.csv and data/b.csv. Return a group-indexed JSON object combining count_a (row count in a) and mean_b (mean value in b); join by group.":
        add("count A", ("data/a.csv",), semantics="row_count", group="group")
        add("mean B", ("data/b.csv",), semantics="mean", column="value", group="group")
        add("join count A and mean B", ("data/a.csv", "data/b.csv"), semantics="join", dependencies=("O001", "O002"), criteria="FINAL_PUBLIC_RELATION")
        kind = "COUNT_MEAN_JOIN"
    else:
        add("UNKNOWN_PUBLIC_CONSTRAINT_DECOMPOSITION", semantics="UNKNOWN", criteria="UNKNOWN")
    obligations = tuple(Obligation(f"O{i:03d}", f"{ref}#constraint/{i}", **s) for i, s in enumerate(specs, 1))
    return kind, obligations, parameters
