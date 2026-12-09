"""Build the standalone strict EPR artifact/interface schema using local types."""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]


def build_schema() -> dict:
    string = {"type": "string"}
    number = {"type": "number", "minimum": 0}
    integer = {"type": "integer", "minimum": 0}
    boolean = {"type": "boolean"}
    nullable = {"type": ["string", "null"]}
    sha = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
    def array(items=string):
        return {"type": "array", "items": items}
    def ref(name):
        return {"$ref": "#/$defs/"+name}
    def obj(properties, required=None):
        return {"type": "object", "properties": properties,
                "required": list(properties) if required is None else required, "additionalProperties": False}
    def enum(*values):
        return {"enum": list(values)}
    dimensions = {k: number for k in ("model_requests", "joint_tokens", "tool_attempts", "wall_seconds", "agent_steps")}
    d = {}
    d["predicate"] = obj(dict(column=string, operator=enum("eq", "ne", "gt", "gte", "lt", "lte", "UNKNOWN"), value=string))
    op = dict(obligation_id=string, public_constraint_ref=string, predicate=string, required_source=array(),
              required_scope=array(ref("predicate")), required_semantics=string, column=nullable, group_by=nullable,
              dependencies=array(), completion_criteria=enum("SYMBOLIC_OPERATION", "FINAL_PUBLIC_RELATION", "UNKNOWN"), unit=nullable)
    d["obligation"] = obj(op)
    d["obligation_state"] = obj(dict(op, supporting_evidence_ids=array(), status=enum("UNRESOLVED", "PARTIALLY_SUPPORTED", "PUBLICLY_SUPPORTED", "CONFLICTED", "UNKNOWN"), status_scope=string))
    d["obligation_snapshot"] = obj(dict(evidence_revision_hash=sha, step=integer, obligations=array(ref("obligation_state"))))
    d["public_view"] = obj(dict(task_id=string, template_id=string,
        domain=enum("data_analysis", "file_retrieval", "calculation_logic", "api_workflow"), view_hash=sha,
        goal_kind=string, extraction_status=enum("SUPPORTED_PUBLIC_FORM", "UNKNOWN"), public_definition_ref=string,
        answer_contract_ref=string, obligations=array(ref("obligation")), unknown_fields=array(), source_scope_definitions=array(), allowed_operations=array()))
    d["evidence"] = obj(dict(evidence_id=string, revision={"type": "integer", "minimum": 1}, source_event_ref=string,
        source_hash=sha, available_at_step=integer, event_sequence=integer, data_owner=string, file_version=string,
        source_scope=array(ref("predicate")), columns=array(), unit=nullable, metric_semantics=string, column=nullable,
        group_by=nullable, transformation_lineage=array(), status=enum("TOOL_REPORTED", "PUBLIC_RELATION_CHECKED", "ERROR_ONLY", "CONFLICTED", "INVALIDATED", "UNKNOWN"),
        lock_eligibility=enum("VERIFIED_PRESERVE", "NOT_LOCKABLE", "UNKNOWN"), verification_scope=nullable,
        valid_since=integer, invalidation_ref=nullable, operation_fingerprint=sha, payload_sha256=sha,
        selection_completeness=enum("REPORTED_FULL_SOURCE", "PUBLIC_TRANSFORM_COMPLETE", "UNKNOWN", "NOT_APPLICABLE")))
    d["ledger"] = obj(dict(revision_hash=sha, public_view_hash=sha, checkpoint_id=string, event_count=integer,
                           current=array(ref("evidence")), revisions=array(ref("evidence")), raw_payloads_exported={"const": False}))
    d["step"] = obj(dict(step_id=string, operation=string, source=string, depends_on=array(), predicates=array(ref("predicate")),
        metric_semantics=string, column=nullable, group_by=nullable, unit=nullable, obligation_ids=array(),
        expected_output_type=string, reason=nullable, reason_evidence_ids=array(), input_payload_hash={"anyOf": [sha, {"type": "null"}]}))
    d["plan"] = obj(dict(plan_id=string, checkpoint_id=string, public_view_hash=sha, preserved_evidence_ids=array(),
        addressed_obligation_ids=array(), steps=array(ref("step")), budget_ledger_id=string,
        consumed_budget=obj(dimensions, []), budget_estimate=obj(dimensions, []),
        phase=enum("PROPOSED", "OBSERVED_IN_PROGRESS", "OBSERVED_TERMINAL"), final_output_sha256={"anyOf": [sha, {"type": "null"}]}))
    d["json_value"] = {"oneOf": [{"type": "null"}, boolean, {"type": "number"}, string,
        array(ref("json_value")), {"type": "object", "additionalProperties": ref("json_value")}]}
    input_step = dict(d["step"]["properties"])
    input_step["step_id"] = {"type": "string", "minLength": 1, "pattern": "^(?!E)"}
    d["candidate_input_step"] = obj(input_step, ["step_id", "operation"])
    input_properties = {k: v for k, v in d["plan"]["properties"].items() if k != "final_output_sha256"}
    input_properties.update(steps=array(ref("candidate_input_step")), phase={"const": "PROPOSED"}, final_output=ref("json_value"))
    d["candidate_input"] = obj(input_properties, [k for k in input_properties if k not in ("phase", "final_output")])
    d["issue"] = obj(dict(violation_code=string, explanation=string, affected_evidence_ids=array(),
        affected_obligation_ids=array(), affected_step_ids=array(), source_refs=array(), uncertainty=nullable, severity=enum("ERROR", "WARNING")))
    d["validation"] = obj(dict(decision=enum("ACCEPT", "REJECT", "UNKNOWN", "NEEDS_REFRESH", "BLOCKED_BUDGET"),
        issues=array(ref("issue")), covered_obligation_ids=array(), ledger_revision_hash=sha))
    d["event"] = obj(dict(event_id=string, sequence=integer, step=integer, tool=string, arguments_json=string,
        result_json=string, source_ref=string, source_hash=sha, error=boolean, file_version=nullable))
    d["budget"] = obj({k: string for k in ("ledger_id", "limits_json", "consumed_json", "reserved_json", "minimum_followup_json", "inherited_consumed_json")})
    contract = obj(dict(description=nullable, inputs={"type": ["object", "null"]}, output_type=nullable, output_schema={"type": ["object", "null"]}))
    d["public_input"] = obj(dict(task_id=string, template_id=string, domain=string, public_goal=string,
        public_tool_contracts={"type": "object", "additionalProperties": contract}, public_definition_ref=string, answer_contract_ref=string))
    d["oracle"] = obj(dict(fixture_id=string, category=string, decision=enum("ACCEPT", "REJECT", "UNKNOWN", "NEEDS_REFRESH", "BLOCKED_BUDGET"), violation_codes=array(), reason=string))
    d["synthetic_candidate"] = obj(dict(fixture_id=string, fixture_type={"const": "SYNTHETIC_NOT_EXPERIMENTAL"}, public_input=ref("public_input"),
        synthetic_events=array(ref("event")), at_step=integer, candidate=ref("plan"), budget=ref("budget"), oracle=ref("oracle")))
    d["prefix"] = obj(dict(checkpoint_id=string, task_id=string, template_id=string, public_view=ref("public_view"), source_prefix_hash=sha,
        evidence=ref("ledger"), obligations=ref("obligation_snapshot"), budget=obj(dict(ledger_id=string, limits=obj(dimensions), consumed=obj(dimensions))), immutable_source_only={"const": True}))
    d["event_check"] = obj(dict(event_id=string, source_ref=string, event_hash=sha, sequence=integer, step=integer,
        before_observation=ref("validation"), after_evidence_status=string, after_lock_eligibility=string, after_ledger_hash=sha))
    d["path"] = obj(dict(path_id=string, checkpoint_id=string, action=enum("CONTINUE", "REPLAN", "RETRY"),
        candidate_kind={"const": "OBSERVED_ACTION_PATH_NOT_A_VERBAL_PLAN"}, source_prefix_hash=sha, candidate=ref("plan"),
        event_checks=array(ref("event_check")), output_ref=nullable, budget_scope=string))
    d["prediction"] = obj(dict(path_id=string, checkpoint_id=string, action=enum("CONTINUE", "REPLAN", "RETRY"), source_prefix_hash=sha,
        result=ref("validation"), rolling_check_count=integer, detected_codes=array(), evidence_revision_count=integer,
        final_obligation_snapshot=ref("obligation_snapshot"), prediction_frozen_before_labels={"const": True}, labels_used_by_algorithm={"const": False}))
    d["synthetic_prediction"] = obj(dict(fixture_id=string, category=string, result=ref("validation"), latency_ns=integer,
        ledger_serialized_bytes=integer, observation_input_bytes=integer, ledger_summary_bytes=integer, constraint_count=integer, oracle_match=boolean))
    d["check_summary"] = obj(dict(path_id=string, decision=enum("ACCEPT", "REJECT", "UNKNOWN", "NEEDS_REFRESH", "BLOCKED_BUDGET"), detected_codes=array()))
    d["fraction"] = obj(dict(numerator=integer, denominator=integer, value={"type": ["number", "null"], "minimum": 0, "maximum": 1}, unit=string, note=string))
    d["historical_evaluation"] = obj(dict(prediction_hash_before_labels=sha, original_labels_unchanged={"const": True},
        harm_comparisons=array(obj(dict(checkpoint_id=string, action=enum("REPLAN", "RETRY"), historical_y=enum(0, 1), check=ref("check_summary")))),
        unique_harm_checkpoints=integer, frozen_control_matches=array(obj(dict(match_index=integer, harm_checkpoint_id=string,
            action=enum("REPLAN", "RETRY"), stratum=enum("BOTH_SUCCESS", "BOTH_FAILURE"), control_checkpoint_id=string,
            baseline_check=ref("check_summary"), action_check=ref("check_summary"),
            historical_outcomes={"type": "object", "additionalProperties": enum(0, 1)}, original_match_hash=sha))),
        control_match_count=integer, unique_control_checkpoints=integer,
        source_coincidence_negatives=array(obj(dict(checkpoint_id=string, action=enum("CONTINUE", "RETRY"), check=ref("check_summary"), interpretation=string))),
        harm_decisions={"type": "object", "additionalProperties": integer}, matched_control_action_decisions={"type": "object", "additionalProperties": integer},
        inferential_scope=string, historical_success_is_not_fixture_validity_oracle={"const": True}))
    rate_names = ("constraint_coverage", "unfinished_obligation_omission_detection", "provenance_violation_detection",
                  "semantic_type_violation_detection", "invalid_candidate_rejection_rate", "valid_alternative_acceptance_rate",
                  "evidence_invalidation_correctness", "unknown_handling_accuracy", "false_positive_rate", "false_negative_rate")
    d["metrics"] = obj(dict({k: ref("fraction") for k in rate_names},
        valid_fixture_abstentions=integer, average_validation_latency_ms=number, latency_scope=string,
        ledger_storage_overhead=obj(dict(ledger_bytes=integer, public_event_input_bytes=integer, additional_bytes={"type": "integer"},
            ledger_to_input_ratio={"type": ["number", "null"]}, hash_summary_bytes=integer, scope=string)),
        fixture_count=integer, fixture_oracle_matches=integer, fixture_decisions={"type": "object", "additionalProperties": integer},
        historical_harm_comparisons=integer, historical_harm_checkpoints=integer, historical_control_matches=integer, historical_control_checkpoints=integer,
        real_EPR_rollouts={"const": 0}, EPR_recovery_success_rate={"type": "null"}, no_model_effectiveness_claim={"const": True}, research_dataset_eligible={"const": False}))
    common = dict(schema_version={"const": "p2_d10b_epr_v1"}, analysis={"const": "P2-D10-B"}, base_commit={"type": "string", "pattern": "^[0-9a-f]{40}$"},
        status=enum("D10B_COMPLETE_OFFLINE_PASS", "D10B_COMPLETE_PARTIAL", "D10B_BLOCKED"), research_dataset_eligible={"const": False},
        experiment_operations=obj({k: {"const": 0} for k in ("SSH", "authenticated_GET", "Qwen", "Source", "Checkpoint", "Restore", "CONTINUE", "RETRY", "REPLAN", "GPU", "training")}),
        GitHub_delivery_separate={"const": True}, raw_historical_payloads_exported={"const": False},
        input_artifact_hashes={"type": "object", "additionalProperties": sha},
        algorithm_source_hashes={"type": "object", "additionalProperties": sha})
    def document(kind, fields):
        return obj(dict(common, document_type={"const": kind}, **fields))
    run = obj(dict(path=string, manifest_sha256=sha, members=integer))
    documents = [
        document("evidence_ledger_fixtures", dict(synthetic=array(obj(dict(fixture_id=string, public_view=ref("public_view"), evidence=ref("ledger")))),
            historical_prefixes=array(ref("prefix")), protected_history=obj(dict(all_match={"const": True}, members=integer, runs=array(run))))),
        document("obligation_ledger_fixtures", dict(synthetic=array(obj(dict(fixture_id=string, snapshot=array(ref("obligation_state"))))),
            historical_prefixes=array(obj(dict(checkpoint_id=string, source_prefix_hash=sha, snapshot=ref("obligation_snapshot")))))),
        document("candidate_plan_fixtures", dict(oracle_table_sha256=sha, synthetic=array(ref("synthetic_candidate")),
            historical_paths=array(ref("path")), original_verbal_plans={"const": "UNKNOWN_NOT_RECORDED"})),
        document("validator_results", dict(synthetic=array(ref("synthetic_prediction")), historical_predictions=array(ref("prediction")),
            prediction_freeze=obj(dict(path=string, prediction_hash=sha)), historical_evaluation=ref("historical_evaluation"))),
        document("epr_metrics", dict(metrics=ref("metrics"), limitations=array())),
    ]
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": "urn:risk-agent:p2-d10b-epr:v1",
            "description": "Offline candidate validator interfaces and sanitized artifacts; ACCEPT is not Agent success.",
            "$defs": d, "oneOf": documents}


if __name__ == "__main__":
    (ROOT/"schemas/p2_d10b_epr_schema_v1.json").write_text(json.dumps(build_schema(), indent=2)+"\n")
