"""Thin authorized CP/action scheduling; Agent execution stays in the old engine."""
from __future__ import annotations

from pathlib import Path
import json
import time

import httpx2

from .frozen_batch_admission import BatchApproval, open_batch_user_session
from .live_experiment_launch import branch_summary, paired_outcomes
from .live_gate_authorization import LiveAdmissionDenied
from .live_pilot_admission import require_b1_production_session, run_live_branch
from .live_production_adapter import LiveProductionAdapter
from .model_backed_runner import ModelBackedInterventionRunner, publish_manifest, write_json
from .model_backed_schema import Action


def execute_frozen_batch(*, root: Path, bindings: list, settings, approval: BatchApproval,
                         approval_reference: str, run_id: str, prerequisites,
                         output: Path, _offline_transports: dict | None = None) -> dict:
    """Use fresh receipts supplied by the approved bounded preflight scheduler.

    The exact MockTransport-only injection follows the existing Adapter boundary;
    it is not exposed by the CLI and never produces a live result classification.
    """
    expected_keys = {(r.record['pilot_candidate_id'],a) for r in bindings for a in
        (('CONTINUE','REPLAN','RETRY') if r.record['pilot_candidate_id'] in ('pilot_day4_01','pilot_day4_02','pilot_day4_03') else ('CONTINUE','REPLAN'))}
    if _offline_transports is not None and (set(_offline_transports) != expected_keys
            or any(type(t) is not httpx2.MockTransport for t in _offline_transports.values())
            or len({id(t) for t in _offline_transports.values()}) != 27):
        raise LiveAdmissionDenied('B2_exact_distinct_MockTransport_per_branch_required')
    # Exclusive publication; never write into a previous run even on admission failure.
    output.mkdir(parents=True,exist_ok=False,mode=0o700)
    batch=None
    rows=[]
    skips=[]
    stop=None
    stop_detail=None
    try:
        batch=open_batch_user_session(root=root,bindings=bindings,settings=settings,approval=approval,
            approval_reference=approval_reference,run_id=run_id)
        write_json(output/'batch_approval.json',json.loads(approval.proof))
        runner=ModelBackedInterventionRunner(root=root,output_directory=output/'branches')
        for binding,contract in zip(bindings,batch.document['contracts']):
            candidate=binding.record['pilot_candidate_id']
            if callable(prerequisites):
                from .standing_preflight import StandingPreflight
                if type(prerequisites) is not StandingPreflight or not batch.allows_unknown_engineering:
                    raise LiveAdmissionDenied('standing_preflight_requires_sealed_batch_policy')
                supplied=prerequisites(binding,contract)
            else:
                supplied=prerequisites[candidate]
            session,evidence,server=batch.open_checkpoint(candidate,**supplied)
            current=[]
            for action in contract['actions']:
                require_b1_production_session(session,evidence,server)
                transport=None if _offline_transports is None else _offline_transports[candidate,action]
                started=time.monotonic()
                before=(session.model_requests,session.prompt_tokens,session.completion_tokens)
                adapter=LiveProductionAdapter(root=root,binding=binding,settings=settings,session=session,action=action,
                    server_evidence=evidence,server_verifier=server,transport=transport)
                result=run_live_branch(runner,binding,Action(action),adapter)
                row=branch_summary(result,binding)
                count=session.model_requests-before[0]
                complete=row['usage_complete'] and result.get('production_request_count',0)==count
                row.update(model_requests=session.model_requests-before[0],
                    prompt_tokens=row['prompt_tokens'] if complete else None,
                    completion_tokens=row['completion_tokens'] if complete else None,
                    total_tokens=(row['prompt_tokens']+row['completion_tokens']) if complete else None,
                    usage_complete=complete,
                    authorization_prompt_charge=session.prompt_tokens-before[1],
                    authorization_completion_charge=session.completion_tokens-before[2],
                    sdk_http_automatic_retries=0,six_hashes_match=result.get('six_hashes_match'),
                    cleanup_errors=result['resource_release']['cleanup_errors'],
                    baseline_next_input_hash=result.get('baseline_next_input_hash'),
                    actual_first_model_input_hash=result.get('actual_first_model_input_hash'),
                    intervention_prompt_hash=result.get('intervention_prompt_hash'),action_delta_hash=result.get('action_delta_hash'),
                    transport_mode=adapter.identity()['transport_mode'],
                    wall_latency_seconds=time.monotonic()-started)
                current.append(row)
                rows.append(row)
                if (session.failed or row['status']=='INFRASTRUCTURE_CENSORING' or row['source_unchanged'] is not True
                        or row['client_closed'] is not True or row['six_hashes_match'] is not True or row['cleanup_errors']):
                    raise LiveAdmissionDenied('B2_branch_identity_integrity_budget_infrastructure_or_cleanup_failure')
            batch.finish_checkpoint(session,current)
            if 'RETRY' not in contract['actions']:
                skips.append({'candidate_id':candidate,'checkpoint_id':binding.checkpoint.checkpoint_id,'action':'RETRY',
                    'status':'NOT_APPLICABLE','y':None,'model_requests':0,'tool_calls':0,
                    'reason':'frozen_public_applicability_not_timeout_or_tool_503','actual_first_model_input_hash':None})
    except BaseException as exc:
        stop=type(exc).__name__
        stop_detail=str(exc) if type(exc) is LiveAdmissionDenied else None
        if batch is not None:batch.abort()
    finally:
        if batch is not None:batch.close()
        mock=_offline_transports is not None
        report={'evidence_role':'offline_fixture_not_formal' if mock else 'live_engineering_pilot_not_formal',
            'formal_experiment':False,'research_dataset_eligible':False,
            'status':'ENGINEERING_COMPLETED' if batch and batch.index==12 and stop is None else 'BLOCKED_OR_PARTIAL',
            'run_id':run_id,'approval_reference':approval_reference,'branches':rows,'not_applicable':skips,
            'paired_outcomes':{b.record['pilot_candidate_id']:paired_outcomes([r for r in rows+skips if
                r['candidate_id']==b.record['pilot_candidate_id']]) for b in bindings},
            'stop_reason':stop,'stop_detail':stop_detail,'batch':batch.receipt() if batch else None,
            'B2_executed':not mock and bool(rows),'real_model_requests':0 if mock else sum(r['model_requests'] for r in rows),
            'mock_model_requests':sum(r['model_requests'] for r in rows) if mock else 0,
            'automatic_retries':0,'worker_failover':False}
        write_json(output/'batch_results.json',report)
        publish_manifest(output)
    return report
