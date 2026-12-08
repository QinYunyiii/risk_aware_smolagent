"""Clock and production admission fixtures only: never SSH, HTTP, or Qwen."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import socket

import certifi
import pytest

from risk_agent.intervention.live_gate_authorization import NonceLedger, LiveAdmissionDenied
from risk_agent.intervention.live_preflight import verify_server_identity, configuration_identity, tls_metadata
from risk_agent.collection.d7_admission import settings_for_gate
from risk_agent_d91.time_evidence import (NS, SCHEMA, LocalSample, TimeEvidenceSession, iso,
                                         utc_ns, utc_order, validate_pair_time, schema_document)
from risk_agent_d91.preflight_time import (PROFILE, build_remote_program_v2,
                                          accept_packet_v2, SeparatedIdentityVerifierV2)
from test_separated_identity import packet

ROOT = Path(__file__).resolve().parents[1]
BOOT = '11111111-1111-4111-8111-111111111111'
REMOTE_BOOT = '22222222-2222-4222-8222-222222222222'


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def denied(*args, **kwargs):raise AssertionError('D91_OFFLINE_ONLY')
    monkeypatch.setattr(socket.socket, 'connect', denied)
    monkeypatch.setattr(socket, 'getaddrinfo', denied)
    monkeypatch.setenv('RISK_AGENT_API_KEY', 'd91-explicit-offline-fixture')
    monkeypatch.setenv('RISK_AGENT_CA_BUNDLE', certifi.where())


class Clock:
    def __init__(self):
        self.origin = utc_ns(datetime.now(timezone.utc).isoformat())
        self.mono = 100*NS; self.correction = 0
    def sample(self):
        return LocalSample(iso(self.origin+self.mono+self.correction), self.mono, BOOT, 'fixture-controller')
    def tick(self, seconds=1):self.mono += int(seconds*NS)


def setup(tmp_path):
    clock = Clock()
    session = TimeEvidenceSession(ledger=NonceLedger(tmp_path/'nonces.sqlite'), directory=tmp_path/'time', sample=clock.sample)
    return clock, session


def begin(session, *, phase='prepare', binding=None):
    return session.issue(phase=phase, binding=binding or {'worker_id':'worker-0'},
        expected_remote=dict(remote_hostname='36f825bcc5da', remote_worker_pid=123,
                             remote_process_start_ticks='456', remote_process_start_time='fixture-start'))


def remote(challenge, clock, *, skew=0):
    return dict(schema=SCHEMA, evidence_id=challenge.evidence_id, challenge_nonce=challenge.challenge_nonce,
        phase=challenge.phase, binding_hash=challenge.binding_hash, remote_hostname='36f825bcc5da',
        remote_host_boot_id=REMOTE_BOOT, remote_worker_pid=123, remote_process_start_ticks='456',
        remote_process_start_time='fixture-start', remote_wall_utc=iso(clock.origin+clock.mono+int(skew*NS)),
        remote_monotonic_ns=clock.mono+5000*NS, remote_clock_sync_status='UNKNOWN',
        remote_reported_clock_offset='UNKNOWN', remote_reported_clock_uncertainty='UNKNOWN')


def receive(session, challenge, clock, value=None, skew=0):
    clock.tick(.1)
    value = value or remote(challenge, clock, skew=skew)
    clock.tick(.1)
    return session.accept(challenge, value, received=clock.sample(), document_hash='a'*64)


def pair(session, clock, skew=0):
    a = receive(session, begin(session), clock, skew=skew)
    clock.tick(1)
    b = receive(session, begin(session, phase='refresh'), clock, skew=skew)
    return a, b


@pytest.mark.parametrize('skew', [-3, 0, 3])
def test_remote_wall_skew_uses_measured_offset_not_tolerance(tmp_path, skew):
    clock, session = setup(tmp_path);a, b = pair(session, clock, skew)
    result = validate_pair_time(session, a, b)
    assert result['status'] == 'TIME_ORDER_VERIFIED' and not result['fixed_tolerance_added']
    assert a['remote_clock_offset']['lower_ns'] <= int(skew*NS) <= a['remote_clock_offset']['upper_ns']
    assert a['remote_clock_sync_status'] == 'UNKNOWN' and not result['NTP_sync_proven']


@pytest.mark.parametrize('jump', [-3, 3])
def test_raw_local_wall_jump_does_not_reverse_anchored_order_or_renew_deadline(tmp_path, jump):
    clock, session = setup(tmp_path)
    a = receive(session, begin(session), clock)
    clock.tick(1);clock.correction = int(jump*NS)
    b = receive(session, begin(session, phase='refresh'), clock)
    result = validate_pair_time(session, a, b)
    assert b['local_wall_correction_ns'] == int(jump*NS)
    assert result['status'] == 'TIME_ORDER_VERIFIED'
    assert result['conservative_age_upper_ns'] >= clock.mono-a['local_send_monotonic_ns']
    clock.tick(601)
    with pytest.raises(LiveAdmissionDenied, match='STALE'):validate_pair_time(session, a, b)


@pytest.mark.parametrize('field,value', [
    ('remote_host_boot_id', '33333333-3333-4333-8333-333333333333'),
    ('remote_monotonic_ns', 1), ('remote_worker_pid', 999),
    ('remote_process_start_ticks', '999'), ('remote_hostname','other-host'),
    ('challenge_nonce','wrong'), ('schema','separated_identity_v1'),
])
def test_invalid_order_identity_challenge_or_version_is_rejected(tmp_path, field, value):
    clock, session = setup(tmp_path)
    a = receive(session, begin(session), clock)
    clock.tick(1);c = begin(session, phase='refresh');clock.tick(.1)
    bad = remote(c, clock);bad[field] = value
    if field in ('remote_host_boot_id','remote_monotonic_ns'):
        b = receive(session, c, clock, bad)
        with pytest.raises(LiveAdmissionDenied):validate_pair_time(session, a, b)
    else:
        with pytest.raises(LiveAdmissionDenied):receive(session, c, clock, bad)
    # Failed submissions never authorize correcting and resending a receipt.
    with pytest.raises(LiveAdmissionDenied):receive(session, c, clock)


def test_local_monotonic_regression(tmp_path):
    clock, session = setup(tmp_path);c = begin(session);clock.mono -= NS
    with pytest.raises(LiveAdmissionDenied, match='MONOTONIC'):receive(session, c, clock)


def test_file_mtime_is_never_a_remote_event_clock(tmp_path):
    import os
    clock, session = setup(tmp_path);a, b = pair(session, clock)
    before = validate_pair_time(session, a, b)
    delayed_mtime=clock.origin/NS+86400
    for f in session.directory.glob('*.json'):os.utime(f, (delayed_mtime, delayed_mtime))
    after = validate_pair_time(session, a, b)
    assert before == after and not a['mtime_used']


def test_duplicated_evidence_and_persistent_nonce_replay(tmp_path):
    clock, session = setup(tmp_path);c = begin(session);a = receive(session, c, clock)
    session.validate(a)  # validation is not a second submission
    with pytest.raises(LiveAdmissionDenied, match='replayed'):receive(session, c, clock)
    another = NonceLedger(tmp_path/'nonces.sqlite')
    with pytest.raises(LiveAdmissionDenied, match='replayed'):
        another.claim_record('d91:consumed:'+c.challenge_nonce, c.digest)


def test_overlapping_utc_uncertainty_intervals_fail_closed(tmp_path):
    clock, session = setup(tmp_path);a, b = pair(session, clock)
    b = deepcopy(b)
    b['remote_clock_offset']['upper_ns'] += 100*NS
    with pytest.raises(LiveAdmissionDenied, match='CLOCK_ORDER_UNVERIFIABLE'):utc_order(a, b)
    b['remote_clock_offset'] = 'UNKNOWN'
    with pytest.raises(LiveAdmissionDenied, match='CLOCK_ORDER_UNVERIFIABLE'):utc_order(a, b)


def test_unknown_ntp_cannot_replace_boot_monotonic_or_offset_proof(tmp_path):
    clock, session = setup(tmp_path);c = begin(session);clock.tick(.1)
    value = remote(c, clock);value['remote_host_boot_id'] = 'UNKNOWN'
    with pytest.raises(LiveAdmissionDenied, match='BOOT_ID_UNVERIFIABLE'):receive(session,c,clock,value)


def test_actual_bound_receipt_matches_the_exported_schema_field_contract(tmp_path):
    clock,session=setup(tmp_path);a,b=pair(session,clock)
    schema=schema_document()
    assert set(a)==set(schema['required'])==set(schema['properties'])
    for key,rule in schema['properties'].items():
        if 'const' in rule:assert a[key]==rule['const']
        if rule.get('type')=='string':assert isinstance(a[key],str)
        if rule.get('type')=='integer':assert type(a[key]) is int
    assert b['remote_clock_offset']['source']=='FRESH_CHALLENGE_CAUSAL_ROUNDTRIP_BOUND'


def test_audit_tamper_fails_closed(tmp_path):
    clock, session = setup(tmp_path);a,b = pair(session,clock)
    path=session.directory/(a['evidence_id']+'_received.json')
    data=json.loads(path.read_text());data['remote_worker_pid']=999;path.write_text(json.dumps(data))
    with pytest.raises(LiveAdmissionDenied,match='AUDIT_CHANGED'):session.validate(a)


def test_large_forward_wall_correction_expires_instead_of_extending_evidence(tmp_path):
    clock,session=setup(tmp_path);a,b=pair(session,clock)
    clock.correction=3601*NS
    with pytest.raises(LiveAdmissionDenied,match='STALE'):validate_pair_time(session,a,b)


def test_forward_then_backward_wall_change_cannot_renew_freshness(tmp_path):
    clock,session=setup(tmp_path);a,b=pair(session,clock)
    clock.correction=590*NS
    initial=validate_pair_time(session,a,b)['conservative_age_upper_ns']
    clock.correction=0;clock.tick(1)
    assert validate_pair_time(session,a,b)['conservative_age_upper_ns']>=initial+NS
    clock.tick(10)
    with pytest.raises(LiveAdmissionDenied,match='STALE'):validate_pair_time(session,a,b)


def production_packet(session, clock, *, phase, binding):
    c = begin(session, phase=phase, binding=binding);clock.tick(.1)
    p = packet(binding,phase,datetime.fromisoformat(iso(clock.origin+clock.mono)))
    p['document']['metadata']['process_start_time'] = 'fixture-start'
    p['document']['profile'] = PROFILE
    p['document']['time_evidence'] = remote(c,clock,skew=3)
    p['ssh_audit']['profile'] = PROFILE
    p['raw_stdout_utf8'] = json.dumps(p['document'],sort_keys=True)
    p['ssh_audit']['stdout_sha256'] = hashlib.sha256(p['raw_stdout_utf8'].encode()).hexdigest()
    program = build_remote_program_v2(ROOT,phase=phase,binding=binding,challenge=c,
        prepared_snapshot=p['document']['file_snapshot'] if phase=='refresh' else None)
    compile(program,'<D91 remote source; NOT executed>','exec')
    p['ssh_audit']['program_sha256'] = hashlib.sha256(program).hexdigest()
    clock.tick(.1)
    return c,p


def test_actual_packet_validator_to_legacy_identity_admission_mock_end_to_end(tmp_path):
    clock, session = setup(tmp_path);binding={'worker_id':'worker-0','run_id':'d91-fixture'}
    c,p = production_packet(session,clock,phase='prepare',binding=binding)
    first = accept_packet_v2(session,p,root=ROOT,binding=binding,challenge=c,received=clock.sample())
    clock.tick(1)
    c,q = production_packet(session,clock,phase='refresh',binding=binding)
    second = accept_packet_v2(session,q,root=ROOT,binding=binding,challenge=c,received=clock.sample())
    verifier = SeparatedIdentityVerifierV2(root=ROOT,settings=settings_for_gate(ROOT),binding=binding,
        session=session,preparation=first,refresh=second)
    tls,_ = tls_metadata(settings_for_gate(ROOT))
    verify_server_identity(verifier.evidence,verifier,configuration_identity(settings_for_gate(ROOT),'worker-0'),
                           tls['ca_sha256'],verifier.identity_now())
    assert verifier.verify(verifier.evidence)
    assert verifier.evidence.observed_at != p['document']['metadata']['observed_at']
    assert json.loads(verifier.evidence.proof)['time_evidence_schema']==SCHEMA
    q['document']['metadata']['pid'] = 999
    with pytest.raises(LiveAdmissionDenied):verifier.verify(verifier.evidence)


@pytest.mark.parametrize('field', ['publickey_authenticated','release_confirmed','strict_host_key_checking'])
def test_time_repair_does_not_bypass_original_ssh_identity_or_release(tmp_path, field):
    clock, session = setup(tmp_path);binding={'worker_id':'worker-0'}
    c,p=production_packet(session,clock,phase='prepare',binding=binding)
    p['ssh_audit'][field]=False
    with pytest.raises(LiveAdmissionDenied):
        accept_packet_v2(session,p,root=ROOT,binding=binding,challenge=c,received=clock.sample())
    assert not session._receipts


def test_remote_stamp_reads_mock_boot_and_process_state_without_running_collector(tmp_path,monkeypatch):
    import ast
    from types import SimpleNamespace
    import pathlib
    clock,session=setup(tmp_path);binding={'worker_id':'worker-0'};c=begin(session,binding=binding)
    program=build_remote_program_v2(ROOT,phase='prepare',binding=binding,challenge=c)
    node=next(n for n in ast.parse(program).body if isinstance(n,ast.FunctionDef) and n.name=='_d91_stamp')
    ns={};exec(compile(ast.Module(body=[node],type_ignores=[]),'<MOCK stamp only>','exec'),ns)
    class Proc:
        def joinpath(self,name):return self
        def read_text(self):return '123 (fixture) '+' '.join(['x']*19+['456'])
    class Boot:
        def read_text(self):return REMOTE_BOOT
    paths=[]
    def fake_path(value):
        paths.append(value)
        if value=='/proc/sys/kernel/random/boot_id':return Boot()
        if value=='/proc':
            class Root:
                def __truediv__(self,pid):assert pid=='123';return Proc()
            return Root()
        raise AssertionError('unapproved path')
    with monkeypatch.context() as m:
        m.setattr(pathlib,'Path',fake_path);m.setattr(socket,'gethostname',lambda:'36f825bcc5da')
        result=ns['_d91_stamp'](dict(metadata=dict(pid=123,process_start_ticks='456',process_start_time='fixture-start')),
                              dict(evidence_id=c.evidence_id,challenge_nonce=c.challenge_nonce,schema=SCHEMA))
    assert result['remote_host_boot_id']==REMOTE_BOOT and result['remote_worker_pid']==123
    assert result['remote_clock_sync_status']=='UNKNOWN' and result['remote_reported_clock_offset']=='UNKNOWN'
    assert paths==['/proc','/proc/sys/kernel/random/boot_id','/proc/sys/kernel/random/boot_id']
