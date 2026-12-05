#!/usr/bin/env python3
"""Approved finite experiment entry; default plan mode never opens a socket.

Live mode consumes the user's standing preflight grant exactly once. It delegates
all 27 branches to the existing production batch admission and Agent engine.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import traceback


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('plan', 'live-b2'), default='plan')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--approval-reference')
    args = parser.parse_args()
    from risk_agent.intervention.standing_authorization import (
        REFERENCE, RETRY_REFERENCE, cumulative_ceilings, load_standing_grant, approved_batch_ceilings)
    if args.mode == 'live-b2' and args.approval_reference not in (REFERENCE,RETRY_REFERENCE):
        parser.error('The explicit standing user approval reference is required')
    os.umask(0o077)
    root = Path(__file__).resolve().parents[1]
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    from risk_agent.intervention.model_backed_runner import write_json, publish_manifest
    from risk_agent.intervention.train_task_binding import load_pilot_bindings
    from risk_agent.intervention.frozen_batch_admission import frozen_batch_contracts, make_batch_approval
    from risk_agent.agent.worker_router import RemoteModelSettings
    settings = RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
    bindings = load_pilot_bindings(root, output/'private_bindings')
    contracts, caps = frozen_batch_contracts(root, bindings, settings)
    reference = args.approval_reference or REFERENCE
    grant = load_standing_grant(root, approval_reference=reference)
    caps = approved_batch_ceilings(root,reference,caps)
    budget = ({'b2_only':caps,'source_expansion_authorized':False} if reference == RETRY_REFERENCE
        else cumulative_ceilings(root,approval_reference=reference))
    write_json(output/'user_authorization_record.json',grant)
    write_json(output/'plan.json', {'budget': budget,
        'b2_limits':caps, 'contracts':contracts, 'executed':False, 'research_dataset_eligible':False,
        'source_expansion_status':'REQUIRES_SAVED_CASE_PRODUCER_ACCEPTANCE',
        'approval_mode':'trusted_local_user_confirmation_not_independent_signature'})
    if args.mode == 'plan':
        publish_manifest(output)
        print(json.dumps({'status':'PLAN_ONLY','real_requests':0,'output':str(output)}))
        return 0
    from risk_agent.intervention.standing_preflight import StandingPreflight
    from risk_agent.intervention.frozen_batch_launch import execute_frozen_batch
    from risk_agent.intervention.live_preflight import require_clean_worktree
    require_clean_worktree(root)
    try:
        preflight = StandingPreflight(root=root, output=output/'preflight', settings=settings,
            bindings=bindings, approval_reference=args.approval_reference)
        for worker in ('worker-0','worker-1'):
            print(json.dumps({'stage':'read_only_preflight','worker_id':worker}), flush=True)
            preflight.ensure(worker)
        approval = make_batch_approval(root=root, bindings=bindings, settings=settings,
            approval_reference=args.approval_reference, run_id=output.name, limits=caps,
            confirm_b2=True, allow_unknown_engineering=True)
        report = execute_frozen_batch(root=root, bindings=bindings, settings=settings, approval=approval,
            approval_reference=args.approval_reference, run_id=output.name,
            prerequisites=preflight, output=output/'b2')
        if report['status'] != 'ENGINEERING_COMPLETED':
            preflight.quota.stop()
        write_json(output/'state.json', {'status':report['status'], 'stage':'b2',
            'real_model_requests':report['real_model_requests'], 'research_dataset_eligible':False})
        return 0 if report['status'] == 'ENGINEERING_COMPLETED' else 2
    except BaseException as exc:
        # Redact even unexpected exception messages before private persistence.
        chain = traceback.format_exc()
        secret = settings.resolve_api_key()
        if secret: chain = chain.replace(secret, '[REDACTED]')
        write_json(output/'stop.json', {'status':'BLOCKED_NO_AUTOMATIC_RETRY', 'stage':'preflight_or_b2',
            'error_type':type(exc).__name__, 'exception_chain':chain,
            'research_dataset_eligible':False, 'automatic_retries':0})
        print(json.dumps({'status':'BLOCKED_NO_AUTOMATIC_RETRY','error_type':type(exc).__name__}),flush=True)
        return 2
    finally:
        publish_manifest(output)


if __name__ == '__main__':
    raise SystemExit(main())
