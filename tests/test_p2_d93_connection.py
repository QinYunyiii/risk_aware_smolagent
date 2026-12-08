"""Local fake /proc only; no forwarding or connection is established."""
from copy import deepcopy
import os
from pathlib import Path

import pytest

from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_d93.connection import validate_process,worker0_repair_argv,REPAIR_DIRECTORY,check_connection
from risk_agent.collection.d7_connection import READY

ROOT=Path(__file__).resolve().parents[1]


def fixture(tmp_path):
    proc=tmp_path/'proc';p=proc/'123';(p/'fd').mkdir(parents=True);(proc/'net').mkdir()
    (p/'stat').write_text('123 (ssh) '+' '.join(['S']+['0']*18+['777']))
    argv=['ssh','-N','-L','127.0.0.1:8000:127.0.0.1:8000','fixture-host']
    (p/'cmdline').write_bytes(b'\0'.join(s.encode() for s in argv)+b'\0')
    (p/'fd/3').symlink_to('socket:[12345]')
    (proc/'net/tcp').write_text('header\n0: 0100007F:1F40 00000000:0000 0A 0 0 0 0 0 12345\n')
    record=dict(worker_id='worker-0',master_pid=123,process_start_ticks='777',command=argv,
                ssh_connection_attempts=1,automatic_retries=0)
    return proc,argv,record


def test_owned_listener_is_read_from_proc_without_tcp_probe(tmp_path):
    proc,argv,record=fixture(tmp_path)
    result=validate_process(record,expected=argv,proc_root=proc)
    assert result['owned'] and result['network_probes']==0 and result['worker_id']=='worker-0'


@pytest.mark.parametrize('kind',['PID_reused','argv_changed','wrong_worker','listener_wrong','UID_wrong'])
def test_unsafe_new_connection_record_is_rejected(tmp_path,kind):
    proc,argv,record=fixture(tmp_path);extra={}
    if kind=='PID_reused':record['process_start_ticks']='778'
    elif kind=='argv_changed':(proc/'123/cmdline').write_bytes(b'ssh\0different-host\0')
    elif kind=='wrong_worker':record['worker_id']='worker-1'
    elif kind=='listener_wrong':(proc/'net/tcp').write_text('header\n')
    else:extra['uid']=os.getuid()+1
    with pytest.raises(LiveAdmissionDenied):validate_process(record,expected=argv,proc_root=proc,**extra)


def test_reviewed_single_worker_command_does_not_reuse_historical_log():
    before=(ROOT/READY).read_bytes()
    argv=worker0_repair_argv(ROOT)
    assert [argv[i+1] for i,x in enumerate(argv[:-1]) if x=='-L']==['127.0.0.1:8000:127.0.0.1:8000']
    if '-E' in argv:assert argv[argv.index('-E')+1]==str(ROOT/REPAIR_DIRECTORY/'ssh_client.log')
    assert (ROOT/READY).read_bytes()==before and not (ROOT/REPAIR_DIRECTORY).exists()


def test_new_connection_is_never_used_without_separate_permission(tmp_path):
    with pytest.raises(LiveAdmissionDenied,match='ADDITIONAL_CONNECTION_AUTHORIZATION_REQUIRED'):
        check_connection(ROOT,record_path=tmp_path/'uncreated.json',record_sha='0'*64)
