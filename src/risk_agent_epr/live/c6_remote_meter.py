"""One owned, non-reconnecting SSH CPU channel. Importing performs no I/O."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import inspect
import json
import os
from pathlib import Path
import queue
import shlex
import signal
import subprocess
import threading
import time
import uuid

from risk_agent_epr.integration.context_budget import ContextMeter,ContextBlocked
from risk_agent_epr.integration.recorder import ResultRecorder,CandidateAuditFailure,error_detail
from .c6_remote_protocol import (PROTOCOL,RENDERER_VERSION,REQUEST_BYTES,RESPONSE_BYTES,STARTUP_SECONDS,
    RPC_SECONDS,MEASUREMENT_LIMIT,LIVE_LIMIT,CALIBRATION_LIMIT,encode_frame,decode_frame,digest,
    wire_hash,identity_projection,validate_measurement)
from .contracts import require


class RemoteMeterFailure(RuntimeError):
    """Infrastructure/identity error; never an ordinary context-window abstention."""


@dataclass(frozen=True)
class RemoteFixture:
    popen: object
    release_proxy: object


def program_source() -> str:
    from .c6_meter_program import remote_main
    return Path(__file__).with_name('c6_remote_protocol.py').read_text()+'\n'+inspect.getsource(remote_main)


def program_sha() -> str:
    return hashlib.sha256(program_source().encode()).hexdigest()


class RemoteMeterLease:
    def __init__(self,*,root: Path,directory: Path,spec: dict,mode: str,worker_expected_sha=None,
                 abort=lambda:None,fixture: RemoteFixture | None=None,remaining=lambda:900):
        require(mode in ('AUDIT','GATE'),'remote_meter_mode')
        require(fixture is None or type(fixture) is RemoteFixture,'remote_fixture_type')
        self.root,self.directory,self.spec = root,directory,json.loads(json.dumps(spec))
        self.mode,self.worker_expected_sha,self.abort,self.fixture = mode,worker_expected_sha,abort,fixture
        self.remaining = remaining
        self.session_id = 'cpu_'+uuid.uuid4().hex
        self.program_hash = program_sha();self.spec_hash = digest(self.spec)
        self.state = 'NEW';self.process = None;self.fatal = None;self.cleanup_errors = []
        self.sequence = 0;self.calibration_count = 0;self.live_count = 0
        self.pending = None;self.identity = None;self.hello = None;self.closed_frame = None
        self._queue = queue.Queue(maxsize=4);self._lock = threading.Lock();self._hello_seen = False
        self.records = [];self.calibration = [];self.release = None;self.reader = None
        self._transport_stderr = None
        self._stdout_log = None
        directory.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.recorder = ResultRecorder(directory)

    def _record(self,kind,value):
        self.recorder.append(kind,value)

    def _fail(self,exc):
        if self.fatal is None:
            self.fatal = exc if isinstance(exc,RemoteMeterFailure) else RemoteMeterFailure(str(exc))
            self.state = 'FAILED'
            try:self.abort()
            except BaseException as secondary:self.cleanup_errors.append(dict(phase='parent.abort',**error_detail(secondary)))
        return self.fatal

    def _read(self):
        try:
            while True:
                raw = self.process.stdout.readline(RESPONSE_BYTES+1)
                if self._stdout_log is not None:self._stdout_log.write(raw)
                if not raw:
                    if self.closed_frame is None:
                        raise RemoteMeterFailure('remote_SSH_EOF')
                    return
                frame = decode_frame(raw)
                require(frame.get('protocol') == PROTOCOL and frame.get('session_id') == self.session_id,'remote_response_session')
                kind = frame.get('type')
                if kind == 'hello':
                    require(not self._hello_seen and self.state == 'STARTING','remote_duplicate_hello')
                    self._hello_seen = True
                elif kind == 'measurement':
                    expected = self.pending
                    require(expected is not None and all(frame.get(k) == expected[k] for k in
                        ('request_id','sequence','wire_hash')),'remote_unsolicited_duplicate_or_wrong_response')
                    self.pending = None
                elif kind == 'closed':
                    require(self.closed_frame is None and self.state in ('CLOSING','FAILED'),'remote_unexpected_close')
                    self.closed_frame = frame
                elif kind == 'fatal':
                    raise RemoteMeterFailure('remote_program_failure:'+str(frame.get('error',{})))
                else:
                    raise RemoteMeterFailure('remote_unexpected_frame_type')
                self._queue.put_nowait(frame)
        except BaseException as exc:
            self._fail(exc)

    def _wait(self,seconds):
        deadline = time.monotonic()+seconds
        while time.monotonic() < deadline:
            if self.fatal is not None:raise self.fatal
            if (self.directory/'stderr.raw').stat().st_size > 1024*1024:
                raise self._fail(RemoteMeterFailure('remote_stderr_limit'))
            try:return self._queue.get(timeout=min(.1,max(.001,deadline-time.monotonic())))
            except queue.Empty:
                if self.process.poll() is not None:
                    raise self._fail(RemoteMeterFailure('remote_process_exited_without_response'))
        raise self._fail(RemoteMeterFailure('remote_response_timeout'))

    def start(self):
        require(self.state == 'NEW','remote_channel_start_replayed')
        try:
            from risk_agent.intervention.standing_preflight import SSH_SOURCE
            command = list(json.loads((self.root/SSH_SOURCE).read_bytes())['ssh_argv'])
            if self.fixture is None or self.spec.get('ssh_source_sha256') is not None:
                require(hashlib.sha256((self.root/SSH_SOURCE).read_bytes()).hexdigest() == self.spec['ssh_source_sha256'],
                        'remote_SSH_argv_source_changed')
            require(command[-2] == 'risk-agent-remote' and not any(a in command for a in ('-L','-R','-D','-N')) and
                all(a in command for a in ('BatchMode=yes','StrictHostKeyChecking=yes','ClearAllForwardings=yes',
                    'ConnectionAttempts=1','ConnectTimeout=15','PasswordAuthentication=no','IdentitiesOnly=yes')),'remote_reviewed_SSH_scope')
            command[command.index('-E')+1] = str(self.directory/'ssh_client.log')
            settings = dict(session_id=self.session_id,spec=self.spec,program_sha256=self.program_hash,
                            mode=self.mode,worker_expected_sha=self.worker_expected_sha)
            source = program_source()+'\nremote_main('+repr(settings)+')\n'
            command[-1] = shlex.quote(self.spec['python'])+' -I -B -u -c '+shlex.quote(source)
            self.launch_sha = hashlib.sha256(source.encode()).hexdigest()
            self._record('channel_start',dict(session_id=self.session_id,spec_sha256=self.spec_hash,
                program_sha256=self.program_hash,launch_sha256=self.launch_sha,ssh_attempts=1,
                automatic_reconnect=0,mode=self.mode,synthetic_fixture=self.fixture is not None))
            self._transport_stderr = (self.directory/'stderr.raw').open('xb')
            self._stdout_log = (self.directory/'stdout.raw').open('xb',buffering=0)
            self.state = 'STARTING'
            self._startup_deadline = time.monotonic()+STARTUP_SECONDS
            factory = self.fixture.popen if self.fixture else subprocess.Popen
            self.process = factory(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self._transport_stderr,
                                   start_new_session=True)
            self.reader = threading.Thread(target=self._read,name='c6-remote-cpu-reader',daemon=True);self.reader.start()
            hello = self._wait(min(STARTUP_SECONDS,self.remaining()))
            expected = dict(tokenizer_identity_hash=digest(identity_projection(self.spec)),
                chat_template_sha256=self.spec['chat_template_sha256'],content_format='string',context_window=8192,
                versions=self.spec['versions'],python_version=self.spec['python_version'],
                renderer_version=RENDERER_VERSION,renderer_program_sha256=self.program_hash)
            require(hello['type'] == 'hello' and hello['spec_sha256'] == self.spec_hash and hello['mode'] == self.mode
                and all(hello['identity'].get(k) == v for k,v in expected.items()) and
                hello['loaded']['files'] == self.spec['files'] and hello['loaded']['tokenizer_class'] == 'Qwen2Tokenizer'
                and hello['loaded']['CUDA_initialized'] is False and
                hello['loaded']['model_calls'] == hello['loaded']['http_requests'] == hello['loaded']['model_weights_read'] == 0,
                'remote_handshake_identity_mismatch')
            require(self.worker_expected_sha in (None,hello['identity']['worker_process_identity_sha256']),
                    'remote_handshake_worker_mismatch')
            self.hello = hello;self.identity = hello['identity'];self._identity_seal = digest(hello)
            self._record('channel_hello',hello);self.state = 'CALIBRATING'
            return self
        except BaseException as exc:
            raise self._fail(exc) from exc

    def check(self):
        if self.fatal is not None:raise self.fatal
        try:
            require(self.state in ('CALIBRATING','READY') and self.process is not None and self.process.poll() is None,
                    'remote_channel_not_live')
            require(self.hello is not None and digest(self.hello) == self._identity_seal and
                self.identity == self.hello['identity'] and program_sha() == self.program_hash
                and digest(self.spec) == self.spec_hash,'remote_channel_identity_or_program_changed')
            require(self.remaining() > 0,'remote_meter_parent_wall_exhausted')
        except BaseException as exc:raise self._fail(exc) from exc

    def measure(self,wire,*,purpose='live'):
        with self._lock:
            try:
                self.check()
                require(purpose in ('calibration','live'),'remote_measure_purpose')
                if purpose == 'calibration':
                    require(time.monotonic() < self._startup_deadline,'remote_calibration_startup_deadline')
                if purpose == 'live':
                    require(self.state == 'READY' and self.live_count < LIVE_LIMIT,'remote_live_not_ready_or_exhausted')
                    self.live_count += 1
                else:
                    require(self.state == 'CALIBRATING' and self.calibration_count < CALIBRATION_LIMIT,
                            'remote_calibration_exhausted')
                    self.calibration_count += 1
                self.sequence += 1
                require(self.sequence <= MEASUREMENT_LIMIT,'remote_measurement_quota_exhausted')
                # Deep-copy using order-preserving JSON; never sort nested tool keys.
                wire = json.loads(json.dumps(wire,ensure_ascii=False,allow_nan=False))
                request = dict(protocol=PROTOCOL,type='measure',session_id=self.session_id,sequence=self.sequence,
                    request_id=self.session_id+':'+str(self.sequence),wire_hash=wire_hash(wire),wire=wire,purpose=purpose)
                encoded = encode_frame(request);require(len(encoded) <= REQUEST_BYTES,'remote_request_frame_limit')
                self._record('measurement_request',request)
                self.pending = request;started = time.monotonic()
                self.process.stdin.write(encoded);self.process.stdin.flush()
                timeout = min(RPC_SECONDS,self.remaining())
                if purpose == 'calibration':timeout = min(timeout,self._startup_deadline-time.monotonic())
                response = self._wait(timeout)
                validate_measurement(response,request,self.identity)
                self.check()
                row = dict(request=request,response=response,elapsed_seconds=time.monotonic()-started)
                self._record('measurement_response',row);self.records.append(row)
                return response
            except BaseException as exc:raise self._fail(exc) from exc

    def calibrate(self,jobs):
        require(len(jobs) == CALIBRATION_LIMIT,'remote_17_calibration_jobs_required')
        for job in jobs:
            response = self.measure(job['wire'],purpose='calibration')
            if job['expected'] is not None and response['prompt_tokens'] != job['expected']:
                raise self._fail(RemoteMeterFailure('remote_calibration_mismatch:'+job['name']))
            if self.fixture is None:
                for field in ('token_ids_sha256','rendered_utf8_sha256'):
                    if 'expected_'+field in job and response[field] != job['expected_'+field]:
                        raise self._fail(RemoteMeterFailure('remote_calibration_ID_or_render_hash:'+job['name']))
            self.calibration.append(dict(name=job['name'],expected=job['expected'],**response))
        self.check();self.state = 'READY'
        self._record('calibration_complete',dict(records=self.calibration,new_wire_lookup_used=False))
        return self

    def close(self):
        if self.state == 'CLOSED':return
        failure = CandidateAuditFailure();old_fatal = self.fatal
        if old_fatal is not None:failure.set_primary(old_fatal,'remote.channel')
        try:
            if self.process is not None and self.process.poll() is None and self.fatal is None:
                self.state = 'CLOSING'
                self.process.stdin.write(encode_frame(dict(protocol=PROTOCOL,type='close',session_id=self.session_id,
                                                           measurements=self.sequence)))
                self.process.stdin.flush()
                frame = self._wait(5)
                require(frame['type'] == 'closed' and frame['measurements'] == self.sequence and frame['clean'] is True
                    and frame['child_reaped'] is True and frame['temporary_directory_removed'] is True
                    and frame['primary_exception'] is None and frame['secondary_errors'] == [],'remote_cleanup_not_confirmed')
                require(self.process.wait(timeout=5) == 0,'remote_SSH_exit_failed')
                if not self.fixture:
                    log = (self.directory/'ssh_client.log').read_text(errors='replace')
                    require('using "publickey"' in log and 'Exit status 0' in log,'remote_SSH_auth_or_exit_unproved')
            else:
                require(False,'remote_clean_shutdown_unconfirmed')
        except BaseException as exc:failure.attempt('remote.close',lambda:(_ for _ in ()).throw(exc))
        finally:
            def reap():
                if self.process is None:return
                if self.process.poll() is None:
                    if self.fixture:self.process.terminate()
                    else:os.killpg(self.process.pid,signal.SIGTERM)
                    try:self.process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        if self.fixture:self.process.kill()
                        else:os.killpg(self.process.pid,signal.SIGKILL)
                        self.process.wait(timeout=5)
                for stream in (self.process.stdin,self.process.stdout):
                    if stream is not None:stream.close()
            failure.attempt('remote.SSH.reap',reap)
            if self.reader is not None:self.reader.join(timeout=1)
            if self._stdout_log is not None:self._stdout_log.close()
            if self._transport_stderr is not None:self._transport_stderr.close()
            def proxy():
                from risk_agent.intervention.standing_preflight import StandingPreflight
                release = self.fixture.release_proxy if self.fixture else StandingPreflight._release_proxy
                self.release = release((self.directory/'stderr.raw').read_bytes())
                require(self.release.get('released') is True,'remote_proxy_cleanup_failed')
            failure.attempt('remote.proxy.release',proxy)
            self.cleanup_errors.extend(failure.audit_errors)
            if failure.audit_errors or old_fatal is not None:
                self._fail(failure.original or old_fatal)
            else:self.state = 'CLOSED'
            failure.attempt('persist:remote_channel_release',lambda:self._record('channel_release',self.receipt()))
            self.cleanup_errors.extend(e for e in failure.audit_errors if e not in self.cleanup_errors)
            failure.raise_if_failed()

    def receipt(self):
        return dict(schema='p2_d10c6_remote_channel_receipt_v1',state=self.state,closed=self.state == 'CLOSED',
            session_id=self.session_id,identity=self.identity,hello=self.hello,calibration=self.calibration,
            worker_expected_sha=self.worker_expected_sha,spec_sha256=self.spec_hash,
            measurements=self.sequence,calibration_count=self.calibration_count,live_count=self.live_count,
            measurement_records=self.records,ssh_attempts=int(self.process is not None),automatic_reconnect=0,
            release=self.release,closed_frame=self.closed_frame,cleanup_errors=list(self.cleanup_errors),
            fatal_error=error_detail(self.fatal) if self.fatal else None,synthetic_fixture=self.fixture is not None,
            program_sha256=self.program_hash,launch_sha256=getattr(self,'launch_sha',None),
            independent_server_attestation=False,research_dataset_eligible=False)


class RemoteContextMeter:
    """RPC failures propagate as infrastructure; ContextMeter handles valid counts only."""
    def __init__(self,lease: RemoteMeterLease):
        require(lease.state == 'READY','remote_meter_calibration_required')
        self.lease = lease;self.identity = lease.identity['tokenizer_identity_hash']
        self.historical_identity_verified = True;self.calibration_verified = True
        self.measurement_evidence = None
        self.calibration_records = tuple((r['wire_hash'],r['expected'],r['prompt_tokens']) for r in lease.calibration[:12])

    def inspect(self,wire):
        if wire.get('max_tokens') != 1024:
            raise ContextBlocked(dict(identity=self.identity,wire_hash=wire_hash(wire),context_window=8192,
                prompt_limit=6656,output_reserve=1024,safety_margin=512,prompt_tokens=None,
                reason='output_reserve_mismatch',remote_request_id=None))
        response = self.lease.measure(wire)
        meter = ContextMeter(self.identity,lambda _:response['prompt_tokens'],historical_identity_verified=True,
                             calibration_verified=True,calibration_records=self.calibration_records)
        remote = dict(remote_request_id=response['request_id'],remote_sequence=response['sequence'],
                      remote_session_id=response['session_id'],remote_measurement=response)
        try:return {**meter.inspect(wire),**remote}
        except ContextBlocked as exc:
            raise ContextBlocked({**exc.receipt,**remote}) from exc
