"""Challenge-bound clock domains. No transport, clock setting, or mtime inference.

Remote UTC is mapped into a *local anchored timeline* using the causal request
window, not an NTP assumption. Raw local wall corrections are kept separately.
All freshness/deadline calculations retain the earliest possible event bound.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import secrets
from pathlib import Path
import time
from typing import Callable
import uuid

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied, NonceLedger

SCHEMA = 'separated_identity_time_evidence_v2'
UNKNOWN = 'UNKNOWN'
NS = 1_000_000_000


def require(value: bool, reason: str) -> None:
    if not value:
        raise LiveAdmissionDenied(reason)


def utc_ns(value: str) -> int:
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(stamp.tzinfo is not None and stamp.utcoffset().total_seconds() == 0, 'INVALID_UTC_CLOCK_FIELD')
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    delta = stamp - epoch
    return (delta.days * 86400 + delta.seconds) * NS + delta.microseconds * 1000


def iso(ns: int) -> str:
    seconds, remainder = divmod(ns, NS)
    return datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=remainder // 1000).isoformat()


def boot(value: str) -> None:
    try:
        require(str(uuid.UUID(value)) == value, 'BOOT_ID_UNVERIFIABLE')
    except (ValueError, TypeError, AttributeError) as exc:
        raise LiveAdmissionDenied('BOOT_ID_UNVERIFIABLE') from exc


@dataclass(frozen=True)
class LocalSample:
    wall_utc: str
    monotonic_ns: int
    boot_id: str
    domain_id: str
    wall_clock_source: str = 'Python CLOCK_REALTIME; raw, synchronization UNKNOWN'

    def validate(self) -> None:
        utc_ns(self.wall_utc)
        boot(self.boot_id)
        require(type(self.monotonic_ns) is int and self.monotonic_ns >= 0 and bool(self.domain_id),
                'LOCAL_MONOTONIC_UNVERIFIABLE')


def local_sampler() -> Callable[[], LocalSample]:
    """Local reads only; creating a sampler does not connect or spawn a process."""
    boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    domain = secrets.token_hex(16)
    source = 'Python time.time_ns: '+time.get_clock_info('time').implementation+'; synchronization UNKNOWN'
    return lambda: LocalSample(iso(time.time_ns()), time.monotonic_ns(), boot_id, domain, source)


@dataclass(frozen=True)
class Challenge:
    evidence_id: str
    challenge_nonce: str
    phase: str
    binding_hash: str
    expected_remote: dict
    send: LocalSample
    send_anchored_utc_ns: int
    anchor_wall_utc: str
    anchor_monotonic_ns: int

    @property
    def digest(self) -> str:
        return canonical_hash(asdict(self))


class TimeEvidenceSession:
    """A persistent single-use boundary with sealed, repeatedly verifiable receipts.

    Revalidating a sealed receipt is allowed. Submitting a transport receipt a
    second time consumes the persistent nonce again and is rejected.
    """
    def __init__(self, *, ledger: NonceLedger, directory: Path,
                 sample: Callable[[], LocalSample] | None = None):
        self.sample = sample or local_sampler()
        self.anchor = self.sample(); self.anchor.validate()
        self.ledger = ledger
        directory.mkdir(parents=True, exist_ok=False, mode=0o700)
        self.directory = directory
        self._last = self.anchor.monotonic_ns
        self._effective_utc_ns = utc_ns(self.anchor.wall_utc)
        self._issued: dict[str, str] = {}
        self._receipts: dict[str, str] = {}

    def now(self) -> LocalSample:
        s = self.sample()
        self._observe(s)
        return s

    def _observe(self, s: LocalSample) -> None:
        s.validate()
        require((s.boot_id, s.domain_id) == (self.anchor.boot_id, self.anchor.domain_id),
                'LOCAL_CLOCK_DOMAIN_CHANGED')
        require(s.monotonic_ns >= self._last, 'LOCAL_MONOTONIC_REGRESSION')
        self._effective_utc_ns = max(utc_ns(s.wall_utc),
                                    self._effective_utc_ns+s.monotonic_ns-self._last)
        self._last = s.monotonic_ns

    def anchored_ns(self, s: LocalSample) -> int:
        return utc_ns(self.anchor.wall_utc) + s.monotonic_ns - self.anchor.monotonic_ns

    def effective_now(self) -> datetime:
        self.now()
        # Forward corrections can shorten a grant. A backward correction cannot
        # renew it. This is a local deadline clock, not external UTC attestation.
        return datetime.fromisoformat(iso(self._effective_utc_ns))

    def issue(self, *, phase: str, binding: dict, expected_remote: dict) -> Challenge:
        require(phase in ('prepare', 'refresh'), 'TIME_PHASE_INVALID')
        s = self.now()
        c = Challenge(secrets.token_hex(16), secrets.token_hex(32), phase,
                      canonical_hash(binding), dict(expected_remote), s, self.anchored_ns(s),
                      self.anchor.wall_utc, self.anchor.monotonic_ns)
        self.ledger.claim_record('d91:issued:' + c.challenge_nonce, c.digest)
        self._issued[c.challenge_nonce] = c.digest
        self._write(c.evidence_id + '_issued.json', asdict(c))
        return c

    def _write(self, name: str, value: dict) -> None:
        with (self.directory / name).open('x', encoding='utf-8') as stream:
            json.dump(value, stream, indent=2); stream.write('\n')
            stream.flush()
            import os
            os.fsync(stream.fileno())

    def accept(self, challenge: Challenge, remote: dict, *, received: LocalSample,
               document_hash: str) -> dict:
        require(self._issued.get(challenge.challenge_nonce) == challenge.digest, 'UNISSUED_OR_MODIFIED_CHALLENGE')
        # Burn even invalid attempts: failure is never a retry authorization.
        self.ledger.claim_record('d91:consumed:' + challenge.challenge_nonce, challenge.digest)
        self.ledger.claim_record('d91:evidence:' + challenge.evidence_id, challenge.digest)
        try:
            require(received.monotonic_ns >= max(self._last, challenge.send.monotonic_ns),
                    'LOCAL_MONOTONIC_REGRESSION')
            self._observe(received)
            require(remote.get('schema') == SCHEMA, 'V1_TIME_EVIDENCE_CANNOT_UPGRADE')
            require(remote.get('challenge_nonce') == challenge.challenge_nonce
                    and remote.get('evidence_id') == challenge.evidence_id
                    and remote.get('phase') == challenge.phase
                    and remote.get('binding_hash') == challenge.binding_hash, 'TIME_CHALLENGE_MISMATCH')
            for name, expected in challenge.expected_remote.items():
                require(remote.get(name) == expected, 'REMOTE_IDENTITY_MISMATCH:' + name)
            boot(remote['remote_host_boot_id'])
            require(type(remote.get('remote_worker_pid')) is int and remote['remote_worker_pid'] > 0
                    and isinstance(remote.get('remote_process_start_time'), str)
                    and remote['remote_process_start_time'] not in ('', UNKNOWN)
                    and isinstance(remote.get('remote_process_start_ticks'), str)
                    and remote['remote_process_start_ticks'].isdigit(), 'REMOTE_PROCESS_IDENTITY_UNVERIFIABLE')
            require(type(remote.get('remote_monotonic_ns')) is int and remote['remote_monotonic_ns'] >= 0,
                    'REMOTE_MONOTONIC_UNVERIFIABLE')
            require(remote.get('remote_clock_sync_status') == UNKNOWN
                    and remote.get('remote_reported_clock_offset') == UNKNOWN
                    and remote.get('remote_reported_clock_uncertainty') == UNKNOWN,
                    'CLOCK_SYNC_METADATA_MISSING')
            require(isinstance(document_hash, str) and len(document_hash) == 64
                    and all(c in '0123456789abcdef' for c in document_hash), 'TIME_DOCUMENT_HASH_MISSING')
            wall = utc_ns(remote['remote_wall_utc'])
            lo = challenge.send_anchored_utc_ns
            hi = self.anchored_ns(received)
            require(lo <= hi, 'CLOCK_ORDER_UNVERIFIABLE')
            offset = dict(lower_ns=wall-hi, upper_ns=wall-lo,
                          reference='LOCAL_ANCHORED_UTC_MONOTONIC', source='FRESH_CHALLENGE_CAUSAL_ROUNDTRIP_BOUND')
            result = dict(schema=SCHEMA, **{k: v for k, v in remote.items() if k != 'schema'},
                          local_send_wall_utc=challenge.send.wall_utc,
                          local_receive_wall_utc=received.wall_utc,
                          local_send_monotonic_ns=challenge.send.monotonic_ns,
                          local_receive_monotonic_ns=received.monotonic_ns,
                          local_host_boot_id=received.boot_id, local_clock_domain_id=received.domain_id,
                          local_wall_clock_source=received.wall_clock_source,
                          local_anchor_wall_utc=self.anchor.wall_utc,
                          local_anchor_monotonic_ns=self.anchor.monotonic_ns,
                          local_send_anchored_utc_ns=lo, local_receive_anchored_utc_ns=hi,
                          local_effective_receive_utc_ns=self._effective_utc_ns,
                          local_wall_correction_ns=utc_ns(received.wall_utc)-hi,
                          remote_clock_offset=offset, remote_clock_uncertainty=dict(bound_width_ns=hi-lo,
                              maximum_distance_from_midpoint_ns=(hi-lo+1)//2, absolute_UTC_accuracy=UNKNOWN),
                          evidence_created_at=remote['remote_wall_utc'], evidence_received_at=received.wall_utc,
                          original_document_sha256=document_hash, clock_sync_required=False,
                          raw_local_wall_used_for_cross_host_order=False, mtime_used=False)
            self._write(challenge.evidence_id + '_received.json', result)
            self._receipts[challenge.evidence_id] = canonical_hash(result)
            return result
        except BaseException as exc:
            self._write(challenge.evidence_id + '_rejected.json', dict(status='REJECTED',
                        error_type=type(exc).__name__, error=str(exc), challenge_digest=challenge.digest))
            raise

    def validate(self, receipt: dict) -> None:
        self.ledger.validate_storage()
        require(self._receipts.get(receipt.get('evidence_id')) == canonical_hash(receipt), 'TIME_RECEIPT_UNSEALED')
        path = self.directory / (receipt['evidence_id'] + '_received.json')
        require(not path.is_symlink() and path.is_file()
                and canonical_hash(json.loads(path.read_text())) == canonical_hash(receipt), 'TIME_RECEIPT_AUDIT_CHANGED')
        self.now()


def utc_order(left: dict, right: dict) -> None:
    """Only compare mapped UTC intervals with the same explicit reference basis."""
    try:
        require(left['local_clock_domain_id'] == right['local_clock_domain_id']
                and left['local_host_boot_id'] == right['local_host_boot_id']
                and left['local_anchor_wall_utc'] == right['local_anchor_wall_utc']
                and left['local_anchor_monotonic_ns'] == right['local_anchor_monotonic_ns'], 'CLOCK_ORDER_UNVERIFIABLE')
        def interval(r):
            offset = r['remote_clock_offset']
            require(offset['reference'] == 'LOCAL_ANCHORED_UTC_MONOTONIC'
                    and type(offset['lower_ns']) is int and type(offset['upper_ns']) is int
                    and offset['lower_ns'] <= offset['upper_ns'], 'CLOCK_ORDER_UNVERIFIABLE')
            value = utc_ns(r['remote_wall_utc'])
            return value-offset['upper_ns'], value-offset['lower_ns']
        a, b = interval(left), interval(right)
        require(a[1] < b[0], 'CLOCK_ORDER_UNVERIFIABLE')
    except (KeyError, TypeError, ValueError) as exc:
        raise LiveAdmissionDenied('CLOCK_ORDER_UNVERIFIABLE') from exc


def validate_pair_time(session: TimeEvidenceSession, first: dict, second: dict,
                       *, minimum_remaining_seconds: int = 3000) -> dict:
    require(type(minimum_remaining_seconds) is int and minimum_remaining_seconds == 3000,
            'ORIGINAL_IDENTITY_BUDGET_MUST_NOT_CHANGE')
    session.validate(first); session.validate(second)
    require(first['phase'] == 'prepare' and second['phase'] == 'refresh', 'TIME_PHASE_ORDER_INVALID')
    require(first['binding_hash'] == second['binding_hash'], 'TIME_BINDING_CHANGED')
    for name in ('remote_hostname', 'remote_host_boot_id', 'remote_worker_pid',
                 'remote_process_start_time', 'remote_process_start_ticks'):
        require(first[name] == second[name], 'REMOTE_IDENTITY_CHANGED:' + name)
    require(first['remote_monotonic_ns'] < second['remote_monotonic_ns'], 'REMOTE_MONOTONIC_REGRESSION')
    require(first['local_receive_monotonic_ns'] < second['local_send_monotonic_ns'], 'CLOCK_ORDER_UNVERIFIABLE')
    utc_order(first, second)
    now = session.now()
    age = now.monotonic_ns - first['local_send_monotonic_ns']
    # Earliest challenge send is deliberately conservative, including scan RTT.
    wall_age = max(0, session._effective_utc_ns-first['local_send_anchored_utc_ns'])
    age = max(age, wall_age)
    require(0 <= age <= 600*NS and 3600*NS-age >= minimum_remaining_seconds*NS,
            'TIME_EVIDENCE_STALE_OR_CANNOT_COVER_PAIR')
    return dict(status='TIME_ORDER_VERIFIED', order_basis='challenge + boot-bound remote monotonic + local monotonic + mapped UTC intervals',
                conservative_age_upper_ns=age, minimum_remaining_ns=3600*NS-age,
                original_freshness_seconds=600, original_lifetime_seconds=3600,
                original_minimum_remaining_seconds=minimum_remaining_seconds,
                NTP_sync_proven=False, absolute_UTC_accuracy=UNKNOWN, fixed_tolerance_added=False)


def schema_document() -> dict:
    """Single authoritative export schema for complete, locally bound receipts."""
    text = ('evidence_id challenge_nonce phase binding_hash remote_hostname remote_host_boot_id '
            'remote_process_start_time remote_process_start_ticks remote_wall_utc '
            'local_send_wall_utc local_receive_wall_utc local_host_boot_id local_clock_domain_id '
            'local_wall_clock_source local_anchor_wall_utc evidence_created_at evidence_received_at '
            'original_document_sha256').split()
    natural = ('remote_worker_pid remote_monotonic_ns local_send_monotonic_ns local_receive_monotonic_ns '
               'local_anchor_monotonic_ns local_send_anchored_utc_ns local_receive_anchored_utc_ns '
               'local_effective_receive_utc_ns').split()
    properties = {k:dict(type='string',minLength=1) for k in text}
    properties.update({k:dict(type='integer',minimum=0) for k in natural})
    properties.update(schema=dict(const=SCHEMA),phase=dict(enum=['prepare','refresh']),
        remote_clock_sync_status=dict(const=UNKNOWN),remote_reported_clock_offset=dict(const=UNKNOWN),
        remote_reported_clock_uncertainty=dict(const=UNKNOWN),local_wall_correction_ns=dict(type='integer'),
        clock_sync_required=dict(const=False),raw_local_wall_used_for_cross_host_order=dict(const=False),
        mtime_used=dict(const=False),remote_clock_offset=dict(type='object',additionalProperties=False,
            required=['lower_ns','upper_ns','reference','source'],properties=dict(
                lower_ns=dict(type='integer'),upper_ns=dict(type='integer'),
                reference=dict(const='LOCAL_ANCHORED_UTC_MONOTONIC'),
                source=dict(const='FRESH_CHALLENGE_CAUSAL_ROUNDTRIP_BOUND'))),
        remote_clock_uncertainty=dict(type='object',additionalProperties=False,
            required=['bound_width_ns','maximum_distance_from_midpoint_ns','absolute_UTC_accuracy'],
            properties=dict(bound_width_ns=dict(type='integer',minimum=0),
                maximum_distance_from_midpoint_ns=dict(type='integer',minimum=0),absolute_UTC_accuracy=dict(const=UNKNOWN))))
    for name in ('evidence_id','challenge_nonce','binding_hash','original_document_sha256'):
        properties[name]['pattern']='^[0-9a-f]+$'
    return dict(**{'$schema':'https://json-schema.org/draft/2020-12/schema',
                  '$id':'urn:recovery-bench:'+SCHEMA},title=SCHEMA,type='object',
                description='Raw clocks remain separate; offset is to local anchored timeline, not certified external UTC. V1 cannot upgrade.',
                required=list(properties),properties=properties,additionalProperties=False)
