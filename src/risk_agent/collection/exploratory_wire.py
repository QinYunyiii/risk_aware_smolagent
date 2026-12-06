"""Instance-scoped SDK compatibility for FinalAnswerTool's native JSON `any`.

No answer conversion, global monkey patch, prompt change or Verifier change.
Only the SDK's lossy any->string translation is corrected for final_answer.
"""
from __future__ import annotations

from copy import deepcopy
import inspect
import types
from typing import Any

from smolagents.models import get_tool_json_schema
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied

PROFILE = 'final-answer-native-json-v1'


def wire_tools(tools: list[Any]) -> list[dict]:
    result = []
    for tool in tools:
        schema = deepcopy(get_tool_json_schema(tool))
        if tool.name == 'final_answer':
            if (set(tool.inputs) != {'answer'} or tool.inputs['answer'].get('type') != 'any'
                    or schema['function']['parameters']['properties']['answer'].get('type') != 'string'):
                raise LiveAdmissionDenied('unrecognized_final_answer_sdk_contract')
            # An unconstrained JSON Schema value expresses native `any`, including
            # objects. Tool executor and original typed Verifier still judge it.
            del schema['function']['parameters']['properties']['answer']['type']
        result.append(schema)
    return result


def install_json_answer_schema(model: Any) -> Any:
    if hasattr(model, '_exploratory_wire_method'):
        raise LiveAdmissionDenied('wire_profile_already_installed')
    original = model._prepare_completion_kwargs
    signature = inspect.signature(original)

    def prepare(this, *args, **kwargs):
        arguments = signature.bind(*args, **kwargs).arguments
        tools = arguments.get('tools_to_call_from')
        body = original(*args, **kwargs)
        if tools:
            expected = [get_tool_json_schema(t) for t in tools]
            if body.get('tools') != expected:
                raise LiveAdmissionDenied('unexpected_sdk_schema_override')
            body['tools'] = wire_tools(tools)
        return body

    method = types.MethodType(prepare, model)
    model._prepare_completion_kwargs = method
    model._exploratory_wire_method = method
    return model


def assert_wire_profile(model: Any) -> None:
    if (not hasattr(model, '_exploratory_wire_method')
            or model._prepare_completion_kwargs is not model._exploratory_wire_method):
        raise LiveAdmissionDenied('exploratory_wire_profile_changed')
