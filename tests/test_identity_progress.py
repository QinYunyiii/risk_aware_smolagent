import hashlib
import json
from pathlib import Path

import pytest

from scripts.identity_progress_probe import build_program, instrument, parse_progress


def source(tmp_path, *, same_line=False):
    (tmp_path/'model.safetensors').write_bytes(b'abcdefghij')
    update = 'for block in iter(lambda:f.read(4),b\'\'):h.update(block)' if same_line else "for block in iter(lambda:f.read(4),b''):\n                h.update(block)"
    return f'''import hashlib
from pathlib import Path
def ownership_path(worker_id):return {str(tmp_path)!r}
def collect(state_path,*,worker_id,engineering_pilot):
    model=Path(state_path);weights={{}}
    for name in ['model.safetensors']:
        h=hashlib.sha256()
        with (model/name).open('rb') as f:
            {update}
        weights[name]=h.hexdigest()
    return {{'weights':weights,'worker_id':worker_id,'research_dataset_eligible':False}}
'''.encode()


@pytest.mark.parametrize('same_line',[False,True])
def test_original_hash_result_and_stream_separation(tmp_path,capsys,same_line):
    text=source(tmp_path,same_line=same_line)
    program=build_program(text,worker_id='worker-0',timeout_seconds=2)
    ns={'__name__':'offline_test'};exec(program,ns)
    assert ns['main']()==0
    captured=capsys.readouterr();result=json.loads(captured.out)
    assert result['weights']=={'model.safetensors':hashlib.sha256(b'abcdefghij').hexdigest()}
    assert result['worker_id']=='worker-0' and result['research_dataset_eligible'] is False
    events=parse_progress(captured.err.encode())
    assert [e['event'] for e in events if e['event']!='weight_block_hashed']==[
        'collector_started','ownership_prefix_passed','weight_file_started','weight_file_completed','all_weights_hashed']


@pytest.mark.parametrize('same_line',[False,True])
@pytest.mark.parametrize('cap',[1,3,4])
def test_capped_diagnostic_never_returns_identity(tmp_path,capsys,same_line,cap):
    ns={'__name__':'offline_test'}
    exec(build_program(source(tmp_path,same_line=same_line),worker_id='worker-0',
                       timeout_seconds=2,diagnostic_weight_cap=cap),ns)
    assert ns['main']()==0
    captured=capsys.readouterr();result=json.loads(captured.out)
    assert result['status']=='DIAGNOSTIC_BYTE_CAP_REACHED'
    assert result['weight_bytes_hashed']==cap and result['full_weight_identity_verified'] is False
    assert 'weights' not in result
    assert parse_progress(captured.err.encode())[-1]['event']=='weight_block_hashed'


@pytest.mark.parametrize('worker,timeout,cap',[
    ('worker-2',2,None),('worker-0',0,None),('worker-0',3601,None),
    ('worker-0',True,None),('worker-0',2,0),('worker-0',2,True),('worker-0',2,129*1024*1024)])
def test_unsafe_or_unbounded_probe_settings_rejected(worker,timeout,cap):
    with pytest.raises(ValueError):build_program(b'',worker_id=worker,timeout_seconds=timeout,diagnostic_weight_cap=cap)


def test_actual_collector_inline_loop_instruments_without_changing_original_file():
    path=Path(__file__).resolve().parents[1]/'scripts/collect_worker1_identity.py'
    before=path.read_bytes();code=instrument(before.decode())
    compile(code,'<offline>','exec')
    assert "h.update(block)" in code and "_identity_progress('weight_block_hashed'" in code
    assert path.read_bytes()==before


def test_no_progress_line_means_no_claim_about_stage():
    assert parse_progress(b'RISK_WINDOWS_TCP_PROXY pid=123 start=2026-12-07Z\n')==[]


def test_cli_default_plan_does_not_open_clients_or_create_outputs(monkeypatch,capsys):
    import socket,subprocess,sys
    from scripts.identity_progress_probe import main
    def forbidden(*args,**kwargs):raise AssertionError('offline only')
    monkeypatch.setattr(socket.socket,'connect',forbidden)
    monkeypatch.setattr(subprocess,'Popen',forbidden)
    monkeypatch.setattr(sys,'argv',['identity_progress_probe.py'])
    main();value=json.loads(capsys.readouterr().out)
    assert value['ssh_requests']==value['GET']==value['Qwen']==0
    assert value['status']=='DIAGNOSTIC_ONLY_NO_IDENTITY_ATTESTATION'


def test_cli_rejects_public_output_and_excessive_caps(monkeypatch,tmp_path):
    import sys
    from scripts.identity_progress_probe import main
    # tmp_path may itself be inside the project's private runs/ under the
    # offline audit driver. Use an actual public-tree path for this rejection.
    public=Path(__file__).resolve().parents[1]/'docs/p2_d7_probe_forbidden.py'
    for args in [['--program-output',str(public)],['--cap-mib','129'],['--remote-seconds','51']]:
        monkeypatch.setattr(sys,'argv',['identity_progress_probe.py',*args])
        with pytest.raises(SystemExit):main()
