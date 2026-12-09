"""Offline integration artifact schema; original EPR/answer schemas are immutable."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def schema():
    s = {"type": "string"}; b = {"type": "boolean"}; n = {"type": "number"}; z = {"type": "integer", "minimum": 0}
    nullable = {"type": ["string", "null"]}
    sha = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
    sha40 = {"type": "string", "pattern": "^[0-9a-f]{40}$"}
    def arr(item=s):return {"type": "array", "items": item}
    def obj(props, required=None):return {"type": "object", "properties": props, "required": list(props) if required is None else required, "additionalProperties": False}
    def ref(name):return {"$ref": "#/$defs/"+name}
    def maybe(spec):return {"anyOf": [spec, {"type": "null"}]}
    d = {}
    dimensions = {k: n for k in ("model_requests", "joint_tokens", "tool_attempts", "agent_steps", "wall_seconds")}
    d["dimensions"] = obj(dimensions)
    d["nullable_dimensions"] = obj({k: maybe(v) if k == "joint_tokens" else v for k, v in dimensions.items()})
    d["native_budget"] = {"type": "object", "additionalProperties": n}
    d["hashes"] = obj({k: sha for k in ("agent_state_hash", "next_model_input_hash", "environment_state_hash", "runtime_state_hash", "identity_config_hash", "combined_state_hash")})
    d["context_hashes"] = obj(dict({k: sha for k in ("source_prefix_hash", "public_task_view_hash", "evidence_ledger_hash", "obligation_ledger_hash", "budget_ledger_hash", "context_hash")}, build_code_version=s))
    d["issue"] = obj(dict(violation_code=s, explanation=s, affected_evidence_ids=arr(), affected_obligation_ids=arr(), affected_step_ids=arr(), source_refs=arr(), uncertainty=nullable, severity={"enum": ["ERROR", "WARNING"]}))
    d["validation"] = obj(dict(decision={"enum": ["ACCEPT", "REJECT", "UNKNOWN", "NEEDS_REFRESH", "BLOCKED_BUDGET"]}, issues=arr(ref("issue")), covered_obligation_ids=arr(), ledger_revision_hash=sha))
    d["budget_receipt"] = obj(dict(source_consumed=ref("dimensions"), cumulative=ref("nullable_dimensions"), observed_counters=ref("dimensions"),
        limits=ref("dimensions"), branch_cost=ref("nullable_dimensions"), remaining=ref("dimensions"), budget_reset={"const": False},
        actual_usage_complete=b, reserved_unknown_usage=obj(dict(joint_tokens=z)), integrity_violation=nullable, conservative_highwater_charge=b))
    d["phase_costs"] = obj({k: maybe(z) for k in ("context_build_latency_ns", "planning_phase_latency_ns", "candidate_parse_latency_ns", "validation_latency_ns", "residual_validation_latency_ns", "execution_phase_latency_ns")})
    status = {"enum": ["VERIFIED", "REJECT", "UNKNOWN", "NEEDS_REFRESH", "BLOCKED_BUDGET", "FINAL_ANSWER_CONTRACT_FAILURE", "INFRASTRUCTURE_CENSORING", "TOOL_EXECUTION_FAILURE", "SAFETY_VETO"]}
    d["execution_row"] = obj(dict(case_id=s, status=status, synthetic_y={"enum": [0, 1, None]}, candidate_hash=maybe(sha),
        candidate_requests=z, final_answer_requests=z, actual_model_requests=z, tool_attempts=z,
        initial_validator=maybe(ref("validation")), context_hashes=maybe(ref("context_hashes")), rolling_updates=z,
        source_unchanged={"const": True}, client_closed={"const": True}, cleanup_errors={"const": 0},
        no_correction={"const": True}, no_fallback={"const": True}, budget=maybe(ref("budget_receipt")), phase_costs_ns=ref("phase_costs"),
        reason=nullable, synthetic_clock=b, original_verifier=maybe(obj(dict(passed=b, checks={"type": "object", "additionalProperties": b}))),
        audit_sha256=maybe(sha), candidate_native_object=b, raw_historical_trajectory_exported={"const": False}))
    d["generation_row"] = obj(dict(case_id=s, candidate_requests=z, native_object=b, candidate_hash=maybe(sha), context_hashes=maybe(ref("context_hashes")), correction_requests={"const": 0}, fallback_used={"const": False}))
    d["validation_row"] = obj(dict(case_id=s, validator=maybe(ref("validation")), execution_status=status, raw_audit_hash=maybe(sha), rolling_updates=z))
    d["oracle"] = obj(dict(case_id=s, expected_status=status))
    d["isolation"] = obj(dict({k: {"const": True} for k in ("complete", "initial_state_equal", "source_unchanged", "unique_workspaces", "unique_sqlite", "unique_clients", "all_clients_closed", "unique_agents", "unique_runtimes", "unique_budgets", "unique_models", "generation_equal")},
        branch_order=arr({"enum": ["CONTINUE", "REPLAN", "EPR"]}), order_seed=z, original_replan_prompt_changed={"const": False}, original_checkpoint_modified={"const": False}, research_dataset_eligible={"const": False}))
    d["binding"] = obj(dict(task_spec_hash=sha, source_prefix_hash=sha, checkpoint_hash=sha, six_hashes=ref("hashes"),
        restored_first_input_hash=sha, public_task_view_hash=sha, answer_contract_hash=sha, base_tool_schema_hash=sha,
        source_budget=ref("native_budget"), generation={"type": "object"}, paired_budget_hash=sha))
    d["branch_summary"] = obj(dict(action={"enum": ["CONTINUE", "REPLAN", "EPR"]}, status=s, y={"enum": [0, 1, None]}, initial_hashes=ref("hashes"),
        baseline_next_input_hash=sha, actual_first_model_input_hash=sha, expected_first_model_input_hash=sha,
        intervention_prompt_hash=maybe(sha), action_delta_hash=sha, paired_budget_hash=sha, cost=ref("nullable_dimensions"),
        initial_budget=ref("native_budget"), initial_model_calls=z, model_requests=z, tool_attempts=z))
    common = dict(schema_version={"const": "p2_d10c_integration_v1"}, base_commit=sha40, code_freeze_commit=maybe(sha40),
        status={"enum": ["D10C_OFFLINE_INTEGRATION_PASS_AWAITING_SINGLE_TASK_APPROVAL", "D10C_PARTIAL", "D10C_BLOCKED"]},
        evidence_role={"const": "SYNTHETIC_OFFLINE_ENGINEERING_ONLY"}, research_dataset_eligible={"const": False},
        real_network_operations={"const": 0}, real_model_calls={"const": 0}, input_code_hashes={"type": "object", "additionalProperties": sha},
        frozen_dependency_hashes={"type": "object", "additionalProperties": sha},
        fixture_oracle_hash=sha, fixture_suite_directory=s)
    def doc(kind, **props):return obj(dict(common, document_type={"const": kind}, **props))
    sdk = obj(dict(status={"const": "PASS"}, transport={"const": "MockTransport"}, actual_sdk_send_count={"const": 1}, real_network_requests={"const": 0},
        candidate_schema_equal={"const": True}, original_answer_schema_equal={"const": True}, native_candidate_object={"const": True},
        input_contract_verified={"const": True}, retries={"const": 0}, sdk_wire_schema_hash=sha, candidate_hash=sha))
    documents = [doc("candidate_generation", cases=arr(ref("generation_row")), sdk_mock=sdk),
        doc("validator_integration", cases=arr(ref("validation_row")), oracles=arr(ref("oracle"))),
        doc("execution", cases=arr(ref("execution_row")), oracle_matches=z, original_verifier_unchanged={"const": True}, real_EPR_success_rate={"type": "null"}, no_effectiveness_claim={"const": True}),
        doc("branch_isolation", pairs=arr(obj(dict(fixture=s, isolation=ref("isolation"), binding=ref("binding"), branches=arr(ref("branch_summary"))))),
            historical_integrity=obj(dict(all_match={"const": True}, members={"const": 5552}, runs=arr(obj(dict(path=s, manifest_sha256=sha, members=z)))))),
        doc("budget", native_protocol_limits=ref("dimensions"), outer_limits=ref("dimensions"), source_subcap=ref("dimensions"),
            cases=arr(obj(dict(case_id=s, ledger=maybe(ref("budget_receipt")), phase_costs_ns=ref("phase_costs"), synthetic_clock=b))), source_counted_once={"const": True}, extra_EPR_budget_granted={"const": False})]
    # Proposal subdocuments are typed and required; hashes/approval/future-state
    # fields are strict. Native model inference/identity-free rules are mappings.
    manifest_props = dict(schema_version={"const": "p2_d10c_single_task_manifest_v1"}, status={"const": "PROPOSED_NOT_APPROVED_NOT_EXECUTABLE"},
        approval_received={"const": False}, research_dataset_eligible={"const": False}, runtime_vllm_version={"const": "UNKNOWN"}, code_freeze_commit=sha40,
        final_review_head_binding=s, task={"type": "object", "required": ["task_id", "template_id", "task_spec_hash", "answer_contract_hash", "public_task_view_hash"],
            "properties": {"task_id": s, "template_id": s, "task_spec_hash": sha, "answer_contract_hash": sha, "public_task_view_hash": sha}},
        evaluator_only_fault={"type": "object"}, excluded_historical_task_ids=arr(), historical_cp_count={"const": 16}, known_harm_cp_count={"const": 7}, frozen_control_cp_count={"const": 10},
        checkpoint={"type": "object", "required": ["checkpoint_id", "checkpoint_hash", "source_prefix_hash", "six_hashes", "evidence_ledger_hash", "obligation_ledger_hash", "candidate_wire_schema_hash", "sampling"],
            "properties": {**{k: {"type": "null"} for k in ("checkpoint_id", "checkpoint_hash", "source_prefix_hash", "six_hashes", "evidence_ledger_hash", "obligation_ledger_hash", "candidate_wire_schema_hash")}, "sampling": {"type": "object"}}},
        model={"type": "object", "required": ["model_id", "worker_id", "inference", "worker_failover"], "properties": {"worker_id": {"const": "worker-0"}, "worker_failover": {"const": False}, "max_automatic_retries": {"const": 0}}},
        schema_hash=sha, prompt_hash=sha, prompt_hashes=obj({k: sha for k in ("source_goal", "original_replan", "epr_candidate", "epr_final_answer")}),
        candidate_schema_base_hash=sha, tool_schema_hash=sha, verifier=obj(dict(version=s, sha256=sha)), actions={"const": ["CONTINUE", "REPLAN", "EPR"]}, order_seed=z,
        budget={"type": "object", "required": ["native_checkpoint_protocol_limits", "source_subcap", "source_plus_each_branch_outer_limits", "cohort_maximum", "epr_phase_caps"],
            "properties": {k: ref("dimensions") for k in ("native_checkpoint_protocol_limits", "source_subcap", "source_plus_each_branch_outer_limits", "cohort_maximum")}},
        preflight={"type": "object"}, run_id=s, private_output=s, approval_reference={"type": "null"}, nonce={"type": "null"}, run_created={"const": False},
        proposed_grant_validity_seconds=z, adapter_entry={"type": "object"}, stop_conditions=arr(), no_recovery_effect_claim={"const": True})
    documents.append(obj(manifest_props))
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": "urn:risk-agent:p2-d10c:integration-v1", "$defs": d, "oneOf": documents}


if __name__ == "__main__":
    (ROOT/"schemas/p2_d10c_epr_integration_v1.schema.json").write_text(json.dumps(schema(), indent=2)+"\n")
