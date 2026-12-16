"""One-way public input boundary for the two isolated zero-model planners."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from risk_agent_epr.live.contracts import require, sha
from risk_agent_epr.models import canonical, digest
from .d16_replay import reconstruct
from .d18_planner import prepare_context


def extract(directory: Path):
    epr = directory / "collection/EPR"
    with (epr/"epr_audit.jsonl").open() as stream:
        row = json.loads(next(stream))
    require(row["kind"] == "context" and digest(row["value"]) == row["value_hash"], "d19_public_context")
    context, ledger = reconstruct(directory, row["value"])
    # Decode just the first request object. Never deserialize the second request.
    with (epr/"model_requests.json").open() as stream:
        head = ""
        while line := stream.readline():
            head += line
            try:
                first, _ = json.JSONDecoder().raw_decode(head.lstrip()[1:].lstrip())
                break
            except json.JSONDecodeError:
                continue
        else:
            raise ValueError("missing first request")
    message = first["messages"][1]["content"][0]["text"]
    require(message == "PUBLIC EPR CONTEXT\n" + prepare_context(context).planning_json, "d19_wire_context")
    rules = json.loads(message.split("\n", 1)[1])["plan_constraints"]
    tools = json.loads(context.view.public_tool_contracts_json)
    events = [dict(sequence=e.sequence, tool=e.tool, arguments=e.arguments, result=e.result,
                   file_version=e.file_version, error=e.error, evidence_id=f"E{e.sequence:04d}")
              for e in ledger.events]
    require(events[-1]["error"] and all(e.step <= ledger.step for e in ledger.events), "d19_cutoff")
    inputs = dict(G1=dict(plan_constraints=rules, tools=tools,
                          available=[e["evidence_id"] for e in events if not e["error"]]),
                  G2=dict(goal=context.view.public_goal, events=events, tools=tools))
    return context, ledger, inputs


# A fresh stdlib interpreter loads just one reviewed planner. Its only input is stdin.
WORKER = """
import sys, json, decimal, re, __future__
def guard(event, args):
    if event in ('open', 'os.system', 'subprocess.Popen', 'sqlite3.connect') or event.startswith('socket.'):
        raise PermissionError('planner I/O forbidden')
payload = json.load(sys.stdin)
source, packet = payload['module'], payload['input']
del payload
sys.addaudithook(guard)
ns = {}
exec(compile(source, '<frozen planner>', 'exec'), ns)
try:
    output = dict(status='GENERATED', plan=ns['compile_plan'](packet))
except (ValueError, TypeError, KeyError, ArithmeticError) as err:
    output = dict(status='UNCONSTRUCTIBLE', reason=str(err))
print(json.dumps(output, allow_nan=False))
"""


def generate(group: str, packet: dict, context) -> dict:
    require(group in ("G1", "G2"), "d19_diagnostic_arm")
    module = Path(__file__).with_name("d19_" + group.lower() + ".py")
    raw = subprocess.check_output([sys.executable, "-ISB", "-c", WORKER],
                                  input=canonical(dict(module=module.read_text(), input=packet)).encode(),
                                  env={}, timeout=15)
    row = json.loads(raw)
    row.update(planner=group, module_sha256=sha(module), input_sha256=digest(packet))
    if row["status"] == "GENERATED":
        plan = row["plan"]
        budget = context.body["budget"]
        n = len(plan["steps"])
        plan.update(plan_id=group+"_"+digest(packet)[:16], checkpoint_id=context.body["evidence"]["checkpoint_id"],
                    public_view_hash=context.view.view_hash, budget_ledger_id=budget["ledger_id"],
                    consumed_budget=budget["consumed"], budget_estimate=dict(tool_attempts=n, agent_steps=n,
                        joint_tokens=0, model_requests=0, wall_seconds=n))
        row["plan_hash"] = digest(plan)
    return row
