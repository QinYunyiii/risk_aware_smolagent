#!/usr/bin/env python3
"""Operator-only one-time public trust/ledger installation. Never handles private keys."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import pwd
import sqlite3
import stat
import uuid


def _validate_layout(key_dir:Path,ledger:Path,*,uid:int,group:int)->dict:
    policy_path=key_dir/'b0-trust.json'
    for p in (key_dir,ledger.parent):
        st=p.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=uid or st.st_gid!=group or st.st_mode&0o022:raise RuntimeError('unsafe_operator_directory')
    data=json.loads(policy_path.read_text());key=Path(data['public_key_path'])
    if key!=key_dir/'operator-ed25519.raw' or Path(data['ledger_path'])!=ledger:raise RuntimeError('operator_paths_changed')
    for p,mode in ((policy_path,0o440),(key,0o440),(ledger,0o660),(Path(str(ledger)+'-journal'),0o660)):
        st=p.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=uid or st.st_gid!=group or st.st_nlink!=1 or stat.S_IMODE(st.st_mode)!=mode:
            raise RuntimeError('unsafe_operator_file_or_permissions')
    if hashlib.sha256(key.read_bytes()).hexdigest()!=data['public_key_fingerprint'].removeprefix('sha256:'):raise RuntimeError('public_key_fingerprint_changed')
    for p,prefix in ((ledger,'ledger'),(Path(str(ledger)+'-journal'),'journal')):
        if (p.stat().st_dev,p.stat().st_ino)!=(data[prefix+'_device'],data[prefix+'_inode']):raise RuntimeError('ledger_replaced_no_reset_allowed')
    db=sqlite3.connect('file:'+str(ledger)+'?mode=ro',uri=True)
    try:
        if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)] or db.execute('SELECT ledger_id FROM operator_ledger_identity').fetchall()!=[(data['ledger_id'],)]:raise RuntimeError('ledger_corrupt_no_reset_allowed')
        if [(r[1],r[2],r[3],r[5]) for r in db.execute('PRAGMA table_info(claims)')]!=[('nonce','TEXT',0,1),('digest','TEXT',1,0)]:raise RuntimeError('ledger_schema_changed')
    finally:db.close()
    return data


def _install(*,key_dir:Path,ledger:Path,public_key:bytes,fingerprint:str,agent_uid:int,agent_gid:int,
             operator_uid:int,key_id:str,operator_id:str,source_id:str)->dict:
    """Pure local installation core; tests use untrusted temporary locations/UIDs."""
    if len(public_key)!=32 or fingerprint!='sha256:'+hashlib.sha256(public_key).hexdigest():raise ValueError('independent_fingerprint_mismatch')
    if agent_uid==operator_uid or min(agent_uid,agent_gid)<1:raise ValueError('independent_nonroot_Agent_required')
    if any(not s.strip() for s in (key_id,operator_id,source_id)):raise ValueError('operator_identity_required')
    if key_dir.is_symlink() or ledger.parent.is_symlink():raise RuntimeError('operator_path_symlink')
    if (key_dir/'b0-trust.json').exists():
        d=_validate_layout(key_dir,ledger,uid=operator_uid,group=agent_gid)
        if any(d[k]!=v for k,v in [('key_id',key_id),('operator_id',operator_id),('source_id',source_id),('public_key_fingerprint',fingerprint)]):raise RuntimeError('existing_installation_differs_no_overwrite')
        return {'status':'ALREADY_INSTALLED_VERIFIED','ledger_id':d['ledger_id'],'public_key_fingerprint':fingerprint}
    if key_dir.exists() or ledger.parent.exists() or ledger.exists():raise RuntimeError('partial_installation_requires_Operator_review_no_reset')
    for directory in (key_dir,ledger.parent):
        directory.mkdir(mode=0o750)
        os.chown(directory,operator_uid,agent_gid)
    def write(path,raw,mode):
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),operator_uid,agent_gid);f.write(raw);f.flush();os.fsync(f.fileno())
    key=key_dir/'operator-ed25519.raw';write(key,public_key,0o440)
    generation=uuid.uuid4().hex  # Storage generation identifier, not an approval/Nonce.
    db=sqlite3.connect('file:'+str(ledger)+'?mode=rwc',uri=True)
    try:
        with db:
            db.execute('PRAGMA journal_mode=PERSIST');db.execute('PRAGMA synchronous=FULL')
            db.execute('CREATE TABLE claims (nonce TEXT PRIMARY KEY,digest TEXT NOT NULL)')
            db.execute('CREATE TABLE operator_ledger_identity (ledger_id TEXT NOT NULL)')
            db.execute('INSERT INTO operator_ledger_identity VALUES (?)',(generation,))
    finally:db.close()
    journal=Path(str(ledger)+'-journal')
    for p in (ledger,journal):os.chown(p,operator_uid,agent_gid);p.chmod(0o660)
    data={'schema_version':1,'key_id':key_id,'operator_id':operator_id,'source_id':source_id,
        'public_key_path':str(key),'public_key_fingerprint':fingerprint,'ledger_path':str(ledger),'ledger_id':generation,
        'ledger_device':ledger.stat().st_dev,'ledger_inode':ledger.stat().st_ino,
        'journal_device':journal.stat().st_dev,'journal_inode':journal.stat().st_ino}
    pending=key_dir/'policy.pending';write(pending,(json.dumps(data,sort_keys=True)+'\n').encode(),0o440)
    os.link(pending,key_dir/'b0-trust.json');pending.unlink()  # Exclusive, publish last, no replacement.
    _validate_layout(key_dir,ledger,uid=operator_uid,group=agent_gid)
    return {'status':'INSTALLED_VERIFIED','ledger_id':generation,'public_key_fingerprint':fingerprint}


def main()->int:
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('public-key','expected-fingerprint','agent-user','key-id','operator-id','source-id'):p.add_argument('--'+n,required=True)
    a=p.parse_args()
    if os.geteuid()!=0:p.error('Independent Operator must run this installer as root; Codex must not supply a sudo password')
    try:
        user=pwd.getpwnam(a.agent_user)
        for parent in (Path('/etc/risk-agent'),Path('/var/lib/risk-agent')):
            if not parent.exists():parent.mkdir(mode=0o755)
            for part in (parent,*parent.parents):
                s=part.lstat()
                if not stat.S_ISDIR(s.st_mode) or s.st_uid!=0 or s.st_mode&0o022:raise RuntimeError('unsafe_system_parent')
        result=_install(key_dir=Path('/etc/risk-agent/operator'),ledger=Path('/var/lib/risk-agent/operator/nonces.sqlite3'),
            public_key=Path(a.public_key).read_bytes(),fingerprint=a.expected_fingerprint,agent_uid=user.pw_uid,
            agent_gid=user.pw_gid,operator_uid=0,key_id=a.key_id,operator_id=a.operator_id,source_id=a.source_id)
        print(json.dumps(result));return 0
    except Exception as exc:
        print(json.dumps({'status':'BLOCKED_NO_RESET','error_type':type(exc).__name__,'reason':str(exc)}));return 2


if __name__=='__main__':raise SystemExit(main())
