"""Exact one-task scope on the existing AuthorizationSession DTO."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied, _date
from risk_agent.intervention.live_preflight import configuration_identity
from risk_agent_epr.integration.budget import LIMITS, SOURCE_LIMITS

BASE = '967cf161610ec33211e4369c73d9f4c6a2129771'
MANIFEST = 'docs/phase2/audits/p2_d10c_single_task_manifest_v2.json'
ACCEPTANCE = 'docs/phase2/audits/p2_d10c_live_admission_acceptance.json'
ROLE = 'SYNTHETIC_AUTH_FIXTURE_NOT_LIVE_AUTHORIZATION'
ACTIONS = ('CONTINUE', 'REPLAN', 'EPR')
ORDER = ('CONTINUE', 'EPR', 'REPLAN')
PARENT_LIMITS = dict(model_requests=19, joint_tokens=118432, tool_attempts=20, agent_steps=26, wall_seconds=900)
PREFLIGHT_LIMITS = dict(ssh=2, get=1, full_preparations=1, weight_bytes=16381550382)


@dataclass(frozen=True)
class GateProtocol:
    stage: str
    base: str
    manifest: str
    acceptance: str
    grant_schema: str
    namespace: str
    approval_prefix: str
    acceptance_status: str


C4 = GateProtocol('P2-D10-C4', BASE, MANIFEST, ACCEPTANCE, 'p2_d10c_single_task_grant_v1',
                  'd10c4', 'USER_CONFIRMED_P2_D10C4_', 'D10C4_OFFLINE_ADMISSION_PASS_AWAITING_USER_APPROVAL')
C6 = GateProtocol('P2-D10-C6', '14247836f17d46bdaf0fe6b4f38c84d90ce1ddc4',
    'docs/phase2/audits/p2_d10c6_single_task_manifest_v1.json',
    'docs/phase2/audits/p2_d10c6_live_admission_acceptance_v1.json',
    'p2_d10c6_single_task_grant_v1', 'd10c6', 'USER_CONFIRMED_P2_D10C6_',
    'C6_OFFLINE_ADMISSION_PASS_AWAITING_USER_APPROVAL')
C6_REMOTE = GateProtocol('P2-D10-C6-REMOTE-R1','568baffd3678ad960743d0dfc4e9fbfea1ddda81',
    'docs/phase2/audits/p2_d10c6_remote_r1_tty_manifest_v1.json',
    'docs/phase2/audits/p2_d10c6_remote_r1_tty_acceptance_v1.json',
    'p2_d10c6_remote_r1_grant_v1','d10c6_remote_r1','USER_CONFIRMED_P2_D10C6_REMOTE_R1_',
    'C6_REMOTE_R1_READY_AWAITING_ACTUAL_TERMINAL_CONFIRMATION')


C7 = GateProtocol('P2-D10-C7','6f27d3492ed0c63d3e7fc4b3324f930bb1c5cd54',
    'docs/phase2/audits/p2_d10c7_manifest_v1.json',
    'docs/phase2/audits/p2_d10c7_acceptance_v1.json',
    'p2_d10c7_grant_v1','d10c7','USER_CONFIRMED_P2_D10C7_',
    'C7_OFFLINE_PASS_AWAITING_ACTUAL_TERMINAL_CONFIRMATION')


C8 = GateProtocol('P2-D10-C8','751bcfc758928887c6b9bf6d4d2217ea00a13d7a',
    'docs/phase2/audits/p2_d10c8_manifest_v1.json',
    'docs/phase2/audits/p2_d10c8_acceptance_v1.json',
    'p2_d10c8_grant_v1','d10c8','P2_D10C8_SCOPED_',
    'C8_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


C9 = GateProtocol('P2-D10-C9','234dcce6d1115078096bae836da4df1818e12bed',
    'docs/phase2/audits/p2_d10c9_manifest_v1.json',
    'docs/phase2/audits/p2_d10c9_acceptance_v1.json',
    'p2_d10c9_grant_v1','d10c9','P2_D10C9_SCOPED_',
    'C9_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


C10 = GateProtocol('P2-D10-C10','30fc56f8fb57825ddee0b0e643aee49c3dfdfc08',
    'docs/phase2/audits/p2_d10c10_manifest_v1.json',
    'docs/phase2/audits/p2_d10c10_acceptance_v1.json',
    'p2_d10c10_grant_v1','d10c10','P2_D10C10_SCOPED_',
    'C10_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


D11 = GateProtocol('P2-D11','344db3fa3141af579bc274353dbd42f6aa46d182',
    'docs/phase2/audits/p2_d11_manifest_v1.json',
    'docs/phase2/audits/p2_d11_acceptance_v1.json',
    'p2_d11_grant_v1','d11','P2_D11_SCOPED_',
    'D11_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


D11B = GateProtocol('P2-D11-B','14a2b67972477fb43f52f9773f4766100ec414ff',
    'docs/phase2/audits/p2_d11b_manifest_v1.json',
    'docs/phase2/audits/p2_d11b_acceptance_v1.json',
    'p2_d11b_grant_v1','d11b','P2_D11B_SCOPED_',
    'D11B_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


D12 = GateProtocol('P2-D12','d48ec0cf26b68206dad649ab6b3d905c01bbac52',
    'runs/phase2_p2_d12_offline/registration/manifest_v1.json',
    'runs/phase2_p2_d12_offline/registration/acceptance_v1.json',
    'p2_d12_grant_v1','d12','P2_D12_SCOPED_',
    'D12_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


D12R1 = GateProtocol('P2-D12-R1','47fc251945834ea8dc656a586fdcd22b45c4f805',
    'runs/phase2_p2_d12r1_offline/registration/manifest_v1.json',
    'runs/phase2_p2_d12r1_offline/registration/acceptance_v1.json',
    'p2_d12r1_grant_v1','d12r1','P2_D12R1_SCOPED_',
    'D12R1_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


D13 = GateProtocol('P2-D13','552b1c8d00506402291bd22c38728e72d4996857',
    'runs/phase2_p2_d13_offline/registration/manifest_v1.json',
    'runs/phase2_p2_d13_offline/registration/acceptance_v1.json',
    'p2_d13_grant_v1','d13','P2_D13_SCOPED_',
    'D13_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')
D13B = GateProtocol('P2-D13-B','c541d2f8397c651bacf40019d65bd06afb38e4c1',
    'runs/phase2_p2_d13b_offline/registration/manifest_v1.json',
    'runs/phase2_p2_d13b_offline/registration/acceptance_v1.json',
    'p2_d13b_grant_v1','d13b','P2_D13B_SCOPED_',
    'D13B_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')
D13C = GateProtocol('P2-D13-C','7b8607d9b368a7f098fec4e6a69a1bb36b78b764',
    'runs/phase2_p2_d13c_offline/registration/manifest_v1.json',
    'runs/phase2_p2_d13c_offline/registration/acceptance_v1.json',
    'p2_d13c_grant_v1','d13c','P2_D13C_SCOPED_',
    'D13C_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')
D13CR1 = GateProtocol('P2-D13-C-R1','0ca413c856a2076208de0aa5c149ee9ed6a830fd',
    'runs/phase2_p2_d13cr1_offline/registration/manifest_v1.json',
    'runs/phase2_p2_d13cr1_offline/registration/acceptance_v1.json',
    'p2_d13cr1_grant_v1','d13cr1','P2_D13CR1_SCOPED_',
    'D13CR1_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')
D13CR2 = GateProtocol('P2-D13-C-R2','0488897b875ebb816881d93b260f33593c5bb277',
    'runs/phase2_p2_d13cr2_offline/registration/manifest_v1.json',
    'runs/phase2_p2_d13cr2_offline/registration/acceptance_v1.json',
    'p2_d13cr2_grant_v1','d13cr2','P2_D13CR2_SCOPED_',
    'D13CR2_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


D14 = GateProtocol('P2-D14','e962a161b2cb6d13b3adbfb6d571ba45cf3d09f3',
    'runs/phase2_p2_d14_offline/registration/manifest_v1.json',
    'runs/phase2_p2_d14_offline/registration/acceptance_v1.json',
    'p2_d14_grant_v1','d14','P2_D14_SCOPED_',
    'D14_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


D15 = GateProtocol('P2-D15','908d090cf0ca86c5512f611d1dc8f4f2b904b3d3',
    'runs/phase2_p2_d15_offline/registration/manifest_v1.json',
    'runs/phase2_p2_d15_offline/registration/acceptance_v1.json',
    'p2_d15_grant_v1','d15','P2_D15_SCOPED_',
    'D15_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


D17 = GateProtocol('P2-D17','02f2c5b8fefd995d87754d51d1b6178719deafc0',
    'runs/phase2_p2_d17_offline/registration/manifest_v1.json',
    'runs/phase2_p2_d17_offline/registration/acceptance_v1.json',
    'p2_d17_grant_v1','d17','P2_D17_SCOPED_',
    'D17_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


D18 = GateProtocol('P2-D18','d3d503fc6f3d9fdba687be24b85e21e931cae2c2',
    'runs/phase2_p2_d18_offline/registration/manifest_v1.json',
    'runs/phase2_p2_d18_offline/registration/acceptance_v1.json',
    'p2_d18_grant_v1','d18','P2_D18_SCOPED_',
    'D18_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


D19 = GateProtocol('P2-D19','187cd76a82085c65dff9235b143dad1555d62daf',
    'runs/phase2_p2_d19_offline/registration/manifest_v1.json',
    'runs/phase2_p2_d19_offline/registration/acceptance_v1.json',
    'p2_d19_grant_v1','d19','P2_D19_SCOPED_',
    'D19_OFFLINE_PASS_REQUIRES_INFRASTRUCTURE_SCOPE')


def epr_phase(protocol, name):
    return name == 'EPR' or (protocol is D19 and name in ('EPR_D', 'EPR_E'))


def order_for(protocol, manifest):
    if protocol is D19:
        from .d19_roster import MECHANISM
        from .d19_tasks import schedule
        require(type(manifest['slot']) is int and 1<=manifest['slot']<=24,'d19_slot')
        row = schedule()[manifest['slot']-1]
        expected = ORDER if row.arms=='ABC' else MECHANISM
        require(manifest['cohort']==row.arms and tuple(manifest['execution_order'])==expected,
                'd19_phase_schedule')
        return expected
    return ORDER


def d12_protocol(protocol) -> bool:
    return protocol is D12 or protocol is D12R1


def d13_protocol(protocol) -> bool:
    return protocol is D13 or protocol is D13B or protocol in (D13C, D13CR1, D13CR2)


def timed_pilot(protocol) -> bool:
    return protocol is D12R1 or d13_protocol(protocol) or protocol in (D14, D15, D17, D18, D19)


def stress_protocol(protocol) -> bool:
    return d12_protocol(protocol) or d13_protocol(protocol) or protocol in (D14, D15, D17, D18, D19)


def pilot_protocol(protocol):
    return protocol is D11 or protocol is D11B or stress_protocol(protocol)


def chain_protocol(protocol):
    return protocol is C9 or protocol is C10 or pilot_protocol(protocol)


def scoped_inference_protocol(protocol):
    return protocol is C8 or chain_protocol(protocol)


def self_hosted_inference_policy() -> dict:
    """Standing inference consent grants no infrastructure or execution capability."""
    return dict(scope='existing_project_self_hosted_inference_only', worker_id='worker-0',
                model_id='Qwen/Qwen3-8B', per_call_confirmation_required=False,
                shared_infrastructure_included=False, automatic_retries=0)


def audited_planner_protocol(protocol):
    return protocol is C7 or scoped_inference_protocol(protocol)


def remote_protocol(protocol):
    return protocol is C6_REMOTE or audited_planner_protocol(protocol)


def c6_protocol(protocol):
    return protocol is C6 or remote_protocol(protocol)


def registered_protocol(protocol):
    require(protocol is C4 or c6_protocol(protocol), 'unregistered_gate_protocol')
    return protocol


def planner_for(protocol):
    """Select the same generator for the proposal, provider and audit."""
    from risk_agent_epr.integration.planner import PlanGenerator
    registered_protocol(protocol)
    if protocol is D19:
        from .d19_wire import planner_class
        return planner_class("EPR","manifest")
    if protocol is D18:
        from risk_agent_epr.integration.d18_planner import D18PlanGenerator
        return D18PlanGenerator
    if protocol is D17:
        from risk_agent_epr.integration.d16_planner import D16PlanGenerator
        return D16PlanGenerator
    if protocol is D11B or stress_protocol(protocol):
        from risk_agent_epr.integration.d11b_planner import D11BPlanGenerator
        return D11BPlanGenerator
    if protocol is C10 or protocol is D11:
        from risk_agent_epr.integration.c10_planner import C10PlanGenerator
        return C10PlanGenerator
    if protocol is C9:
        from risk_agent_epr.integration.c9_planner import C9PlanGenerator
        return C9PlanGenerator
    if protocol is C8:
        from risk_agent_epr.integration.c8_planner import C8PlanGenerator
        return C8PlanGenerator
    if protocol is C7:
        from risk_agent_epr.integration.c7_planner import C7PlanGenerator
        return C7PlanGenerator
    return PlanGenerator


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise LiveAdmissionDenied('D10C4_'+reason)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_native_scope(a) -> None:
    """EPR is legal only in the new exact scope, never in old B1/B2 grants."""
    require(a.worker_id == 'worker-0' and a.model_id == 'Qwen/Qwen3-8B', 'native_worker_model')
    if a.approval_scope == 'GATE_D10C_SINGLE_TASK':
        if a.permitted_actions == ('EPR',):
            require((a.approved_by == ROLE or a.approved_by.startswith(D19.approval_prefix))
                and a.maximum_branch_count == 3 and a.maximum_model_requests == 9
                and a.maximum_network_requests == 10 and a.maximum_prompt_tokens == 82944
                and a.maximum_completion_tokens == 9216 and a.maximum_wall_time == 15450
                and a.maximum_compute_or_cost_budget == 15450
                and 0 < (_date(a.expires_at)-_date(a.issued_at)).total_seconds() <= 18000,
                'native_d19_mechanism_caps')
            return
        require(a.permitted_actions == ACTIONS and a.maximum_branch_count == 3
            and a.maximum_model_requests == 19 and a.maximum_network_requests == 20
            and a.maximum_prompt_tokens == 118432 and a.maximum_completion_tokens == 19456
            and a.maximum_wall_time == 15450 and a.maximum_compute_or_cost_budget == 15450,
            'native_parent_caps')
    else:
        require(len(a.permitted_actions) == 1 and a.permitted_actions[0] in ACTIONS
            and a.maximum_branch_count == 1 and 1 <= a.maximum_model_requests <= 9
            and a.maximum_network_requests == a.maximum_model_requests
            and 0 < a.maximum_prompt_tokens <= 50000
            and 0 < a.maximum_completion_tokens <= a.maximum_model_requests*1024
            and 0 < a.maximum_wall_time <= 300 and 0 < a.maximum_compute_or_cost_budget <= 300,
            'native_phase_caps')
    require(0 < (_date(a.expires_at)-_date(a.issued_at)).total_seconds() <= 18000, 'native_expiry')


def bindings(manifest: dict, manifest_sha: str, head: str, settings, *, protocol=C4) -> dict:
    registered_protocol(protocol)
    t = manifest['task']; ident = configuration_identity(settings, 'worker-0')
    require(manifest['status'] == 'PROPOSED_NOT_APPROVED_NOT_EXECUTABLE'
        and manifest['approval_received'] is False and manifest['research_dataset_eligible'] is False,
        'proposal_not_permission')
    order = order_for(protocol,manifest)
    actions,limits = ACTIONS,PARENT_LIMITS
    if protocol is D19 and manifest['cohort']=='CDE':
        from .d19_protocol import PARENT
        actions,limits = ('EPR',),PARENT['CDE']
    require(tuple(manifest['actions']) == actions and manifest['budget']['cohort_maximum'] == limits
        and manifest['budget']['source_subcap'] == SOURCE_LIMITS
        and manifest['budget']['source_plus_each_branch_outer_limits'] == LIMITS, 'budget_or_actions')
    result = dict(schema=protocol.grant_schema, final_head=head,
        code_freeze_commit=manifest['code_freeze_commit'], manifest_sha256=manifest_sha,
        task_id=t['task_id'], task_spec_hash=t['task_spec_hash'], fixture_hash=t['fixture_hash'],
        answer_contract_hash=t['answer_contract_hash'], public_task_view_hash=t['public_task_view_hash'],
        epr_schema_hash=manifest['schema_hash'], candidate_schema_hash=manifest['candidate_schema_base_hash'],
        tool_schema_hash=manifest['tool_schema_hash'], prompt_hashes=manifest['prompt_hashes'],
        verifier_hash=manifest['verifier']['sha256'], model_id=ident['model_id'], worker_id='worker-0',
        generation_config_hash=ident['generation_config_hash'], run_id=manifest['run_id'],
        actions=list(actions), sampling=manifest['checkpoint']['sampling'],
        budget_hash=canonical_hash(manifest['budget']),
        identity_requirements=manifest['identity_requirements'],
        nonce_scope='p2_'+protocol.namespace+':'+manifest['run_id'], research_dataset_eligible=False)
    if c6_protocol(protocol):
        require(manifest['schema_version'] == ('p2_'+protocol.namespace+'_manifest_v1' if remote_protocol(protocol) else 'p2_d10c6_single_task_manifest_v1')
            and manifest['execution_order'] == list(order), 'C6_protocol_or_order')
        result.update(fault_config_hash=t['fault_config_hash'], execution_order=list(order),
                      context_identity_hash=canonical_hash(manifest['context_identity']))
        if remote_protocol(protocol):
            result.update(connection_limits=manifest['connection_limits'],renderer_limits=manifest['renderer_limits'],
                renderer_audit_hash=canonical_hash(manifest['renderer_audit']),
                renderer_spec_sha256=manifest['context_identity']['spec_sha256'],
                renderer_program_sha256=manifest['renderer_program_sha256'])
    if scoped_inference_protocol(protocol):
        policy = self_hosted_inference_policy()
        require(canonical_hash(manifest.get('inference_policy')) == canonical_hash(policy)
                and ident['model_id'] == policy['model_id'], 'C8_inference_scope')
        result['inference_policy'] = policy
    if protocol is D19:
        result.update(d19_cohort=manifest['cohort'],d19_slot=manifest['slot'],
                      d19_protocol_hash=canonical_hash(manifest['epr_request_contract']))
    if timed_pilot(protocol) and 'delegation_sha256' in manifest['entry']:
        result['delegation_sha256'] = manifest['entry']['delegation_sha256']
    return result


def validate_grant(grant: dict, expected: dict, *, now, fixture: bool, protocol=C4) -> dict:
    registered_protocol(protocol)
    extra = {'reference', 'nonce', 'issued_at', 'expires_at', 'evidence_role'}
    require(set(grant) == set(expected) | extra, 'grant_fields')
    require(all(grant[k] == v for k, v in expected.items()), 'grant_scope_mismatch')
    require(type(grant['reference']) is str and grant['reference'].startswith(
        'fixture:' if fixture else protocol.approval_prefix), 'new_reference')
    require(type(grant['nonce']) is str and len(grant['nonce']) >= 24, 'nonce_required')
    from risk_agent.intervention.user_confirmed_admission import MODE
    role = MODE
    if 'delegation_sha256' in expected:
        from .pilot_delegation import MODE as delegated_mode
        require(timed_pilot(protocol), 'delegation_protocol')
        role = delegated_mode
    require(grant['evidence_role'] == (ROLE if fixture else role), 'grant_role')
    require(_date(grant['issued_at']) <= now < _date(grant['expires_at'])
        and 0 < (_date(grant['expires_at'])-_date(grant['issued_at'])).total_seconds() <= 18000, 'grant_expired')
    return dict(grant)


def receipt_scope(grant: dict) -> str:
    return canonical_hash(grant)


def checkpoint_slot(manifest: dict, *, protocol=C4) -> str:
    """Reserved name only, not a claim about a future CP's contents or hashes."""
    registered_protocol(protocol)
    return 'cp_'+hashlib.sha256((manifest['run_id']+':'+manifest['task']['task_id']+':'+protocol.namespace).encode()).hexdigest()[:40]
