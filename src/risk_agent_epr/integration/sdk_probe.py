"""Actual SDK serialization over exact MockTransport; never a server request."""
from __future__ import annotations

from dataclasses import asdict
import json
import time

import httpx2
from smolagents.models import ChatMessage, MessageRole
from risk_agent.agent.agent_state_adapter import serialize_chat_message
from risk_agent.agent.recording_model import ExpectedModelRequest, _public_tool_schema
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.collection.continue_acceptance import AcceptanceRecordingModel
from risk_agent.collection.final_answer_contract import ContractFinalAnswerTool, install_typed_wire
from risk_agent.intervention.production_adapter import ProductionAdapter
from risk_agent.monitoring import RuntimeState, BudgetState, ProviderAuditContext, ProviderResponseAudit
from .planner import CandidateTool, candidate_schema, parse_response


def probe_sdk(root, directory, contract, candidate, *, schema_override=None):
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    wire = []
    schema = schema_override if schema_override is not None else candidate_schema(root)
    tools = [CandidateTool(schema), ContractFinalAnswerTool(contract)]
    def reply(request):
        body = json.loads(request.content)
        wire.append(body)
        return httpx2.Response(200, json={"id": "d10c-mock-sdk", "model": "Qwen/Qwen3-8B",
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {"role": "assistant", "content": None,
                "tool_calls": [{"id": "d10c-mock-plan", "type": "function", "function": {"name": "epr_candidate_plan",
                    "arguments": json.dumps({"candidate": candidate})}}]}}],
            "usage": {"prompt_tokens": 64, "completion_tokens": 32, "total_tokens": 96}})
    settings = RemoteModelSettings.from_yaml(root/"configs/remote_model_continue_v2_2.yaml")
    adapter = ProductionAdapter(settings=settings, worker_id="worker-0", transport=httpx2.MockTransport(reply))
    lease = adapter.acquire()
    runtime = RuntimeState(seed=20261209, budget=BudgetState(50000, 12, 900))
    messages = [ChatMessage(role=MessageRole.USER, content=[{"type": "text", "text": "Offline SDK schema fixture; no task or hidden answer."}])]
    serialized = [serialize_chat_message(m) for m in messages]
    model = None
    try:
        install_typed_wire(lease.model, contract)
        model = AcceptanceRecordingModel(lease.model, runtime=runtime, started=time.monotonic(), clock=time.monotonic,
            max_context=8192, max_model_calls=10, provider_audit=ProviderResponseAudit(directory/"provider_audit"),
            provider_audit_context=ProviderAuditContext(run_id=directory.name, task_id=contract.public_task.task_id,
                attempt_index=1, worker_id="worker-0", model_id=settings.model_id,
                model_version="MOCK_NOT_REMOTE_ATTESTATION", endpoint="offline://mock-sdk", phase="d10c_mock_sdk"))
        model.bind_step_state_provider(lambda: (2, 10))
        model.expect(ExpectedModelRequest(serialized, canonical_hash(serialized), _public_tool_schema(tools), dict(model.kwargs),
            settings.model_id, 2, 9, 0, 10, 0, 12, 0, 50000, 0.0, 900))
        adapter.bind_recorder(model)
        response = model.generate(messages, tools_to_call_from=tools,
            tool_choice={"type": "function", "function": {"name": "epr_candidate_plan"}})
        parsed, plan = parse_response(response)
        model.record_parsing_outcome(response, parsing_status="success", reason="mock_sdk_candidate_parsed")
        emitted = next(t for t in wire[0]["tools"] if t["function"]["name"] == "epr_candidate_plan")
        actual = emitted["function"]["parameters"]["properties"]["candidate"]
        expected = {**schema, "description": tools[0].inputs["candidate"]["description"]}
        final = next(t for t in wire[0]["tools"] if t["function"]["name"] == "final_answer")
        original_answer = {k: v for k, v in final["function"]["parameters"]["properties"]["answer"].items() if k != "description"}
        if actual != expected or original_answer != contract.schema or parsed != candidate:
            raise ValueError("SDK_candidate_or_original_answer_schema_changed")
        return dict(status="PASS", transport="MockTransport", actual_sdk_send_count=len(wire), real_network_requests=0,
            candidate_schema_equal=True, original_answer_schema_equal=True, native_candidate_object=isinstance(parsed, dict),
            input_contract_verified=model.first_request_verified, retries=lease.model.client.max_retries,
            sdk_wire_schema_hash=canonical_hash(wire[0]["tools"]), candidate_hash=canonical_hash(candidate))
    finally:
        lease.close()
        if lease.receipt()["cleanup_errors"]:
            raise RuntimeError("mock_sdk_resource_release_failed")
