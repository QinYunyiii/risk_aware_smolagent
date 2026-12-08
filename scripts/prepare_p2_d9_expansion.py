"""Freeze 48 new D9 instances; no network or model invocation."""
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from risk_agent_d9.d9_cases import APPROVAL,APPROVAL_SOURCE_SHA,PILOT,render_pilot,case_record
from risk_agent_d9.d9_admission import dependency_hashes,LIMITS,SOURCE


def build(root=ROOT):
    cases=render_pilot(root)
    return dict(schema_version=1,status='FROZEN_ENGINEERING_SCOPE_OFFLINE_ACCEPTANCE_REQUIRED',
        approval_reference=APPROVAL,approval_source_sha256=APPROVAL_SOURCE_SHA,
        approval_mode='USER_CONFIRMED_LOCAL_NOT_INDEPENDENTLY_SIGNED',
        source_attempts=48,worker_id='worker-0',model_id='Qwen/Qwen3-8B',
        worker_override='Latest user authorization fixes worker-0; original dual-worker proposal preserved.',
        automatic_retries=0,worker_failover=False,expansion48_authorized=True,research_dataset_eligible=False,
        confirmed_choices=dict(fixed_tool_attempts=2,worker_id='worker-0',budget_priority='complete_pairing'),
        protocol_sha256=hashlib.sha256((root/'docs/phase2/p2_d9_protocol.md').read_bytes()).hexdigest(),
        limits=LIMITS,source_caps=SOURCE,source_total=dict(model_requests=10,joint_tokens=50000,tool_calls=12,wall_seconds=900),
        dependencies=dependency_hashes(root),cases=[case_record(root,c) for c in cases],
        identity=dict(epochs=8,tasks_per_epoch=6,worker_id='worker-0',prepare_seconds=14400,
            admission_max_age=600,lifetime_seconds=3600,cp_control_seconds=3000,
            readonly_ssh_max=56,authenticated_get_max=48,weight_bytes_max=131052403056,
            metadata_probe_additional_ssh_max=1,cohort_wall_seconds=259200))


if __name__=='__main__':
    value=build();target=ROOT/PILOT
    target.write_text(json.dumps(value,indent=2)+'\n')
    print(json.dumps(dict(path=PILOT,sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
        network_operations=0,real_execution_started=False)))
