"""Code-pinned C5 lineage and remote renderer specification, never live authority."""
from __future__ import annotations
import copy
import json
from pathlib import Path
from risk_agent_epr.integration.c4_replay import historical_tokenizer_identity,historical_inputs
from risk_agent_epr.integration.identity_observation import OBSERVATION,OBSERVATION_SHA256,checked_json
from risk_agent_epr.integration.cpu_calibration import MEASUREMENT,MEASUREMENT_SHA256
from .c6_remote_protocol import digest,wire_hash


def remote_spec(root: Path) -> dict:
    profile = historical_tokenizer_identity(root,identity_observation=root/OBSERVATION)
    observation = checked_json(root/OBSERVATION,OBSERVATION_SHA256)
    evidence = observation['private_evidence_manifest']
    inventory = checked_json(root/evidence['path'],evidence['sha256'])
    evidence_dir = (root/evidence['path']).parent
    raw = checked_json(evidence_dir/'stdout.raw',inventory['members']['stdout.raw']['sha256'])
    measurement = checked_json(root/MEASUREMENT,MEASUREMENT_SHA256)
    path = measurement['measurement_directory']+'/stdout.raw'
    cpu = checked_json(root/path,measurement['artifact_members'][path]['sha256'])
    receipt_path = measurement['measurement_directory']+'/ssh_receipt.json'
    cpu_receipt = checked_json(root/receipt_path,measurement['artifact_members'][receipt_path]['sha256'])
    package_files = {}
    for name,item in observation['package_metadata_and_source_files'].items():
        if name not in ('transformers','tokenizers','jinja2'):continue
        for role,record in (('metadata',item['distributions'][0]['metadata']),('module_init',item['module_init'])):
            package_files[name+':'+role] = {k:record[k] for k in ('path','sha256')}
    return dict(worker_id='worker-0',model_id='Qwen/Qwen3-8B',files=profile['files'],
        versions={**profile['versions'],'vllm':'0.34.0'},python_version=cpu['python_version'].split()[0],
        python=cpu['runtime_executable'],hostname=raw['worker']['hostname'],uid=raw['worker']['uid'],
        model_directory=observation['tokenizer']['directory'],tokenizer_class='Qwen2Tokenizer',
        ownership_file='/mnt/risk-aware-smolagents/logs/vllm/'+observation['worker']['deployment_id']+'/worker-0.json',
        chat_template_source=profile['chat_template_source'],chat_template_sha256=profile['chat_template_sha256'],
        content_format='string',context_window=8192,package_files=package_files,
        historical_observation_sha256=OBSERVATION_SHA256,historical_measurement_sha256=MEASUREMENT_SHA256,
        ssh_source_sha256=cpu_receipt['ssh_argv_source_sha256'],
        independent_server_attestation=False)


def calibration_jobs(root: Path) -> list[dict]:
    from types import SimpleNamespace
    from risk_agent_epr.integration.planner import PlanGenerator,CandidateTool
    from smolagents.models import get_tool_json_schema
    inputs = historical_inputs(root)
    jobs = [dict(name='history/'+str(i),wire=copy.deepcopy(w),expected=n)
            for i,(w,n) in enumerate(inputs.calibration,1)]
    base = copy.deepcopy(inputs.option_b)
    def append(wire,text):
        content = wire['messages'][-1]['content']
        if isinstance(content,list):content[-1]['text'] += text
        else:wire['messages'][-1]['content'] += text
    new = copy.deepcopy(base);append(new,'\nC6-REMOTE-R1 new dynamic wire probe')
    jobs.append(dict(name='probe/new_wire',wire=new,expected=None))
    candidate = copy.deepcopy(base)
    declaration = next(t['function']['parameters'] for t in candidate['tools'] if t['function']['name'] == 'epr_candidate_plan')
    old = declaration['properties']['candidate']['properties']
    probe_context = SimpleNamespace(body=dict(evidence=dict(checkpoint_id='cp_'+digest({'probe':'REMOTE_R1'})[:40]),
        budget=dict(ledger_id='REMOTE_R1_SYNTHETIC_PROBE',consumed=old['consumed_budget']['const'])),
        view=SimpleNamespace(view_hash=old['public_view_hash']['const'],
            allowed_operations=old['steps']['items']['properties']['operation']['enum']))
    schema = PlanGenerator(root).bound_schema(probe_context)
    candidate['tools'][-1] = get_tool_json_schema(CandidateTool(schema))
    append(candidate,'\nSynthetic schema probe, never a real Checkpoint')
    jobs.append(dict(name='probe/candidate_schema',wire=candidate,expected=None))
    final = copy.deepcopy(candidate);final['tool_choice'] = {'type':'function','function':{'name':'final_answer'}}
    append(final,'\nFinal Answer measurement probe')
    jobs.append(dict(name='probe/final_answer',wire=final,expected=None))
    # Frozen deterministic fixtures. No adaptive search or RPC retry is permitted.
    for target in (6656,6657):
        wire = copy.deepcopy(base);append(wire,' x'*(target-4199))
        jobs.append(dict(name='boundary/'+str(target),wire=wire,expected=target))
    for job in jobs:job['wire_hash'] = wire_hash(job['wire'])
    measurement = checked_json(root/MEASUREMENT,MEASUREMENT_SHA256)
    path = measurement['measurement_directory']+'/stdout.raw'
    original = checked_json(root/path,measurement['artifact_members'][path]['sha256'])
    records = {r['wire_hash']:r for r in original['measurements']}
    for job in jobs[:12]:
        job['expected_token_ids_sha256'] = records[job['wire_hash']]['token_ids_sha256']
        job['expected_rendered_utf8_sha256'] = records[job['wire_hash']]['rendered_utf8_sha256']
    return jobs
