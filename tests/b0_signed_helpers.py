"""Isolated test signing ONLY; production modules contain no signing implementation."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import base64
from pathlib import Path
import sqlite3

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from risk_agent.intervention.live_gate_authorization import NonceLedger
from risk_agent.intervention.trusted_operator_verifier import (
    Ed25519B0ApprovalVerifier, canonical_bytes, decode_signed_approval, signing_document, signing_message)
from live_gate_helpers import ROOT, authorization, no_live_network


def make_test_authorization(binding, settings, **changes):
    start = datetime.now(timezone.utc)-timedelta(seconds=1)
    a=authorization(binding,settings,approval_scope='GATE_B0_MODELS_PREFLIGHT',permitted_actions=(),
        maximum_branch_count=0,maximum_model_requests=0,maximum_network_requests=1,
        maximum_prompt_tokens=0,maximum_completion_tokens=0,maximum_wall_time=30,
        maximum_compute_or_cost_budget=30,issued_at=start.isoformat(),
        expires_at=(start+timedelta(seconds=600)).isoformat())
    return replace(a,**changes)


def sign_fixture(a, *, key=None, key_id='offline-test-key', ledger_id='offline-test-generation'):
    private=key or Ed25519PrivateKey.generate()  # In memory; never a production root or file.
    document=signing_document(a,key_id,ledger_id)
    document['signature']=base64.b64encode(private.sign(signing_message(a,key_id,ledger_id))).decode('ascii')
    public=private.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
    verifier=Ed25519B0ApprovalVerifier(public_key=public,key_id=key_id,operator_id=a.approved_by,
        ledger_id=ledger_id,expected=admission_expectations_for(a))
    return decode_signed_approval(canonical_bytes(document)),verifier,document,private


def admission_expectations_for(a):
    names=('repository_commit','pilot_manifest_sha256','candidate_ids','checkpoint_ids','binding_hash',
        'model_id','model_version','endpoint','endpoint_id','worker_id','prompt_version',
        'generation_config_hash','sdk_version','smolagents_version')
    return {name:getattr(a,name) for name in names}


def initialize_test_store(path: Path, ledger_id='offline-test-generation'):
    path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path)
    try:
        with db:
            db.execute('PRAGMA journal_mode=PERSIST')
            db.execute('CREATE TABLE claims (nonce TEXT PRIMARY KEY, digest TEXT NOT NULL)')
            db.execute('CREATE TABLE operator_ledger_identity (ledger_id TEXT NOT NULL)')
            db.execute('INSERT INTO operator_ledger_identity VALUES (?)',(ledger_id,))
    finally:db.close()
    journal=Path(str(path)+'-journal')
    path.chmod(0o600);journal.chmod(0o600)
    return ((path.stat().st_dev,path.stat().st_ino),(journal.stat().st_dev,journal.stat().st_ino))


def open_test_store(path, pins, ledger_id='offline-test-generation'):
    return NonceLedger.open_operator_owned(path,file_identity=pins[0],journal_identity=pins[1],
        ledger_id=ledger_id,storage_guard=lambda:None)  # Explicit Fake FS policy. Never production admission.
