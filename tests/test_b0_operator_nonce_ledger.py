from pathlib import Path
import multiprocessing
import os
import shutil
import sqlite3
import pytest

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied,NonceLedger
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from b0_signed_helpers import initialize_test_store,open_test_store,make_test_authorization
from live_gate_helpers import ROOT,no_live_network


@pytest.fixture(scope='module')
def auth(tmp_path_factory):
    b=load_pilot_bindings(ROOT,tmp_path_factory.mktemp('nonce_bindings')/'tasks')[0]
    return make_test_authorization(b,RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml'))


def _process_claim(path,pins,auth,queue,crash=False):
    try:
        open_test_store(Path(path),pins).claim(auth)
        if crash:os._exit(0)
        queue.put('SUCCESS')
    except Exception:queue.put('DENIED')


def test_multiprocess_one_winner_and_restart_replay(tmp_path,auth):
    path=tmp_path/'nonce.sqlite3';pins=initialize_test_store(path)
    context=multiprocessing.get_context('fork');queue=context.Queue()
    processes=[context.Process(target=_process_claim,args=(str(path),pins,auth,queue)) for _ in range(6)]
    try:
        for p in processes:p.start()
        for p in processes:p.join(10);assert not p.is_alive()
        outcomes=[queue.get(timeout=3) for _ in processes]
        assert outcomes.count('SUCCESS')==1
        with pytest.raises(LiveAdmissionDenied):open_test_store(path,pins).claim(auth)
    finally:
        for p in processes:
            if p.is_alive():p.terminate();p.join()
        queue.close();queue.join_thread()


def test_committed_nonce_survives_immediate_process_exit(tmp_path,auth):
    path=tmp_path/'nonce.sqlite3';pins=initialize_test_store(path)
    context=multiprocessing.get_context('fork');queue=context.Queue()
    p=context.Process(target=_process_claim,args=(str(path),pins,auth,queue,True));p.start();p.join(10)
    try:
        assert p.exitcode==0
        with pytest.raises(LiveAdmissionDenied):open_test_store(path,pins).claim(auth)
    finally:
        if p.is_alive():p.terminate();p.join()
        queue.close();queue.join_thread()


@pytest.mark.parametrize('mode',['deleted','recreated','symlink','journal_deleted','parent_symlink','hardlink','path_changed'])
def test_storage_replacement_fail_closed_no_recreation(tmp_path,auth,mode):
    path=tmp_path/'store'/'nonce.sqlite3';pins=initialize_test_store(path);ledger=open_test_store(path,pins)
    if mode=='deleted':path.unlink()
    elif mode=='recreated':
        path.rename(path.with_suffix('.saved'));path.write_bytes(b'')
    elif mode=='symlink':
        saved=path.with_suffix('.saved');path.rename(saved);path.symlink_to(saved)
    elif mode=='journal_deleted':Path(str(path)+'-journal').unlink()
    elif mode=='parent_symlink':
        directory=path.parent;saved=directory.with_name('saved');directory.rename(saved);directory.symlink_to(saved,target_is_directory=True)
    elif mode=='hardlink':os.link(path,path.with_suffix('.linked'))
    else:ledger.path=tmp_path/'another.sqlite3'
    with pytest.raises(LiveAdmissionDenied):ledger.claim(auth)
    if mode=='deleted':
        with pytest.raises(LiveAdmissionDenied):open_test_store(path,pins)
        assert not path.exists()


@pytest.mark.parametrize('corruption',['header','schema','generation','permissions','locked'])
def test_corruption_permissions_and_lock_are_denied(tmp_path,auth,corruption):
    path=tmp_path/'nonce.sqlite3';pins=initialize_test_store(path);ledger=open_test_store(path,pins);connection=None
    try:
        if corruption=='header':path.write_bytes(b'broken sqlite file')
        elif corruption in ('schema','generation'):
            connection=sqlite3.connect(path);connection.execute('PRAGMA journal_mode=PERSIST')
            if corruption=='schema':connection.execute('DROP TABLE claims')
            else:connection.execute("UPDATE operator_ledger_identity SET ledger_id='other'")
            connection.commit();connection.close();connection=None
        elif corruption=='permissions':path.chmod(0o000)
        else:
            connection=sqlite3.connect(path);connection.execute('BEGIN EXCLUSIVE');ledger.timeout=.02
        with pytest.raises(LiveAdmissionDenied):ledger.claim(auth)
    finally:
        if connection is not None:connection.rollback();connection.close()
        path.chmod(0o600)


def test_no_directory_create_or_unlink_permission_needed(tmp_path,auth):
    path=tmp_path/'protected'/'nonce.sqlite3';pins=initialize_test_store(path);directory=path.parent
    directory.chmod(0o500)
    try:
        assert not os.access(directory,os.W_OK)
        open_test_store(path,pins).claim(auth)
        assert (Path(str(path)+'-journal').stat().st_dev,Path(str(path)+'-journal').stat().st_ino)==pins[1]
    finally:directory.chmod(0o700)


def test_legacy_claim_cannot_silently_recreate_a_deleted_database(tmp_path,auth):
    path=tmp_path/'legacy.sqlite3';ledger=NonceLedger(path);path.unlink()
    with pytest.raises(LiveAdmissionDenied):ledger.claim(auth)
    assert not path.exists()
