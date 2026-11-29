#!/usr/bin/env python3
"""Offline Day 4 Gate A. No rollout, task generation or real client admission."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();root=Path(__file__).resolve().parents[1];out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=False,mode=0o700)
    blocked=[];reads=[]
    # No dependency may accidentally initiate network or a subprocess.
    def hook(event,values):
        if event in {'socket.connect','socket.getaddrinfo','socket.sendto','socket.bind','subprocess.Popen','os.system'}:
            blocked.append({'event':event,'blocked':True});raise RuntimeError('Offline admission audit forbids network/process execution')
        if event=='open' and isinstance(values[0],(str,bytes)):
            path=Path(values[0]).absolute() if isinstance(values[0],str) else Path(values[0].decode()).absolute()
            if path.is_relative_to(root/'runs') and not path.is_relative_to(out):
                if any(x in str(path) for x in ('phase2_formal_validation/','phase2_formal_validation_aggregate_v1/',
                        'risk_candidates.jsonl','continues.jsonl','train_eligibility_release.json','continue_outcomes.jsonl','verifier_outcomes.jsonl')):
                    blocked.append({'event':'prohibited_label_or_non_train_read','blocked':True});raise RuntimeError('No outcome/eligibility labels may enter Pilot audit')
    sys.addaudithook(hook)
    from risk_agent.agent.agent_state_adapter import canonical_hash
    from risk_agent.intervention.checkpoint_admission_audit import audit_checkpoint,freeze_pilot
    from risk_agent.intervention.model_backed_runner import write_json,publish_manifest
    import yaml
    def checked(path,want):
        raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=want:raise ValueError('Trusted source artifact SHA-256 mismatch')
        reads.append({'path':str(path.relative_to(root)),'sha256':want})
        return raw
    proof_path=root/'runs/phase2_validation_stage_a/validation_stage_a_20261128_32d73e67/train_proof.json'
    proof=json.loads(checked(proof_path,'04c30487e661cd378c3375efd995ae71a6f6a9dc14f287944b1097eb0a350472'))
    proposal_path=root/'configs/formal_intervention_expansion_v1.yaml'
    proposal=yaml.safe_load(checked(proposal_path,'a796a4eb8d7220b4e721b2eccdc3b39d3717c7a03932884b5000563be7b63627'))
    assert not any(proposal['approvals'].values()) and proposal['status']=='PROPOSED_NOT_APPROVED_NOT_EXECUTABLE'
    prompt=proposal['actions']['REPLAN']['intervention_prompt']
    rows=[];states=[];source_proof=[]
    for run in proof['runs']:
        base=Path(run['directory']).resolve()
        if not base.is_relative_to(root/'runs') or 'formal_train' not in base.name:raise ValueError('Not a trusted Train source')
        outer=json.loads(checked(base/run['artifact_manifest'],run['artifact_manifest_sha256']))
        index={entry['path']:entry for entry in outer['files']}
        identity=json.loads(checked(base/'run_manifest.json',index['run_manifest.json']['sha256']))
        if identity.get('offline_fixture') is not False or identity.get('formal_experiment') is not True or identity.get('authorized_split')!='train':raise ValueError('Real formal Train provenance not established')
        cp_bytes=checked(base/'records/checkpoints.jsonl',index['records/checkpoints.jsonl']['sha256'])
        checkpoints=[];previous=None
        for line in cp_bytes.splitlines():
            cp=json.loads(line)
            if cp['split']!='train' or cp['offline_fixture'] is not False or cp['previous_record_sha256']!=previous or canonical_hash({k:v for k,v in cp.items() if k!='record_sha256'})!=cp['record_sha256']:raise ValueError('Checkpoint source chain/provenance mismatch')
            previous=cp['record_sha256'];checkpoints.append(cp)
        # Hash the mixed audit container as bytes, semantically parse ONLY source
        # records. Never deserialize continue/repeat responses or use their labels.
        name='audit/provider_response_audit.jsonl'
        provider_bytes=checked(base/name,index[name]['sha256'])
        providers={}
        for line in provider_bytes.splitlines():
            if not re.search(rb'"phase"\s*:\s*"source"',line):continue
            event=json.loads(line)
            if event.get('phase')!='source':raise ValueError('Ambiguous source record phase')
            providers.setdefault(event['task_id'],[]).append(event)
        for cp in checkpoints:
            source=base/cp['checkpoint_ref']
            # Bind every actual CP byte to the independently pinned outer inventory.
            bound=True
            for file in source.rglob('*'):
                if file.is_file():
                    relative=str(file.relative_to(base));entry=index.get(relative)
                    if entry is None:raise ValueError('Unregistered Checkpoint artifact')
                    checked(file,entry['sha256'])
            tid=cp['task_id'];name=f'tasks/{tid}/source_model_requests.json'
            requests=json.loads(checked(base/name,index[name]['sha256']))
            source_events=providers.get(tid,[])
            genuine=bool(source_events and len(source_events)==len(requests)
                and all(e.get('offline_fixture') is False and e.get('phase')=='source'
                    and e.get('model_id')==cp['model_id'] and e.get('served_model_id')==cp['model_id']
                    and e.get('raw_response_snapshot') is not None
                    and e.get('prompt_tokens') is not None and e.get('completion_tokens') is not None
                    for e in source_events)
                and all(any(e['input_hash']==r['input_hash'] for e in source_events) for r in requests))
            row,state=audit_checkpoint(source=source,output=out/'restores'/cp['checkpoint_id'],
                replan_prompt=prompt,provenance_verified=genuine,source_run_id=run['run_id'],formal_train=True)
            if row.get('six_hashes_verified') and row['initial_hashes']!=cp['hashes']:
                raise ValueError('Restored Checkpoint differs from trusted source chain hashes')
            row['source_ref']=str(source.relative_to(root))
            row['source_provider_records']=len(source_events)
            row['source_provider_request_id_observed']=all(e.get('provider_request_id') is not None for e in source_events)
            row['source_provider_response_id_observed']=all(e.get('provider_response_id') is not None for e in source_events)
            rows.append(row)
            if state:states.append(state)
        source_proof.append({'source_run_id':run['run_id'],'manifest_sha256':run['artifact_manifest_sha256'],
            'checkpoints':len(checkpoints),'source_provider_records_semantically_read':sum(len(p) for p in providers.values()),
            'continue_repeat_provider_records_semantically_read':0})
    # Earlier generations: enumerate manifest metadata separately. Their real-model
    # claims are NOT trusted merely because a path/model_id resembles production.
    legacy=[]
    families=('day02','day05','day08','phase2_b2_day5','phase2_b3_continue_gate','phase2_b4_smoke',
              'phase2_continue_acceptance','phase2_continue_acceptance_v2','phase2_p2_d2_full_gate_1024')
    for family in families:
        for file in sorted((root/'runs'/family).rglob('manifest.json')):
            if 'checkpoints' not in file.parts:continue
            d=json.loads(file.read_text());i=d.get('identity',{})
            legacy.append({'manifest_ref':str(file.relative_to(root)),'manifest_sha256':hashlib.sha256(file.read_bytes()).hexdigest(),
                'checkpoint_id':i.get('checkpoint_id',d.get('checkpoint_id')),'checkpoint_version':d.get('schema_version'),
                'model_id_claim':i.get('model_id'),'source_run_id_claim':i.get('run_id'),
                'eligibility':'INCOMPATIBLE' if d.get('schema_version')!='2.0.0' else 'MISSING_EVIDENCE',
                'rejection_reason':'legacy_environment_only_v1' if d.get('schema_version')!='2.0.0' else 'not_enrolled_in_pinned_real_Train_source_proof; not a claim of false data',
                'source_unchanged':True,'pilot_pool':False})
    summary={'audit_evidence_role':'offline_fixture_not_formal','source_evidence_role':'historical_real_qwen_formal_train',
        'real_train_checkpoint_count':len(rows),'compatible_count':sum(r['eligibility']=='VERIFIED' for r in rows),
        'rows':rows,'legacy_metadata_inventory':legacy,'legacy_claims_not_counted_as_verified_real':len(legacy),
        'source_runs':source_proof,'label_files_semantically_read':0,'validation_test_contents_read':0,
        'model_requests':0,'tool_executions':0,'new_verifier_executions':0,'network_requests':0,'blocked_events':blocked}
    write_json(out/'checkpoint_compatibility.json',summary)
    from dataclasses import asdict
    write_json(out/'public_selection_inputs.json',[asdict(s) for s in states])
    pilot=freeze_pilot(states,rows)
    write_json(out/'pilot_manifest.json',pilot)
    write_json(out/'source_access_receipt.json',{'files_verified':reads,'source_only_semantic_provider_filter':True,
        'labels_used_for_selection':False,'blocked_events':blocked})
    publish_manifest(out)
    print(json.dumps({'verified':summary['compatible_count'],'real_train':len(rows),'pilot_candidates':pilot['candidate_count'],
        'action_counts':pilot['action_applicable_counts'],'legacy_unverified':len(legacy),'blocked_events':blocked}))
    return 0 if summary['compatible_count']==len(rows) else 2


if __name__=='__main__':raise SystemExit(main())
