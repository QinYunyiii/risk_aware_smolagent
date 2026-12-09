"""Outcome-independent prospective task and budgets. No grant/nonce/run created."""
from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from types import SimpleNamespace
import yaml

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.collection.benchmark_tools import DOMAIN_TOOL_NAMES, TOOL_DEFINITIONS
from risk_agent.collection.final_answer_contract import ContractFinalAnswerTool, wire_for_domain
from .fixtures import fixture_task
from .context import public_view
from .planner import PLAN_PROMPT, FINAL_PROMPT, candidate_schema
from .budget import LIMITS, SOURCE_LIMITS, PROTOCOL_LIMITS, REQUEST_JOINT_CAP, MAX_CONTROLLED_TOOLS

TASK_ID = "d10c_data_twostage_threshold_total_001"
SAMPLING = dict(version="d10c-first-public-unfinished-v1", public_only=True,
    rule="First settled nonterminal natural decision boundary with >=1 public Observation/Error, a known unfinished hard obligation, restorable state and no infrastructure failure",
    error_and_partial_evidence_preference="Report if present at that first boundary; never defer or resample to obtain it",
    source_attempts=1, maximum_primary_checkpoints=1, alternate_task=False, retry_source=False,
    no_checkpoint_outcome="NO_ELIGIBLE_CHECKPOINT; no branches and no failure label")


def prospective_task(root):
    parameter = 10000+int(hashlib.sha256(b"D10C|prospective|20261209|v1").hexdigest()[:12], 16)%90000
    task, contract = fixture_task(root, kind="data_twostage_threshold_total", n=parameter, task_id=TASK_ID)
    fault = dict(fault_id="d10c_readonly_source_fault_v1", fault_type="F2_API_503", fault_seed=20261210,
        target_tool="read_csv", call_indices=[1], parameters={})
    return task, contract, fault, parameter


def public_tools(contract):
    tools = [SimpleNamespace(name=name, description=TOOL_DEFINITIONS[name].description,
                inputs=dict(TOOL_DEFINITIONS[name].inputs), output_type="any", output_schema=None)
             for name in DOMAIN_TOOL_NAMES[contract.public_task.domain]]
    return [*tools, ContractFinalAnswerTool(contract)]


def proposed_manifest(root, *, frozen_code_commit):
    task, contract, fault, parameter = prospective_task(root)
    view = public_view(contract.public_task, public_tools(contract), "NOT_YET_CAPTURED")
    if view.extraction_status != "SUPPORTED_PUBLIC_FORM" or len(view.obligations) < 2:
        raise ValueError("prospective_public_contract_not_supported")
    old = json.loads((root/"docs/phase2/audits/p2_d10b_evidence_ledger_fixtures.json").read_text())
    excluded = sorted({r["task_id"] for r in old["historical_prefixes"]})
    if task.task_id in excluded:
        raise ValueError("prospective_task_reuses_known_case")
    prior = json.loads((root/"docs/phase2/audits/p2_d9_task_manifest.json").read_text())
    task_hash = canonical_hash(task_to_dict(task))
    fixture_hash = canonical_hash([asdict(f) for f in task.files])
    if any(c["task_id"] == task.task_id or c["hashes"]["task_spec_hash"] == task_hash for c in prior["cases"]):
        raise ValueError("prospective_instance_collision")
    settings = RemoteModelSettings.from_yaml(root/"configs/remote_model_continue_v2_2.yaml")
    original_proposal = yaml.safe_load((root/"configs/formal_intervention_expansion_v1.yaml").read_text())
    return dict(schema_version="p2_d10c_single_task_manifest_v1", status="PROPOSED_NOT_APPROVED_NOT_EXECUTABLE",
        approval_received=False, research_dataset_eligible=False, runtime_vllm_version="UNKNOWN",
        code_freeze_commit=frozen_code_commit,
        final_review_head_binding="Mandatory exact final delivery HEAD supplied by the user's new approval; verify against git rev-parse HEAD before claiming a nonce",
        task=dict(task_id=task.task_id, template_id=task.template_id, domain=task.domain.value, split="train",
            public_goal=task.prompt, instance_parameter_n=parameter, task_spec_hash=task_hash,
            fixture_hash=fixture_hash, answer_contract_hash=contract.digest, public_task_view_hash=view.view_hash,
            fault_config_hash=canonical_hash(fault), source_fault_public_input=False,
            task_selection="Most public obligations among executable Data forms (4 vs 3); new deterministic parameter; no outcome selection",
            template_seen_before=True, new_instance_not_independent_template_test=True),
        evaluator_only_fault=dict(configuration=fault, never_model_input=True, unchanged_injector=True,
            not_guaranteed_to_trigger_if_model_selects_alternative_tool=True),
        excluded_historical_task_ids=excluded, historical_cp_count=16, known_harm_cp_count=7, frozen_control_cp_count=10,
        checkpoint=dict(checkpoint_id=None, checkpoint_hash=None, source_prefix_hash=None, six_hashes=None,
            evidence_ledger_hash=None, obligation_ledger_hash=None, candidate_wire_schema_hash=None, sampling=SAMPLING),
        model=dict(model_id=settings.model_id, model_version=settings.model_version, worker_id="worker-0",
            inference=settings.inference, config_sha256=hashlib.sha256((root/"configs/remote_model_continue_v2_2.yaml").read_bytes()).hexdigest(),
            worker_failover=False, max_automatic_retries=0),
        schema_hash=hashlib.sha256((root/"schemas/p2_d10b_epr_schema_v1.json").read_bytes()).hexdigest(),
        prompt_hash=hashlib.sha256(PLAN_PROMPT.encode()).hexdigest(),
        prompt_hashes={name: hashlib.sha256(text.encode()).hexdigest() for name, text in dict(
            source_goal=task.prompt, original_replan=original_proposal["actions"]["REPLAN"]["intervention_prompt"],
            epr_candidate=PLAN_PROMPT, epr_final_answer=FINAL_PROMPT).items()},
        candidate_schema_base_hash=canonical_hash(candidate_schema(root)),
        tool_schema_hash=canonical_hash(wire_for_domain(task.domain, contract)),
        verifier=dict(version="intervention-expansion-verifier-v1", sha256=hashlib.sha256((root/"src/risk_agent/benchmark/intervention_expansion_verifier.py").read_bytes()).hexdigest()),
        actions=["CONTINUE", "REPLAN", "EPR"], order_seed=20261209,
        budget=dict(native_checkpoint_protocol_limits=PROTOCOL_LIMITS, source_subcap=SOURCE_LIMITS,
            source_plus_each_branch_outer_limits=LIMITS, reserve_per_request=REQUEST_JOINT_CAP,
            epr_phase_caps=dict(candidate_requests=1, correction_requests=0, final_answer_requests=1, maximum_controlled_tools=MAX_CONTROLLED_TOOLS),
            cohort_maximum=dict(model_requests=19, joint_tokens=118432, tool_attempts=20, agent_steps=26, wall_seconds=900),
            derivation="For Source request s>=1: s+2*(9-s)+2<=19. Joint<=2*50000+2*9216-SourceTokens<=118432. Tools t>=1: t+2*(8-t)+5<=20. Steps a>=1: a+2*(10-a)+7<=26. Wall<=3*300. Source counted once.",
            full_pairing_guaranteed=False, original_protocol_not_changed=True),
        preflight=dict(ssh_limit=2, authenticated_GET_limit=1, generation_requests=0, no_tunnel_creation=True,
            strict_tls=True, exact_worker_binding=True, time_evidence_version="separated_identity_time_evidence_v2",
            fresh_full_attestation_if_required=True, maximum_full_preparations=1,
            maximum_weight_read_bytes=16381550382, maximum_preflight_seconds=14550,
            version_UNKNOWN_allowed_only_as_engineering_research_ineligible=True,
            actual_identity_evidence="UNKNOWN_NOT_COLLECTED_THIS_ROUND"),
        run_id="p2_d10c_prospective_single_20261209_001",
        private_output="runs/phase2_p2_d10c_prospective/p2_d10c_prospective_single_20261209_001/",
        approval_reference=None, nonce=None, run_created=False,
        proposed_grant_validity_seconds=18000,
        adapter_entry=dict(context="risk_agent_epr.integration.context.build_context",
            planner="risk_agent_epr.integration.planner.PlanGenerator.generate",
            executor="risk_agent_epr.integration.executor.ControlledExecutor.execute",
            parent_requirement="Existing admitted Agent/RecordingModel/owned client; new single-use parent grant, fresh identity proof and same restore/hash contracts required",
            shipped_cli="OFFLINE_ONLY_NO_LIVE_MODE"),
        stop_conditions=["No eligible CP", "Identity/TLS/authorization/budget reset/integrity/cleanup failure",
            "EPR REJECT/UNKNOWN/NEEDS_REFRESH/BLOCKED_BUDGET: no tools, no second plan, no fallback"],
        no_recovery_effect_claim=True)
