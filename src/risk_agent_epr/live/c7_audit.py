"""Cross-check planner receipts against the parent, renderer, wire and SDK evidence."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.user_confirmed_admission import MODE
from risk_agent_epr.integration.planner import CandidateTool
from .contracts import (C7, D17, D18, D19, chain_protocol, ROLE, require, receipt_scope, self_hosted_inference_policy,
                        scoped_inference_protocol, planner_for, timed_pilot, sha)
from .c6_offline import read


def verify_parent_provenance(directory: Path, parent: dict, synthetic: bool, protocol) -> None:
    """Bind live pilots to the original batch and ledger, even after local delegation ends."""
    grant = parent["grant"]
    role = ROLE if synthetic else MODE
    if not synthetic and timed_pilot(protocol):
        from .pilot_analysis import verify_scope, _claims
        from .pilot_delegation import MODE as delegated
        folder = directory.resolve().parent.parent
        root = folder.parents[2]
        manifest = root / protocol.manifest
        require(sha(manifest) == grant["manifest_sha256"], "C7_pilot_manifest")
        batch = read(manifest)
        require(folder == root / batch["private_output"] and directory.resolve() == folder/"tasks"/grant["run_id"],
                "C7_pilot_directory")
        scope = read(folder / "scope.json")
        verify_scope(batch, protocol, scope, grant["manifest_sha256"])
        if "delegation_sha256" in batch["entry"]:
            role = delegated
            require(grant.get("delegation_sha256") == batch["entry"]["delegation_sha256"], "C7_delegation_digest")
        else:
            require("delegation_sha256" not in grant, "C7_terminal_only")
        digest = receipt_scope(grant)
        require(scope["head"] == grant["final_head"] and scope["reference"] == grant["reference"]
                and scope["event_sha256"] == parent["confirmation_sha256"]
                and scope["issued_at"] == grant["issued_at"] and scope["expires_at"] == grant["expires_at"]
                and scope["grants"].get(grant["run_id"]) == parent["grant_digest"] == digest, "C7_pilot_event")
        _claims({protocol.namespace+":batch:"+batch["batch_id"]: canonical_hash(scope),
                 protocol.namespace+":approval:"+scope["reference"]: canonical_hash(scope),
                 protocol.namespace+":nonce:"+grant["nonce"]: digest,
                 protocol.namespace+":run:"+grant["run_id"]: digest,
                 protocol.namespace+":approval:"+grant["reference"]+":"+grant["run_id"]: digest})
    elif not synthetic:
        require("delegation_sha256" not in grant, "C7_terminal_only")
    require(type(synthetic) is bool and parent["evidence_role"] == grant["evidence_role"] == role
            and (parent["confirmation_sha256"] is None) == synthetic, "C7_parent_provenance")


def verify_epr_receipts(directory: Path, epr: dict, providers: list[dict], synthetic: bool, *, protocol=C7) -> None:
    phase_name = epr["action"] if protocol is D19 else "EPR"
    if protocol is D19:
        from .d19_wire import planner_class
        prompt_text = planner_class(phase_name,"audit")(Path(__file__).resolve().parents[3]).prompt
    else:
        prompt_text = planner_for(protocol).prompt
    parent = read(directory / "parent_receipt.json")
    grant = parent["grant"]
    require(parent["schema"] == grant["schema"] == protocol.grant_schema
            and parent["grant_digest"] == receipt_scope(grant)
            and grant["run_id"].startswith("p2_" + protocol.namespace + "_")
            and grant["nonce_scope"] == "p2_" + protocol.namespace + ":" + grant["run_id"], "C7_parent_scope")
    if scoped_inference_protocol(protocol):
        require(canonical_hash(grant.get("inference_policy")) == canonical_hash(self_hosted_inference_policy())
                and grant["worker_id"] == grant["inference_policy"]["worker_id"]
                and grant["model_id"] == grant["inference_policy"]["model_id"], "C8_inference_scope")
    verify_parent_provenance(directory, parent, synthetic, protocol)
    if not synthetic:
        require(directory.name == grant["run_id"] and grant["reference"].startswith(protocol.approval_prefix),
                "C7_real_run_binding")
    inner = read(directory / "collection" / phase_name / "result.json")
    outer = read(directory / "collection" / (phase_name+"_result.json"))
    additions = {"cost", "source_counted_again", "paired_budget_hash"}
    expected = {k: v for k, v in outer.items() if k not in additions}
    if protocol is D19:
        require(inner["action"]=="EPR" and outer["action"]==phase_name and phase_name in grant["execution_order"],
                "d19_outer_arm")
        expected["action"]="EPR"
    require(additions <= outer.keys() and canonical_hash(inner) == canonical_hash(expected)
            and canonical_hash(outer) == canonical_hash(epr), "C7_EPR_result_disagreement")

    phase = read(directory / (phase_name+"_receipt.json"))
    provider, = [p for p in providers if p["phase"] == phase_name]
    wire = provider["wire"]
    count = len(wire)
    require(phase["phase"] == phase_name and phase["cost"] == outer["cost"] == provider["parent_cost"]
            and phase["evidence_role"] == (ROLE if synthetic else "live_engineering_not_formal")
            and count == phase["cost"]["model_requests"] == provider["model_requests"] == inner["model_requests"]
            and inner["candidate_requests"] == min(1, count) and inner["final_answer_requests"] == max(0, count-1)
            and count <= 2 and inner["fallback_used"] is False and inner["correction_requests"] == 0,
            "C7_EPR_request_disagreement")
    require(inner["evidence_role"] == (ROLE if synthetic else "live_d10c_single_task_engineering")
            and type(inner["real_qwen_calls"]) is int and inner["real_qwen_calls"] == (0 if synthetic else count),
            "C7_EPR_provenance")
    path = directory / "collection" / phase_name / "provider_audit/provider_response_audit.jsonl"
    responses = [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []
    require(len(responses) == count, "C7_EPR_provider_count")
    if not count:
        return
    registered = read(directory / (phase_name+"_dynamic_schema.json" if protocol is D19 else "actual_dynamic_schema.json"))
    require(registered["recorded_before_candidate_send"] is True and registered["synthetic_fixture"] is synthetic
            and registered["candidate_schema_hash"] == canonical_hash(registered["schema"]) == phase["dynamic_schema_hash"]
            and registered["checkpoint_id"] == inner["checkpoint_id"]
            and registered["context_hash"] == inner["context_hashes"]["context_hash"], "C7_EPR_schema_receipt")
    planning = wire[0]["context_wire"]
    if scoped_inference_protocol(protocol):
        _verify_public_binding(directory, inner, registered, wire[0], protocol, phase_name)
    if protocol is D19:
        from .d19_wire import verify_requests
        verify_requests(directory,grant,providers,registered["schema"],wire,phase_name)
    elif protocol in (D17, D18):
        from .d17 import verify_requests
        verify_requests(directory, grant, providers, registered["schema"], wire, protocol=protocol)
    else:
        require(canonical_hash(planning["tools"][:-1]) == grant["tool_schema_hash"], "C7_EPR_registry")
    declaration = planning["tools"][-1]["function"]
    require(declaration["name"] == CandidateTool.name and
            declaration["parameters"]["properties"]["candidate"] == CandidateTool(registered["schema"]).inputs["candidate"], "C7_EPR_candidate_declaration")
    prompt = planning["messages"][0]
    expected_prompt = (grant["prompt_hashes"]["epr_by_phase"][phase_name] if protocol is D19
                       else grant["prompt_hashes"]["epr_candidate"])
    require(prompt["role"] == "system" and prompt["content"] == [{"type": "text", "text": prompt_text}]
            and expected_prompt == inner["instruction_hash"] ==
            hashlib.sha256(prompt_text.encode()).hexdigest(), "C7_EPR_prompt_binding")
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


def _verify_public_binding(directory: Path, inner: dict, registered: dict, row: dict, protocol, phase_name="EPR") -> None:
    """Rebuild the declaration from the public ledger and compare original arguments."""
    from risk_agent_epr.models import canonical, digest

    path = directory / "collection" / phase_name / "epr_audit.jsonl"
    events = [json.loads(line) for line in path.read_bytes().splitlines()]
    contexts = [event["value"] for event in events if event["kind"] == "context"]
    require(len(contexts) == 1, "C8_public_context_count")
    frame = contexts[0]
    body = frame["public"]
    context = SimpleNamespace(body=body, view=SimpleNamespace(**body["public_view"]))
    planner = planner_for(protocol)(Path(__file__).resolve().parents[3])
    projection = frame["planning"]
    if protocol is D19:
        from .d19_wire import rebuild,planner_class,prepared
        run_id = read(directory/"parent_receipt.json")["grant"]["run_id"]
        context,ledger = rebuild(directory,frame,phase_name,run_id)
        planner = planner_class(phase_name,run_id)(Path(__file__).resolve().parents[3])
        projection = json.loads(prepared(context,ledger.policy).planning_json)
    elif protocol is D18:
        from risk_agent_epr.integration.d16_replay import reconstruct
        from risk_agent_epr.integration.d18_planner import prepare_context
        context, _ = reconstruct(directory, frame)
        projection = json.loads(prepare_context(context).planning_json)
    elif protocol is D17:
        from risk_agent_epr.integration.d16_projection import encode
        projection, _ = encode(projection)
    schema = planner.bound_schema(context)
    message = row["context_wire"]["messages"][1]
    require(digest(body) == registered["context_hash"] and frame["hashes"] == inner["context_hashes"]
            and digest(frame["planning"]) == frame["hashes"]["planning_projection_hash"]
            and message == {"role": "user", "content": [
                {"type": "text", "text": "PUBLIC EPR CONTEXT\n" + canonical(projection)}]}
            and canonical(schema) == canonical(registered["schema"]), "C8_public_declaration")
    candidates = [event["value"] for event in events if event["kind"] == "candidate"]
    require(len(candidates) == int("candidate_plan_hash" in inner) and
            (candidates or ("validator" not in inner and not inner["tool_attempts"]
                            and not inner["final_answer_requests"])), "C8_candidate_count")
    if candidates:
        candidate = candidates[0]
        calls = row["raw_response_snapshot"]["choices"][0]["message"]["tool_calls"]
        require(len(calls) == 1 and calls[0]["function"]["name"] == CandidateTool.name,
                "C8_candidate_call")
        args = calls[0]["function"]["arguments"]
        envelope = json.loads(args) if isinstance(args, str) else args
        raw = candidate["raw"]
        require(canonical(envelope) == canonical({"candidate": raw})
                and digest(raw) == candidate["candidate_hash"] == inner["candidate_plan_hash"]
                and candidate["context_hash"] == registered["context_hash"], "C8_candidate_payload")
        planner.check_candidate(raw, schema)
    if chain_protocol(protocol):
        require(all(event["index"] == index and event["value_hash"] == digest(event["value"])
                    for index, event in enumerate(events, 1)), "C9_event_integrity")
        if inner["status"] == "CANDIDATE_PARSE_FAILURE":
            _verify_failure(events, row, inner, planner, schema)


def _verify_failure(events, row, inner, planner, schema) -> None:
    """Independently reproduce a rejected candidate from the unchanged wire envelope."""
    from risk_agent.monitoring.provider_response_audit import sanitize_audit_value
    from risk_agent_epr.integration.planner import parse_response

    failures = [e["value"] for e in events if e["kind"] == "candidate_parse_failed"]
    choice = row["raw_response_snapshot"]["choices"][0]
    require(len(failures) == 1 and failures[0]["status"] == inner["status"]
            and choice["finish_reason"] != "length", "C9_failure_provenance")
    calls = [SimpleNamespace(function=SimpleNamespace(**c["function"]))
             for c in choice["message"].get("tool_calls") or []]
    try:
        raw, _ = parse_response(SimpleNamespace(tool_calls=calls))
        planner.check_candidate(raw, schema)
    except (ValueError, TypeError) as error:
        require(sanitize_audit_value(str(error)) == inner["reason"] and getattr(error, "status", inner["status"]) == inner["status"],
                "C9_failure_reason")
    else:
        require(False, "C9_unreproducible_failure")
