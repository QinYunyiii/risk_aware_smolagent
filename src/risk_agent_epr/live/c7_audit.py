"""Cross-check C7 receipts against the parent, renderer, wire and SDK evidence."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.user_confirmed_admission import MODE
from risk_agent_epr.integration.c7_planner import PROMPT
from risk_agent_epr.integration.planner import CandidateTool
from .contracts import C7, ROLE, require, receipt_scope
from .c6_offline import read


def verify_epr_receipts(directory: Path, epr: dict, providers: list[dict], synthetic: bool) -> None:
    parent = read(directory / "parent_receipt.json")
    grant = parent["grant"]
    require(parent["schema"] == grant["schema"] == C7.grant_schema
            and parent["grant_digest"] == receipt_scope(grant)
            and grant["run_id"].startswith("p2_d10c7_")
            and grant["nonce_scope"] == "p2_d10c7:" + grant["run_id"], "C7_parent_scope")
    role = ROLE if synthetic else MODE
    require(type(synthetic) is bool and parent["evidence_role"] == grant["evidence_role"] == role
            and (parent["confirmation_sha256"] is None) == synthetic, "C7_parent_provenance")
    if not synthetic:
        require(directory.name == grant["run_id"] and grant["reference"].startswith(C7.approval_prefix),
                "C7_real_run_binding")
    inner = read(directory / "collection/EPR/result.json")
    outer = read(directory / "collection/EPR_result.json")
    additions = {"cost", "source_counted_again", "paired_budget_hash"}
    expected = {k: v for k, v in outer.items() if k not in additions}
    require(additions <= outer.keys() and canonical_hash(inner) == canonical_hash(expected)
            and canonical_hash(outer) == canonical_hash(epr), "C7_EPR_result_disagreement")

    phase = read(directory / "EPR_receipt.json")
    provider, = [p for p in providers if p["phase"] == "EPR"]
    wire = provider["wire"]
    count = len(wire)
    require(phase["phase"] == "EPR" and phase["cost"] == outer["cost"] == provider["parent_cost"]
            and phase["evidence_role"] == (ROLE if synthetic else "live_engineering_not_formal")
            and count == phase["cost"]["model_requests"] == provider["model_requests"] == inner["model_requests"]
            and inner["candidate_requests"] == min(1, count) and inner["final_answer_requests"] == max(0, count-1)
            and count <= 2 and inner["fallback_used"] is False and inner["correction_requests"] == 0,
            "C7_EPR_request_disagreement")
    require(inner["evidence_role"] == (ROLE if synthetic else "live_d10c_single_task_engineering")
            and type(inner["real_qwen_calls"]) is int and inner["real_qwen_calls"] == (0 if synthetic else count),
            "C7_EPR_provenance")
    path = directory / "collection/EPR/provider_audit/provider_response_audit.jsonl"
    responses = [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []
    require(len(responses) == count, "C7_EPR_provider_count")
    if not count:
        return
    registered = read(directory / "actual_dynamic_schema.json")
    require(registered["recorded_before_candidate_send"] is True and registered["synthetic_fixture"] is synthetic
            and registered["candidate_schema_hash"] == canonical_hash(registered["schema"]) == phase["dynamic_schema_hash"]
            and registered["checkpoint_id"] == inner["checkpoint_id"]
            and registered["context_hash"] == inner["context_hashes"]["context_hash"], "C7_EPR_schema_receipt")
    planning = wire[0]["context_wire"]
    declaration = planning["tools"][-1]["function"]
    require(declaration["name"] == CandidateTool.name and
            declaration["parameters"]["properties"]["candidate"] == CandidateTool(registered["schema"]).inputs["candidate"]
            and canonical_hash(planning["tools"][:-1]) == grant["tool_schema_hash"], "C7_EPR_candidate_declaration")
    prompt = planning["messages"][0]
    require(prompt["role"] == "system" and prompt["content"] == [{"type": "text", "text": PROMPT}]
            and grant["prompt_hashes"]["epr_candidate"] == inner["instruction_hash"] ==
            hashlib.sha256(PROMPT.encode()).hexdigest(), "C7_EPR_prompt_binding")
    for row, response, name in zip(wire, responses, ("epr_candidate_plan", "final_answer")):
        request = row["context_wire"]
        require(request["tool_choice"] == {"type": "function", "function": {"name": name}}
                and canonical_hash(request["tools"]) == registered["wire_schema_hash"], "C7_EPR_tool_binding")
        sent = row["raw_response_snapshot"]
        sdk = response["raw_response_snapshot"]
        def functions(snapshot):
            return [(call["id"], call["function"]["name"], call["function"]["arguments"])
                    for call in snapshot["choices"][0]["message"].get("tool_calls") or []]
        require(sent["id"] == sdk["id"] and functions(sent) == functions(sdk)
                and sent["choices"][0]["finish_reason"] == sdk["choices"][0]["finish_reason"]
                and all(sent["usage"][k] == sdk["usage"][k] for k in ("prompt_tokens", "completion_tokens")),
                "C7_EPR_provider_binding")
