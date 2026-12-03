#!/usr/bin/env python3
"""Single launch entry. Default plan is offline; B0 and B1 require separate signatures and user confirmation."""
import argparse,json,os
from pathlib import Path


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--mode',choices=['plan','verify-b0','prepare-server-attestation','prepare-b0-attestation','b0','b1'],default='plan')
    p.add_argument('--output',type=Path,required=True);p.add_argument('--approval',type=Path)
    p.add_argument('--b0-attestation',type=Path);p.add_argument('--server-attestation',type=Path)
    p.add_argument('--raw-metadata',type=Path);p.add_argument('--b0-receipt',type=Path)
    p.add_argument('--user-approval-reference');p.add_argument('--confirm-b0',action='store_true');p.add_argument('--confirm-b1',action='store_true')
    args=p.parse_args();root=Path(__file__).resolve().parents[1]
    if args.mode=='b0' and (not args.confirm_b0 or not args.user_approval_reference):p.error('Separate explicit B0 user approval required')
    if args.mode=='b1' and (not args.confirm_b1 or not args.user_approval_reference):p.error('Separate explicit B1 user approval and budget required')
    from risk_agent.agent.worker_router import RemoteModelSettings
    from risk_agent.intervention.train_task_binding import load_pilot_bindings
    from risk_agent.intervention.live_preflight import build_b1_plan
    from risk_agent.intervention.model_backed_runner import write_json
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=False,mode=0o700)
    try:
        bindings=load_pilot_bindings(root,out/'private_task_bindings');binding=bindings[0]
        settings=RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
        if args.mode=='plan':
            from risk_agent.intervention.operator_trust_store import load_operator_policy
            from risk_agent.intervention.live_preflight import git_head,tls_metadata
            try:load_operator_policy();trust='CONFIGURED'
            except Exception:trust='BLOCKED_BY_OPERATOR_TRUST_ANCHOR'
            tls,_=tls_metadata(settings)
            result={'mode':'OFFLINE_PLAN','repository_commit':git_head(root),'real_requests':0,'trust':trust,'local_TLS':tls,
                'B0_approved':False,'B1_approved':False,'plan':build_b1_plan(root,bindings,settings),
                'minimum_single_request_prompt_reservation':8192,'minimum_single_request_completion_reservation':1024,
                'minimum_single_request_joint_reservation':9216,'conservative_reservation_censoring_must_not_be_y0':True}
            write_json(out/'launch_plan.json',result)
            from risk_agent.intervention.trusted_operator_verifier import DOMAIN,DOMAIN_B1
            template=json.loads((root/'docs/phase2/audits/p2_d5_day4_3_b0_operator_request_v1.json').read_text())['authorization_payload_draft']
            template['repository_commit']=result['repository_commit']
            write_json(out/'b0_unsigned_request.json',{'approved':False,'domain_separation':DOMAIN,'authorization_payload_draft':template})
            b1={**template,'approval_scope':'GATE_B1_SINGLE_CHECKPOINT','permitted_actions':['CONTINUE','REPLAN','RETRY'],
                'maximum_branch_count':3,'maximum_model_requests':27,'maximum_network_requests':27,'maximum_prompt_tokens':144849,
                'maximum_completion_tokens':27648,'maximum_wall_time':result['plan']['combined_upper_bounds']['wall_seconds_sequential'],
                'maximum_compute_or_cost_budget':result['plan']['combined_upper_bounds']['provider_wall_seconds']}
            write_json(out/'b1_unsigned_request.json',{'approved':False,'domain_separation':DOMAIN_B1,'authorization_payload_draft':b1,
                'b1_prerequisites':{'b0_receipt_sha256':None,'server_attestation_sha256':None,'maximum_total_tokens':144849}})
        elif args.mode in ('prepare-server-attestation','prepare-b0-attestation'):
            from risk_agent.intervention.server_identity_attestation import (attestation_document,validate_metadata,SERVER_DOMAIN,B0_RECEIPT_DOMAIN)
            from risk_agent.intervention.live_preflight import configuration_identity
            from risk_agent.intervention.trusted_operator_verifier import canonical_bytes
            from datetime import datetime,timedelta
            import hashlib
            if args.mode=='prepare-server-attestation':
                if args.raw_metadata is None:p.error('--raw-metadata required')
                m=json.loads(args.raw_metadata.read_text());validate_metadata(m,root)
                e={'identity':configuration_identity(settings,binding.record['worker_id']),'ca_sha256':m['ca_sha256'],
                    'peer_certificate_sha256':m['peer_certificate_sha256'],'model_weights_sha256':hashlib.sha256(canonical_bytes(m['weights'])).hexdigest(),
                    'worker_process_identity_sha256':m['worker_process_identity_sha256'],'context_window':8192,'observed_at':m['observed_at'],
                    'expires_at':(datetime.fromisoformat(m['observed_at'])+timedelta(seconds=3600)).isoformat(),
                    'evidence_source':'Independent Operator reviewed one dedicated-key strict-known-hosts SSH audit; raw SHA256='+hashlib.sha256(args.raw_metadata.read_bytes()).hexdigest()}
                payload={'evidence':e,'metadata':m};domain=SERVER_DOMAIN
            else:
                if args.b0_receipt is None:p.error('--b0-receipt required')
                receipt=json.loads(args.b0_receipt.read_text())
                if receipt.get('evidence_role')!='live_b0_preflight' or receipt.get('status')!='PASS':raise ValueError('Actual successful B0 receipt required')
                payload={'receipt':receipt,'observed_at':receipt['completed_at'],
                    'expires_at':(datetime.fromisoformat(receipt['completed_at'])+timedelta(seconds=3600)).isoformat()};domain=B0_RECEIPT_DOMAIN
            result={'status':'UNSIGNED_OPERATOR_REVIEW_REQUIRED','approved':False,'document_draft':attestation_document(payload,domain,None,None)}
            write_json(out/'unsigned_attestation.json',result)
        elif args.mode=='verify-b0':
            from risk_agent.intervention.trusted_operator_verifier import TrustedOperatorApprovalVerifier,decode_signed_approval
            verifier=TrustedOperatorApprovalVerifier.from_operator_config(root=root,binding=binding,settings=settings)
            verifier.verify(decode_signed_approval(args.approval.read_bytes()))
            result={'status':'SIGNATURE_VERIFIED_NO_NONCE_CONSUMED','real_requests':0}
            write_json(out/'signature_check.json',result)
        else:
            if args.approval is None:p.error('--approval is required')
            from risk_agent.intervention.live_experiment_launch import execute_b0,execute_b1
            common=dict(root=root,binding=binding,settings=settings,approval=args.approval.read_bytes(),output=out,
                        approval_reference=args.user_approval_reference)
            if args.mode=='b0':result=execute_b0(**common)
            else:
                if args.b0_attestation is None or args.server_attestation is None:p.error('B1 requires independent B0 and server attestations')
                result=execute_b1(**common,b0_attestation=args.b0_attestation.read_bytes(),server_attestation=args.server_attestation.read_bytes())
        print(json.dumps({'mode':args.mode,'status':result.get('status',result.get('mode')),'output':str(out)}));return 0
    except BaseException as exc:
        if isinstance(exc,KeyboardInterrupt):raise
        write_json(out/'admission_failure.json',{'mode':args.mode,'status':'BLOCKED','error_type':type(exc).__name__,
            'request_counts':'See mode-specific retained receipt; do not infer zero after an execution failure'})
        print(json.dumps({'mode':args.mode,'status':'BLOCKED','error_type':type(exc).__name__}));return 2


if __name__=='__main__':raise SystemExit(main())
