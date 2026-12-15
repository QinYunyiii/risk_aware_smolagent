"""One recorded candidate request. No repair turn and no tool execution here."""
from __future__ import annotations

from dataclasses import replace
import copy
import hashlib
import json
import time

from smolagents import Tool
from smolagents.models import parse_json_if_needed
from smolagents.models import ChatMessage, MessageRole
from risk_agent.monitoring.provider_response_audit import ProviderResponseAudit
from .recorder import CandidateAuditFailure, CandidateFailure, error_detail
from risk_agent.agent.agent_state_adapter import canonical_hash, serialize_chat_message
from risk_agent.intervention.model_backed_schema import EvidenceWriteFailure
from risk_agent.agent.recording_model import _public_tool_schema
from risk_agent_epr.candidate import parse_candidate
from risk_agent_epr.models import canonical, digest
from .budget import MAX_CONTROLLED_TOOLS

PLAN_PROMPT = """EPR candidate generation v2. Plan from the complete public goal and the observed operations below.
Produce exactly one epr_candidate_plan call containing a native candidate object.
Use only the public ledger, task, observations and schemas below. Do not infer hidden answers.
Operations result_ref and records_ref refer to the result of an earlier call_id.
Evidence payload references reuse values only; retain each evidence status, source and lineage.
Copy checkpoint_id, public_view_hash, budget_ledger_id and consumed_budget exactly from this context.
Address every known hard obligation, including completed obligations that must be preserved or validly recomputed.
Use existing read-only tools only. Every records operation needs exactly one evidence/earlier-step input.
Each filter step applies one public predicate. Never replace a filtered population with the raw population.
Only read_csv, filter_data, filter_records, aggregate_data, aggregate_records, read_file and list_files
have executable bindings in this prototype. Do not emit code, shell, HTTP, abstract derive/select or writes.
Do not generate a final answer in the candidate. A separate original final_answer request follows execution.
Use UNKNOWN for genuinely unknown semantic fields; they are never verified evidence.
budget_estimate covers controlled execution ONLY (no model requests/tokens); planning and final-answer reserves
are independently charged to the same inherited ledger. Include all five budget dimensions.
No second candidate, no correction request and no fallback will be attempted if this candidate is rejected.
"""

FINAL_PROMPT = "EPR controlled execution is complete. Call the ORIGINAL final_answer once with the requested native JSON result. Use only the original goal and observed results; no more business tools or planning."


def candidate_schema(root) -> dict:
    document = json.loads((root/"schemas/p2_d10b_epr_schema_v1.json").read_text())
    schema = document["$defs"]["candidate_input"]
    def expand(value):
        if isinstance(value, dict):
            if "$ref" in value:
                return expand(document["$defs"][value["$ref"].split("/")[-1]])
            return {k: expand(v) for k, v in value.items()}
        if isinstance(value, list):
            return [expand(v) for v in value]
        return value
    # final_output is optional in D10-B, but D10-C requires a separate final call.
    schema = {**schema, "properties": {k: v for k, v in schema["properties"].items() if k != "final_output"}}
    return expand(schema)


class CandidateTool(Tool):
    skip_forward_signature_validation = True
    name = "epr_candidate_plan"
    description = "Submit one structured EPR candidate for validation, without executing any business operation."
    output_type = "object"

    def __init__(self, schema):
        self.inputs = {"candidate": {**schema, "description": "Native candidate object; no JSON-encoded string."}}
        super().__init__()

    def forward(self, **kwargs):
        raise PermissionError("candidate_tool_is_declaration_only")


def decode_tool_envelope(message):
    """The same single outer function-arguments decode used by the native Agent.

    Never decode candidate/answer values nested inside that transport envelope.
    Never infer a tool call from free text.
    """
    for call in message.tool_calls or []:
        call.function.arguments = parse_json_if_needed(call.function.arguments)
    return message


def parse_response(message):
    calls = message.tool_calls or []
    if len(calls) != 1 or calls[0].function.name != CandidateTool.name:
        raise CandidateFailure("INVALID_CANDIDATE_RESPONSE", "one_candidate_call_required")
    args = calls[0].function.arguments
    if isinstance(args, str):
        args = json.loads(args)
    if not isinstance(args, dict) or set(args) != {"candidate"} or not isinstance(args["candidate"], dict):
        raise CandidateFailure("INVALID_CANDIDATE_RESPONSE", "native_candidate_envelope_required")
    if "final_output" in args["candidate"]:
        raise ValueError("candidate_cannot_supply_final_answer")
    return args["candidate"], parse_candidate(args["candidate"])


def planning_messages(context, prompt=PLAN_PROMPT):
    def message(role, text):
        return ChatMessage(role=role, content=[{"type": "text", "text": text}])
    return [message(MessageRole.SYSTEM, prompt),
            message(MessageRole.USER, "PUBLIC EPR CONTEXT\n"+context.planning_json)]


def read_candidate(response, model, recorder, *, check=None):
    summary = ProviderResponseAudit.response_summary(response)
    try:
        if summary["finish_reason"] == "length":
            raise CandidateFailure("TRUNCATED_OUTPUT", "provider_finish_reason_length")
        raw, plan = parse_response(response)
        if check is not None:
            check(raw)
        return raw, plan
    except (ValueError, TypeError) as primary:
        status = getattr(primary, "status", "CANDIDATE_PARSE_FAILURE")
        errors = []
        try:
            model.record_parsing_outcome(response, parsing_status="failed", exception=primary)
        except (EvidenceWriteFailure, Exception) as exc:
            errors.append({"artifact": "parsing_outcome", **error_detail(exc)})
        try:
            recorder.append("candidate_parse_failed", dict(status=status, primary=error_detail(primary),
                response=summary, audit_errors=list(errors)))
        except (EvidenceWriteFailure, Exception) as exc:
            errors.append({"artifact": "candidate_parse_failed", **error_detail(exc)})
        if errors:
            raise CandidateAuditFailure(primary, errors) from primary
        if isinstance(primary, CandidateFailure):
            raise
        raise CandidateFailure(status, str(primary)) from primary


class PlanGenerator:
    prompt = PLAN_PROMPT

    def __init__(self, root):
        self.schema = candidate_schema(root)
        self.tool = None
        self.used = False

    def _bind_identity(self, context):
        """Authoritative context binding, also used by the production wire gate."""
        bound_schema = copy.deepcopy(self.schema)
        fixed = dict(checkpoint_id=context.body["evidence"]["checkpoint_id"],
            public_view_hash=context.view.view_hash, budget_ledger_id=context.body["budget"]["ledger_id"],
            consumed_budget=context.body["budget"]["consumed"])
        for key, value in fixed.items():
            bound_schema["properties"][key] = {**bound_schema["properties"][key], "const": value}
        return bound_schema

    def bound_schema(self, context):
        bound_schema = self._bind_identity(context)
        executable = {"read_csv", "read_file", "list_files", "filter_data", "filter_records", "aggregate_data", "aggregate_records"}
        item = bound_schema["properties"]["steps"]["items"]["properties"]
        bound_schema["properties"]["steps"]["maxItems"] = MAX_CONTROLLED_TOOLS
        item["operation"]["enum"] = sorted(executable.intersection(context.view.allowed_operations))
        item["predicates"]["maxItems"] = 1
        for key in ("model_requests", "joint_tokens"):
            bound_schema["properties"]["budget_estimate"]["properties"][key]["const"] = 0
        return bound_schema

    def check_candidate(self, raw: dict, schema: dict) -> None:
        """Legacy plans use the original parse_candidate and Validator."""

    def planning_tools(self, agent):
        return [*agent.tools.values(), self.tool]

    def generate(self, *, agent, model, baseline, context, budget, recorder):
        if self.used:
            raise PermissionError("second_candidate_request_forbidden")
        self.used = True
        bound_schema = self.bound_schema(context)
        self.tool = CandidateTool(bound_schema)
        frame = budget.frame(final=False, sync=False)
        if frame.remaining["model_requests"] < 1 or frame.remaining["joint_tokens"] < 9216 or frame.remaining["agent_steps"] < 1:
            raise ValueError("planning_reserve_unavailable")
        if context.hashes["source_prefix_hash"] != baseline.next_model_input_hash:
            raise ValueError("original_source_prefix_changed_before_EPR")
        messages = planning_messages(context, self.prompt)
        schemas = self.planning_tools(agent)
        before = budget.spent()
        expected = replace(baseline, messages=[serialize_chat_message(m) for m in messages],
            next_model_input_hash=canonical_hash([serialize_chat_message(m) for m in messages]),
            public_tool_schemas=_public_tool_schema(schemas), step_number=agent.step_number+1,
            remaining_steps=agent.max_steps-agent.step_number, model_calls_used=model.model_calls_used,
            tokens_used=before["joint_tokens"], tool_calls_used=before["tool_attempts"],
            latency_seconds_used=before["wall_seconds"])
        choice = {"type": "function", "function": {"name": CandidateTool.name}}
        binding = dict(instruction_hash=hashlib.sha256(self.prompt.encode()).hexdigest(),
            action_delta_hash=digest(expected.messages), expected_first_model_input_hash=expected.next_model_input_hash)
        recorder.append("candidate_input", binding)
        budget.check_input(messages, schemas, choice, "planning", recorder)
        model.expect(expected)
        response = budget.generate("planning", messages, schemas, choice)
        parse_started = time.perf_counter_ns()
        raw, plan = read_candidate(response, model, recorder,
            check=lambda payload: self.check_candidate(payload, bound_schema))
        model.record_parsing_outcome(response, parsing_status="success", reason="candidate_parsed_not_executed")
        recorder.append("candidate", dict(raw=raw, candidate_hash=digest(raw), context_hash=context.hashes["context_hash"],
            parse_latency_ns=time.perf_counter_ns()-parse_started, **binding))
        return raw, plan, schemas
