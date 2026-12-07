"""Read existing local tunnel ownership; never opens a socket or starts SSH."""
import hashlib,json,os
from pathlib import Path
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied

READY='runs/connection_repairs/communication_repair_20261206_001/tunnel_ready.json'


def validate_forward_args(argv):
    required='127.0.0.1:8000:127.0.0.1:8000'
    forwards=[argv[i+1] for i,x in enumerate(argv[:-1]) if x=='-L']
    if (required not in forwards or any(x in argv for x in ('-R','-D'))
        or '-F' not in argv or argv[argv.index('-F')+1]!='/dev/null'
        or not all(x in argv for x in ('BatchMode=yes','StrictHostKeyChecking=yes','PasswordAuthentication=no'))):
        raise LiveAdmissionDenied('d7_existing_forward_configuration_unverified')


def check_existing_connection(root):
    manifest=json.loads((root/'docs/phase2/audits/p2_d7_single_positive_manifest.json').read_text())
    record=manifest['existing_connection_record'];path=(root/record['path']).resolve()
    if not path.is_relative_to((root/'runs').resolve()) or hashlib.sha256(path.read_bytes()).hexdigest()!=record['sha256']:
        raise LiveAdmissionDenied('d7_connection_record_changed')
    d=json.loads(path.read_text());pid=d['master_pid'];proc=Path(f'/proc/{pid}')
    if proc.stat().st_uid!=os.getuid():raise LiveAdmissionDenied('d7_tunnel_not_owned')
    stat=(proc/'stat').read_text();ticks=stat[stat.rindex(')')+2:].split()[19]
    if str(ticks)!=str(d['process_start_ticks']):raise LiveAdmissionDenied('d7_tunnel_pid_reused')
    argv=[x.decode() for x in (proc/'cmdline').read_bytes().split(b'\0') if x]
    if argv!=d['command']:raise LiveAdmissionDenied('d7_tunnel_command_changed')
    validate_forward_args(argv)
    fds={os.readlink(p) for p in (proc/'fd').iterdir()}
    rows=[x.split() for x in Path('/proc/net/tcp').read_text().splitlines()[1:] if x.split()[1]=='0100007F:1F40' and x.split()[3]=='0A']
    if len(rows)!=1 or 'socket:['+rows[0][9]+']' not in fds:raise LiveAdmissionDenied('d7_worker0_listener_owner_unverified')
    return {'existing_master_owned':True,'worker_id':'worker-0','local_port':8000,'new_tunnels':0,'network_probes':0}
