"""Local ownership validation only. Never starts SSH or repairs historical records."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from risk_agent.collection.d7_connection import check_existing_connection,READY
from risk_agent_d91.time_evidence import require

REPAIR_DIRECTORY='runs/connection_repairs/d93_worker0_20261209_001'
LEGACY_CONNECTION_BINDING='docs/phase2/audits/p2_d7_single_positive_manifest.json'


def worker0_repair_argv(root: Path) -> list[str]:
    """Preserve the reviewed dedicated identity/route; remove Worker-1 forward."""
    source=json.loads((root/LEGACY_CONNECTION_BINDING).read_text())['existing_connection_record']
    require(source['path']==READY and hashlib.sha256((root/READY).read_bytes()).hexdigest()==source['sha256'],
            'D93_historical_connection_policy_changed')
    original=json.loads((root/READY).read_text())['command']
    argv=[];i=0;found=0
    while i<len(original):
        if original[i]=='-E':
            argv.extend(('-E',str(root.resolve()/REPAIR_DIRECTORY/'ssh_client.log')));i+=2
        elif original[i]=='-L':
            value=original[i+1]
            if value=='127.0.0.1:8000:127.0.0.1:8000':argv.extend(('-L',value));found+=1
            i+=2
        else:argv.append(original[i]);i+=1
    require(found==1 and '-N' in argv and '-F' in argv and argv[argv.index('-F')+1]=='/dev/null'
            and not any(x in argv for x in ('-R','-D','ClearAllForwardings=yes')),
            'D93_reviewed_forward_configuration_unavailable')
    require(all(x in argv for x in ('BatchMode=yes','StrictHostKeyChecking=yes','IdentitiesOnly=yes',
                                   'PasswordAuthentication=no','ExitOnForwardFailure=yes')),
            'D93_reviewed_strict_forward_parameters_missing')
    return argv


def validate_process(record: dict, *, expected: list[str], proc_root: Path=Path('/proc'), uid: int | None=None) -> dict:
    require(record.get('worker_id')=='worker-0' and record.get('command')==expected
            and record.get('ssh_connection_attempts')==1 and record.get('automatic_retries')==0,
            'D93_new_connection_scope_mismatch')
    pid=record.get('master_pid')
    require(type(pid) is int and pid>0,'D93_connection_PID_invalid')
    process=proc_root/str(pid)
    require(process.stat().st_uid==(os.getuid() if uid is None else uid),'D93_connection_not_owned')
    state=(process/'stat').read_text();ticks=state[state.rindex(')')+2:].split()[19]
    require(ticks==str(record['process_start_ticks']),'D93_connection_PID_reused')
    actual=[x.decode() for x in (process/'cmdline').read_bytes().split(b'\0') if x]
    require(actual==expected,'D93_connection_command_changed')
    descriptors={os.readlink(p) for p in (process/'fd').iterdir()}
    rows=[x.split() for x in (proc_root/'net/tcp').read_text().splitlines()[1:]
          if x.split()[1]=='0100007F:1F40' and x.split()[3]=='0A']
    require(len(rows)==1 and 'socket:['+rows[0][9]+']' in descriptors,'D93_connection_listener_owner_unverified')
    return dict(worker_id='worker-0',owned=True,master_pid=pid,process_start_ticks=ticks,
                local_port=8000,local_only=True,network_probes=0)


def check_connection(root: Path, *, record_path: Path | None=None,record_sha: str | None=None,
                     confirm_additional_connection=False) -> dict:
    if record_path is None:
        require(record_sha is None and not confirm_additional_connection,'D93_connection_record_required')
        return dict(check_existing_connection(root),additional_connection_authorized=False)
    require(confirm_additional_connection,'D93_ADDITIONAL_CONNECTION_AUTHORIZATION_REQUIRED')
    path=record_path.resolve()
    require(path.is_relative_to((root/'runs/connection_repairs').resolve())
            and path!=(root/READY).resolve(),'D93_separate_new_connection_record_required')
    require(hashlib.sha256(path.read_bytes()).hexdigest()==record_sha,'D93_connection_record_hash_mismatch')
    record=json.loads(path.read_text())
    result=validate_process(record,expected=worker0_repair_argv(root))
    return dict(result,record_ref=str(path.relative_to(root)),record_sha256=record_sha,
                additional_connection_authorized=True,auxiliary_SSH_connection_attempts=1,
                identity_preflight_allowance_unchanged=True)
