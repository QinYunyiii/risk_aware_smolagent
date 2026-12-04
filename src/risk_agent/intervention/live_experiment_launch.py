"""Thin launch orchestration around existing B0 and paired intervention engine."""
from __future__ import annotations

from datetime import datetime,timezone
import hashlib,json,time
from pathlib import Path

from .live_gate_authorization import LiveAdmissionDenied
from .trusted_operator_verifier import decode_signed_approval
from .b0_operator_admission import open_b0_operator_session
from .live_pilot_admission import open_b1_operator_session,run_live_branch
from .live_preflight import models_preflight,admission_expectations
from .live_production_adapter import LiveProductionAdapter
from .server_identity_attestation import decode_server_evidence,TrustedServerIdentityVerifier
from .model_backed_runner import ModelBackedInterventionRunner,write_json,publish_manifest
from .model_backed_schema import Action


def paired_outcomes(rows:list[dict])->dict:
    by={r['action']:r for r in rows};c=by.get('CONTINUE',{})
    result={}
    excluded={'NOT_APPLICABLE','SAFETY_VETO','INFRASTRUCTURE_CENSORING'}
    for action in ('REPLAN','RETRY'):
        r=by.get(action,{})
        if not c or not r or c.get('status') in excluded or r.get('status') in excluded or c.get('y') not in (0,1) or r.get('y') not in (0,1):
            result[action]='UNAVAILABLE_NA_VETO_CENSORING_OR_NOT_EXECUTED'
        else:result[action]={(0,1):'RESCUE',(1,0):'HARM',(1,1):'BOTH_SUCCESS',(0,0):'BOTH_FAILURE'}[c['y'],r['y']]
    return result


def execute_b0(*,root:Path,binding,settings,approval:bytes,output:Path,approval_reference:str,
               approval_mode:str='operator')->dict:
    if not approval_reference.strip():raise LiveAdmissionDenied('explicit_B0_user_approval_reference_required')
    envelope=decode_signed_approval(approval)
    if approval_mode=='user-confirmed':
        from .b0_operator_admission import open_b0_user_session
        session=open_b0_user_session(root=root,binding=binding,settings=settings,envelope=envelope,approval_reference=approval_reference)
    elif approval_mode=='operator':
        session=open_b0_operator_session(root=root,binding=binding,settings=settings,envelope=envelope)
    else:raise LiveAdmissionDenied('unknown_approval_mode')
    expected=admission_expectations(root,binding,settings)
    try:
        result=models_preflight(session,settings,root=root,binding=binding)
        session.close()
        receipt={'evidence_role':'live_b0_preflight','status':'PASS','repository_commit':expected['repository_commit'],
            'pilot_manifest_sha256':expected['pilot_manifest_sha256'],'endpoint':expected['endpoint'],'worker_id':expected['worker_id'],
            'completed_at':datetime.now(timezone.utc).isoformat(),'approval_reference':approval_reference,
            'approval_mode':approval_mode,'independent_signature_required':approval_mode=='operator',
            'approval_sha256':hashlib.sha256(approval).hexdigest(),'result':result,'session':session.receipt()}
        write_json(output/'b0_live_preflight.json',receipt);return receipt
    except BaseException as exc:
        session.abort();write_json(output/'b0_live_preflight.json',{'status':'BLOCKED','evidence_role':'live_b0_preflight',
            'error_type':type(exc).__name__,'session':session.receipt(),'approval_reference':approval_reference})
        raise
    finally:session.close();publish_manifest(output)


def branch_summary(result:dict,binding)->dict:
    d=Path(result['directory']);tools=d/'tools.jsonl'
    logs=[json.loads(line) for line in tools.read_text().splitlines()] if tools.exists() else []
    # Retry identity is observable from the retained controller receipt. For other
    # branches, use the actual last source runtime ToolHistoryEntry.
    history=json.loads((binding.checkpoint.checkpoint_path/'runtime/tool_history.json').read_text())
    target=history[-1] if history else None
    repeated=[r for r in logs if target and r.get('tool_name')==target['tool_name'] and r.get('tool_arguments')==target['tool_arguments']]
    if any(r.get('tool_invocation_origin') not in ('controller_retry','model_agent') for r in logs):
        raise LiveAdmissionDenied('tool_invocation_origin_audit_missing')
    controller=sum(r.get('tool_invocation_origin')=='controller_retry' for r in logs)
    failed=bool(target and target.get('error_type'));agent_retries=0
    for r in repeated:
        if failed and r.get('tool_invocation_origin')=='model_agent':agent_retries+=1
        failed=r.get('error_type') is not None
    if controller!=(result.get('retry') or {}).get('controller_attempts',0):raise LiveAdmissionDenied('controller_retry_audit_mismatch')
    requests=d/'model_requests.json';items=json.loads(requests.read_text()) if requests.exists() else []
    usage_complete=all(r.get('prompt_tokens') is not None and r.get('completion_tokens') is not None for r in items)
    return {'candidate_id':binding.record['pilot_candidate_id'],'checkpoint_id':binding.checkpoint.checkpoint_id,
        'action':result['action'],'source_state_hash':result.get('initial_hashes',{}).get('combined_state_hash'),
        'model_id':result.get('production_identity',{}).get('model_id'),'model_version':binding.record['model_version'],
        'vllm_runtime_version':result.get('production_identity',{}).get('vllm_runtime_version'),
        'vllm_runtime_version_status':result.get('production_identity',{}).get('vllm_runtime_version_status'),
        'environment_limitations':result.get('production_identity',{}).get('environment_limitations',[]),
        'worker_id':binding.record['worker_id'],'status':result['status'],'termination':result['termination'],
        'verifier_outcome':result.get('outcome'),'y':result['y'],'model_requests':result.get('real_network_requests',0),
        'prompt_tokens':sum(r.get('prompt_tokens') or 0 for r in items) if usage_complete else None,
        'completion_tokens':sum(r.get('completion_tokens') or 0 for r in items) if usage_complete else None,'usage_complete':usage_complete,
        'tool_calls':len(logs),'controller_retry_count':controller,'agent_initiated_retry_count':agent_retries,
        'agent_initiated_repeat_count':sum(r.get('tool_invocation_origin')=='model_agent' for r in repeated),
        'retry_count_rule':'same tool and arguments, model origin, most recent matching operation failed; successful read-back is not a retry',
        'latency_seconds':sum(r.get('request_latency',0) for r in json.loads((d/'production_wire_audit.json').read_text())) if (d/'production_wire_audit.json').exists() else 0,
        'safety_veto':result['status']=='SAFETY_VETO','infrastructure_censoring':result['status']=='INFRASTRUCTURE_CENSORING',
        'source_unchanged':result.get('source_unchanged'),'client_closed':result.get('client_closed'),
        'request_response_audit_hash':hashlib.sha256((d/'production_wire_audit.json').read_bytes()).hexdigest() if (d/'production_wire_audit.json').exists() else None,
        'branch_lineage':result.get('source_lineage'),'directory':str(d)}


def execute_b1(*,root:Path,binding,settings,approval:bytes,b0_attestation:bytes,server_attestation:bytes,
               output:Path,approval_reference:str,approval_mode:str='operator')->dict:
    if not approval_reference.strip():raise LiveAdmissionDenied('explicit_B1_user_approval_reference_required')
    envelope=decode_signed_approval(approval)
    if approval_mode=='user-confirmed':
        from .live_pilot_admission import open_b1_user_session
        from .user_confirmed_admission import decode_user_server_evidence,UserReviewedSSHIdentityVerifier
        session=open_b1_user_session(root=root,binding=binding,settings=settings,envelope=envelope,
            approval_reference=approval_reference,b0_receipt=b0_attestation,server_evidence=server_attestation)
        evidence=decode_user_server_evidence(server_attestation)
        server=UserReviewedSSHIdentityVerifier(root,settings,binding.record['worker_id'])
    elif approval_mode=='operator':
        session=open_b1_operator_session(root=root,binding=binding,settings=settings,envelope=envelope,
                                        b0_attestation=b0_attestation,server_attestation=server_attestation)
        evidence=decode_server_evidence(server_attestation);server=TrustedServerIdentityVerifier(root,settings,binding.record['worker_id'])
    else:raise LiveAdmissionDenied('unknown_approval_mode')
    rows=[];stop=None;execution_mode=None
    try:
        runner=ModelBackedInterventionRunner(root=root,output_directory=output/'branches')
        for action in (Action.CONTINUE,Action.REPLAN,Action.RETRY):
            started=time.monotonic();started_at=datetime.now(timezone.utc).isoformat()
            adapter=LiveProductionAdapter(root=root,binding=binding,settings=settings,session=session,action=action,
                                           server_evidence=evidence,server_verifier=server)
            execution_mode=adapter.identity()['transport_mode']
            result=run_live_branch(runner,binding,action,adapter);summary=branch_summary(result,binding)
            summary.update(started_at=started_at,ended_at=datetime.now(timezone.utc).isoformat(),wall_latency_seconds=time.monotonic()-started)
            rows.append(summary)
            if (session.failed or result['status']=='INFRASTRUCTURE_CENSORING' or not result.get('source_unchanged')
                    or result['resource_release']['cleanup_errors'] or not result.get('six_hashes_match')):
                stop='INFRASTRUCTURE_IDENTITY_AUTHORIZATION_BUDGET_AUDIT_OR_CLEANUP';break
    except BaseException as exc:
        session.abort();stop=type(exc).__name__
        raise
    finally:
        session.close()
        report={'evidence_role':'live_engineering_pilot_not_formal' if execution_mode=='LiveHTTPTransport' else 'offline_or_admission_failure_not_formal','formal_experiment':False,'research_dataset_eligible':False,
            'status':'ENGINEERING_COMPLETED' if len(rows)==3 and stop is None else 'BLOCKED_OR_PARTIAL',
            'approval_reference':approval_reference,'branches':rows,'paired_outcomes':paired_outcomes(rows),
            'approval_mode':approval_mode,'independent_signature_required':approval_mode=='operator',
            'environment_limitations':sorted({limit for row in rows for limit in row.get('environment_limitations',[])}),
            'stop_reason':stop,'session':session.receipt(),'B2_authorized':False,'statistical_significance_claim':False}
        write_json(output/'b1_live_pilot_results.json',report)
        if len(rows)==3 and stop is None and execution_mode=='LiveHTTPTransport':
            write_json(output/'b2_execution_plan.json',{'status':'PROPOSED_NOT_APPROVED','candidate_manifest':'docs/phase2/audits/p2_d5_day4_pilot_manifest_v1.json',
                'continue':12,'replan':12,'retry':3,'retry_not_applicable':9,'maximum_applicable_branches':27,'execute':False})
        publish_manifest(output)
    return report
