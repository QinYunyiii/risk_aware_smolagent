"""Private fixture programs; evaluator answers never enter runner planning code."""
from pathlib import Path
import copy
import json

from risk_agent.benchmark.intervention_expansion_generator import render_cases
from risk_agent.intervention.offline_checkpoint_fixture import capture_offline_fixture
from risk_agent.intervention.offline_provider import OfflineScriptedModel, tool_message
from risk_agent.intervention.model_backed_runner import ModelBackedInterventionRunner
from risk_agent.intervention.model_backed_schema import Action, OfflineExecutionConfig

ROOT = Path(__file__).resolve().parents[1]
CASES = render_cases(ROOT)


def select(kind="logic_two_conversion_reconcile", fault=None):
    return copy.deepcopy(next(c for c in CASES if c.kind == kind and (
        fault is None or c.fault_case["fault_type"] == fault)))


def source(tmp_path, case=None, **kwargs):
    case = case or select()
    step = case.task.reference_steps[0]
    cp = capture_offline_fixture(directory=tmp_path/"source", task=case.task,
        client=OfflineScriptedModel([tool_message(step.tool, dict(step.arguments), "source-call-1")]),
        fault_case=case.fault_case, **kwargs)
    return cp, case


def finish(case, answer=None, call_id="final-new"):
    # Explicit simulated Provider answer; not a production policy or a model input.
    return tool_message("final_answer", {"answer": copy.deepcopy(case.task.expected["result"])
                        if answer is None else answer}, call_id)


def branch(tmp_path, checkpoint, action, script):
    runner = ModelBackedInterventionRunner(root=ROOT, output_directory=tmp_path/"runner")
    client = OfflineScriptedModel(script)
    result = runner.run_checkpoint(checkpoint, action, client, OfflineExecutionConfig())
    return result, client


def doc(result, name):
    return json.loads((Path(result["directory"])/name).read_text())
