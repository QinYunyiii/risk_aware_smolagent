"""Operator-signed existing evidence, not a new model client or connection manager."""
from __future__ import annotations

import ast
import base64
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from .live_gate_authorization import LiveAdmissionDenied, _date
from .operator_trust_store import load_operator_policy, strict_json
from .trusted_operator_verifier import canonical_bytes
from .live_preflight import ServerIdentityEvidence, configuration_identity

SERVER_DOMAIN='risk-agent-worker-identity-attestation-v1'
B0_RECEIPT_DOMAIN='risk-agent-b0-result-attestation-v1'


def attestation_document(payload:dict,domain:str,key_id:str,ledger_id:str)->dict:
    return {'schema_version':1,'signature_algorithm':'Ed25519','domain_separation':domain,
            'key_id':key_id,'ledger_id':ledger_id,'payload':payload}


def verify_attestation(raw:bytes,domain:str,policy=None)->dict:
    policy=load_operator_policy() if policy is None else policy
    policy.revalidate()
    d=strict_json(raw);payload=d.get('payload')
    if type(payload) is not dict:raise LiveAdmissionDenied('attestation_payload_missing')
    expected=attestation_document(payload,domain,policy.key_id,policy.ledger_id)
    if set(d)!=set(expected)|{'signature'} or type(d['schema_version']) is not int or any(d[k]!=v for k,v in expected.items()):
        raise LiveAdmissionDenied('attestation_domain_or_key_mismatch')
    try:
        signature=base64.b64decode(d['signature'],validate=True)
        Ed25519PublicKey.from_public_bytes(policy.public_key).verify(signature,canonical_bytes(expected))
    except Exception:raise LiveAdmissionDenied('attestation_signature_invalid') from None
    return payload


def expected_weights(root:Path)->dict:
    # Reuse the already audited authoritative inventory without importing its CLI.
    tree=ast.parse((root/'scripts/run_p2_d2_real_qwen_gate.py').read_text())
    for node in tree.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='EXPECTED_WEIGHTS' for t in node.targets):
            return ast.literal_eval(node.value)
    raise LiveAdmissionDenied('frozen_weight_inventory_missing')


def validate_metadata(metadata:dict,root:Path,*,allow_unknown_vllm_version:bool=False,
                      worker_id:str='worker-1')->None:
    if worker_id not in ('worker-0','worker-1'):
        raise LiveAdmissionDenied('unregistered_worker_identity')
    if (metadata.get('hostname')!='36f825bcc5da' or metadata.get('uid')!=0
            or metadata.get('worker_id')!=worker_id or metadata.get('port')!={'worker-0':8000,'worker-1':8001}[worker_id]
            or metadata.get('model_id')!='Qwen/Qwen3-8B' or metadata.get('context_window')!=8192
            or metadata.get('weights')!=expected_weights(root)
            or metadata.get('process_alive_before_after') is not True
            or metadata.get('listener_owned_by_process') is not True
            or metadata.get('deployment_ownership_verified') is not True
            or metadata.get('weight_files_predate_process_start') is not True
            or metadata.get('automatic_tool_choice') is not True
            or metadata.get('host')!='127.0.0.1' or metadata.get('tool_call_parser')!='hermes'
            or metadata.get('dtype')!='bfloat16' or not metadata.get('gpu_uuid')
            or not metadata.get('process_start_time') or not metadata.get('vllm_version')):
        raise LiveAdmissionDenied('server_metadata_identity_or_weight_mismatch')
    if metadata['vllm_version']=='UNKNOWN' or metadata.get('vllm_version_status')=='UNKNOWN':
        audit=metadata.get('vllm_version_audit',{})
        if (not allow_unknown_vllm_version or metadata.get('engineering_pilot_only') is not True
                or metadata.get('research_dataset_eligible') is not False
                or metadata['vllm_version']!='UNKNOWN' or metadata.get('vllm_version_status')!='UNKNOWN'
                or audit.get('status')!='UNKNOWN' or audit.get('version')!='UNKNOWN'
                or audit.get('reason') not in ('METADATA_MATCH_COUNT_NOT_ONE','METADATA_NEWER_THAN_PROCESS','METADATA_VERSION_MISSING','METADATA_UNREADABLE')):
            raise LiveAdmissionDenied('unknown_vllm_version_allowed_only_in_explicit_engineering_pilot')
    for k in ('peer_certificate_sha256','ca_sha256','worker_process_identity_sha256'):
        value=metadata.get(k,'')
        if len(value)!=64 or any(c not in '0123456789abcdef' for c in value):raise LiveAdmissionDenied('server_metadata_digest_missing')


class TrustedServerIdentityVerifier:
    def __init__(self,root:Path,settings,worker_id:str)->None:
        self.root=root;self.expected=configuration_identity(settings,worker_id)

    def verify(self,evidence:ServerIdentityEvidence)->bool:
        payload=verify_attestation(evidence.proof,SERVER_DOMAIN)
        if set(payload)!= {'evidence','metadata'} or payload['evidence']!={k:v for k,v in asdict(evidence).items() if k!='proof'}:
            raise LiveAdmissionDenied('server_attestation_payload_mismatch')
        validate_metadata(payload['metadata'],self.root)
        meta=payload['metadata']
        if (evidence.identity!=self.expected or evidence.ca_sha256!=meta['ca_sha256']
                or evidence.peer_certificate_sha256!=meta['peer_certificate_sha256']
                or evidence.worker_process_identity_sha256!=meta['worker_process_identity_sha256']
                or evidence.model_weights_sha256!=hashlib.sha256(canonical_bytes(meta['weights'])).hexdigest()
                or evidence.observed_at!=meta['observed_at']
                or not 0<(_date(evidence.expires_at)-_date(evidence.observed_at)).total_seconds()<=3600):
            raise LiveAdmissionDenied('server_attestation_binding_mismatch')
        return True


def decode_server_evidence(raw:bytes)->ServerIdentityEvidence:
    d=strict_json(raw)
    try:return ServerIdentityEvidence(**d['payload']['evidence'],proof=raw)
    except Exception:raise LiveAdmissionDenied('invalid_server_attestation') from None


def validate_b0_result_attestation(raw:bytes,expected:dict,now:datetime)->dict:
    p=verify_attestation(raw,B0_RECEIPT_DOMAIN)
    if (set(p)!= {'receipt','observed_at','expires_at'} or not _date(p['observed_at'])<=now<_date(p['expires_at'])
            or not 0<(_date(p['expires_at'])-_date(p['observed_at'])).total_seconds()<=3600):
        raise LiveAdmissionDenied('B0_result_attestation_stale')
    receipt=p['receipt']
    validate_b0_receipt(receipt,expected)
    if receipt.get('completed_at')!=p['observed_at']:
        raise LiveAdmissionDenied('B0_result_observation_time_mismatch')
    return receipt


def validate_b0_receipt(receipt:dict,expected:dict)->None:
    """Validate actual B0 result content; caller determines its trust source."""
    result=receipt.get('result',{})
    if (receipt.get('evidence_role')!='live_b0_preflight' or receipt.get('repository_commit')!=expected['repository_commit']
            or receipt.get('endpoint')!=expected['endpoint'] or receipt.get('worker_id')!=expected['worker_id']
            or receipt.get('pilot_manifest_sha256')!=expected['pilot_manifest_sha256']
            or result.get('http_status')!=200 or result.get('TLS_verified') is not True
            or result.get('client_closed') is not True or result.get('models_get_count')!=1
            or result.get('model_generations')!=0 or expected['model_id'] not in result.get('model_ids',[])
            or receipt.get('session',{}).get('failed') is not False
            or receipt.get('session',{}).get('network_requests')!=1
            or any(receipt.get('session',{}).get(k)!=0 for k in ('model_requests','prompt_tokens','completion_tokens'))):
        raise LiveAdmissionDenied('B0_success_receipt_not_trusted_or_incomplete')
