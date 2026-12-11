"""C6 eligibility and strict success criteria; raw outcome labels stay unchanged."""
from __future__ import annotations

import json
from pathlib import Path
from risk_agent.agent.agent_state_adapter import canonical_hash


def source_eligibility(directory: Path, prefix: list, pair: dict | None) -> dict:
    path = directory/'fault_events.json'
    events = json.loads(path.read_bytes())
    faults = [e for e in events if e.get('triggered') is True and e.get('fault_type') == 'F2_API_503'
              and e.get('tool_name') == 'read_csv' and e.get('call_index') == 1]
    visible = '503 Service Unavailable' in json.dumps(prefix,ensure_ascii=False)
    eligible = (len(faults) == 1 and visible and pair is not None and
                pair.get('source_prefix_hash') == canonical_hash(prefix))
    return dict(schema='p2_d10c6_source_eligibility_v1',eligible=eligible,
        status='ELIGIBLE_CHECKPOINT' if eligible else 'NO_ELIGIBLE_CHECKPOINT',
        triggered_matching_faults=len(faults),visible_503=visible,
        captured_prefix_hash=canonical_hash(prefix),fault_events_hash=canonical_hash(events),
        checkpoint_binding_hash=canonical_hash(pair),source_executions=1,
        automatic_retries=0,research_dataset_eligible=False)


def strict_verdict(result: dict, *, eligibility: dict, accounting_valid: bool,
                   isolation_valid: bool, cleanup_valid: bool) -> dict:
    branches = result.get('branches',[])
    reasons = []
    if eligibility.get('eligible') is not True:
        reasons.append('NO_ELIGIBLE_CHECKPOINT')
    if [b.get('action') for b in branches] != ['CONTINUE','EPR','REPLAN']:
        reasons.append('branch_order_or_completeness')
    expected_checks = {'result','typed_result','exact_orders','exact_inventory','idempotency_count',
        'idempotency_business_identity','immutable_file:data/a.csv','immutable_file:data/b.csv','exact_files'}
    epr = next((b for b in branches if b.get('action') == 'EPR'),{})
    verifier = epr.get('verifier',{})
    if (epr.get('status') != 'VERIFIED' or epr.get('y') != 1 or verifier.get('passed') is not True or
            set(verifier.get('checks',{})) != expected_checks or
            any(v is not True for v in verifier.get('checks',{}).values())):
        reasons.append('EPR_full_contract_and_9_checks_required')
    budget = epr.get('budget',{})
    if budget.get('steps_verified') is not True or budget.get('final_dispatch_completed') is not True:
        reasons.append('EPR_final_dispatch_and_step_accounting_required')
    if any(type(b.get('y')) is not int or b['y'] not in (0,1) for b in branches) or len(branches) != 3:
        reasons.append('three_valid_original_labels_required')
    for name,ok in dict(accounting=accounting_valid,isolation=isolation_valid,cleanup=cleanup_valid).items():
        if ok is not True:
            reasons.append(name+'_integrity_required')
    return dict(schema='p2_d10c6_gate_verdict_v1',status='PASS' if not reasons else 'BLOCKED',reasons=reasons,
        raw_status=result.get('status'),raw_labels={b.get('action'):b.get('y') for b in branches},
        research_dataset_eligible=False,independent_server_attestation=False)
