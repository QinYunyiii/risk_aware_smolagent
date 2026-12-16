"""Frozen construction and adversarial checks. No archived response is a planner input."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_epr.integration.d19_diagnostics import check_sources, seal, validate_plan
from risk_agent_epr.integration.d19_deterministic_answer import assemble
from risk_agent_epr.integration.d19_g1 import compile_plan as constraints
from risk_agent_epr.integration.d19_g2 import compile_plan as public_goal, interpret
from risk_agent_epr.integration.d19_plan_comparison import compare_sealed, graph, normalized
from risk_agent_epr.integration.d19_public_input import WORKER, extract, generate
from risk_agent_epr.live.historical_replay import archive
from risk_agent_epr.models import digest

ROOT = Path(__file__).resolve().parents[1]
SLOTS = sorted(set(range(1, 25)) - {2, 8, 18, 24})


@pytest.fixture(scope="module")
def cases():
    _, manifest, original = archive(ROOT)
    directories = {s["slot"]: ROOT/manifest["private_output"]/"tasks"/s["run_id"]
                   for s in manifest["roster"] if s["slot"] in SLOTS}
    check_sources(directories, original)
    return {k:extract(d) for k, d in directories.items()}


@pytest.mark.parametrize("slot", SLOTS)
@pytest.mark.parametrize("group", ["G1", "G2"])
def test_fixed_public_only(cases, slot, group):
    context, ledger, pair = cases[slot]
    assert set(pair["G1"]) == {"plan_constraints", "available", "tools"}
    assert set(pair["G2"]) == {"goal", "events", "tools"}
    assert pair["G1"]["tools"] == pair["G2"]["tools"]
    assert pair["G2"]["events"][-1]["error"] and len(pair["G2"]["events"]) == len(ledger.events)
    packet = pair[group]
    before = digest(packet)
    a = generate(group, packet, context)
    b = generate(group, packet, context)
    assert a == b and a["input_sha256"] == before == digest(packet)
    if a["status"] == "UNCONSTRUCTIBLE":
        assert "plan" not in a and a["reason"]
    else:
        assert a["plan_hash"] == digest(a["plan"])
        assert a["plan"]["budget_estimate"]["model_requests"] == 0
        assert 0 < len(a["plan"]["steps"]) <= 5


@pytest.mark.parametrize("bad", ["candidate", "answer", "reference_steps", "future", "source_task_id",
                                 "validator", "obligations", "expected", "auth"])
def test_forbid_extra_input(cases, bad):
    pair = cases[1][2]
    for group, planner in (("G1", constraints), ("G2", public_goal)):
        with pytest.raises(ValueError):
            planner({**pair[group], bad:1})
    with pytest.raises(ValueError):
        public_goal({**pair["G2"], "plan_constraints":pair["G1"]["plan_constraints"]})


@pytest.mark.parametrize("term", ["step_count", "first_input", "metrics", "aggregate_input",
                                   "remaining_predicates", "preserved_evidence_ids"])
def test_inconsistent_declaration(cases, term):
    packet = deepcopy(cases[1][2]["G1"])
    packet["plan_constraints"][term] = [] if term != "step_count" else 100
    with pytest.raises(ValueError):
        constraints(packet)


@pytest.mark.parametrize("bad", ["error", "tool", "sequence", "result", "arguments", "future"])
def test_reject_contradictory_read(cases, bad):
    packet = deepcopy(cases[1][2]["G2"])
    packet["events"][0][bad] = "broken"
    with pytest.raises(ValueError):
        public_goal(packet)


@pytest.mark.parametrize("invalid", ["", "private answer", "In ../a.csv keep region north.", "From data/a.csv"])
def test_unsupported_text(invalid):
    with pytest.raises(ValueError):
        interpret(invalid)


@pytest.mark.parametrize("expr", ["open('/etc/hosts')", "__import__('socket')", "__import__('sqlite3')"])
def test_no_io(expr):
    child = subprocess.run([sys.executable, "-ISB", "-c", WORKER], capture_output=True, env={},
                           input=json.dumps(dict(module=expr, input={})).encode(), timeout=10)
    assert child.returncode and b"planner I/O forbidden" in child.stderr


def test_plan_validation_and_negative(cases):
    context, ledger, pair = cases[1]
    generated = generate("G1", pair["G1"], context)
    plan, verdict = validate_plan(ROOT, context, ledger, generated["plan"])
    assert verdict.decision == "ACCEPT" and len(plan.steps) == 4
    forged = deepcopy(generated["plan"])
    forged["steps"][-1]["depends_on"] = ["S3"]
    with pytest.raises(ValueError):
        validate_plan(ROOT, context, ledger, forged)
    with pytest.raises(ValueError):
        graph(forged)


def test_comparison_identity(cases):
    context, _, pair = cases[1]
    a = generate("G1", pair["G1"], context)["plan"]
    b = deepcopy(a)
    b["plan_id"] = "different"
    b["budget_estimate"]["wall_seconds"] += 1
    assert a != b and normalized(a) == normalized(b)
    b["steps"][-1]["metric_semantics"] = "mean"
    assert normalized(a) != normalized(b) and graph(a) != graph(b)


def test_answers():
    assert assemble("mean value", [("mean", {})]) == {}
    assert assemble("totals and counts", [("row_count", {"a":2}), ("sum", {"a":3})]) == {
        "totals":{"a":3}, "counts":{"a":2}}
    for terms in ([], [("sum", {})], [("mean", []), ("mean", {})], [("sum", {}), ("sum", {})]):
        with pytest.raises(ValueError):
            assemble("totals and counts", terms)


@pytest.mark.parametrize("change", ["plans", "results", "membership"])
def test_barrier(tmp_path, change):
    keys = ["01_G1", "01_G2"]
    plans = seal(tmp_path/"plans.json", {key:{} for key in keys})
    results = {}
    for key in keys:
        (tmp_path/key).mkdir()
        results[key] = seal(tmp_path/key/"result.json", {})
    if change == "plans":
        plans = "0"*64
    if change == "results":
        results[keys[-1]] = "0"*64
    if change == "membership":
        results.pop(keys[0])
    seal(tmp_path/"execution_seal.json", dict(plans_sha256=plans, results=results))
    with pytest.raises(LiveAdmissionDenied):
        compare_sealed(tmp_path, {1:tmp_path/"unavailable"})
