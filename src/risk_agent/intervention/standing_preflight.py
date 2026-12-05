"""Bounded read-only freshness checks at approved experiment boundaries.

No tunnels, service management, failover, completion requests or network retry.
Each attempt is charged durably before creating a process/client. The original
strict SSH evidence verifier and B0 TLS/HTTP adapter validate the results.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import time

from .live_gate_authorization import LiveAdmissionDenied, _date
from .live_preflight import require_clean_worktree
from .model_backed_runner import publish_manifest, write_json
from .standing_authorization import DurableQuota, load_standing_grant

SSH_SOURCE = ('runs/phase2_live_launch/'
    'engineering_pilot_attempt2_20261204_201432_222740d2/live_ssh_audit.json')


class StandingPreflight:
    def __init__(self, *, root: Path, output: Path, settings, bindings: list,
                 approval_reference: str) -> None:
        self.root, self.output, self.settings = root, output, settings
        self.grant = load_standing_grant(root, approval_reference=approval_reference)
        self.reference = approval_reference
        require_clean_worktree(root)
        from .user_confirmed_admission import _open_local_ledger
        self.ledger = _open_local_ledger()
        self.ledger.claim_record(hashlib.sha256((self.reference + ':standing_preflight').encode()).hexdigest(),
            hashlib.sha256(str(output.resolve()).encode()).hexdigest())
        output.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.quota = DurableQuota(output / 'preflight_quota.json',
            limits={'ssh': self.grant['preflight']['maximum_ssh_attempts'],
                    'get': self.grant['preflight']['maximum_models_gets']}, scope=self.reference + ':preflight')
        self.bindings = {}
        for binding in bindings:
            self.bindings.setdefault(binding.record['worker_id'], binding)
        if set(self.bindings) != {'worker-0', 'worker-1'}:
            raise LiveAdmissionDenied('both_original_worker_bindings_required')
        self.cache: dict[str, dict] = {}

    def __call__(self, binding, contract: dict) -> dict:
        worker = binding.record['worker_id']
        if worker not in self.bindings:
            raise LiveAdmissionDenied('preflight_unregistered_worker')
        required = contract['limits']['maximum_wall_time']
        return self.ensure(worker, required_seconds=required)

    def ensure(self, worker: str, *, required_seconds: float = 0) -> dict:
        """A freshness refresh is a pre-registered check, never a failure retry."""
        require_clean_worktree(self.root)
        self.ledger.validate_storage()
        if self.quota.receipt()['stopped']:
            raise LiveAdmissionDenied('preflight_already_stopped_no_retry')
        # The CP duration comes from the exact frozen contract, not the rounded
        # first-Pilot value. CP 02 legitimately reserves 2695.734703824157 s.
        # Evidence has a separate frozen 3600 s lifetime; refresh below accounts
        # for its current age before admitting the complete CP reservation.
        if (worker not in self.bindings or isinstance(required_seconds, bool)
                or not isinstance(required_seconds, (int,float))
                or not math.isfinite(required_seconds) or not 0 <= required_seconds < 3600):
            raise LiveAdmissionDenied('preflight_worker_or_required_validity_out_of_scope')
        cache = self.cache.setdefault(worker, {})
        now = datetime.now(timezone.utc)
        try:
            metadata = cache.get('metadata')
            if (metadata is None or (now - _date(metadata['observed_at'])).total_seconds() > 600
                    or (now - _date(metadata['observed_at'])).total_seconds() + required_seconds >= 3600):
                cache.update(self._ssh(worker))
            receipt = cache.get('b0')
            if receipt is None or (datetime.now(timezone.utc) - _date(receipt['completed_at'])).total_seconds() > 3600:
                cache.update(self._get(worker))
            return {'b0_receipt': cache['b0_bytes'], 'server_evidence': cache['server_evidence']}
        except BaseException as exc:
            self.quota.stop()
            for directory in self.output.iterdir():
                if directory.is_dir() and not (directory/'artifact_manifest.json').exists():
                    publish_manifest(directory)
            write_json(self.output / 'preflight_stop.json', {
                'status': 'BLOCKED_NO_AUTOMATIC_RETRY', 'worker_id': worker,
                'error_type': type(exc).__name__,
                'reason': str(exc) if isinstance(exc, LiveAdmissionDenied) else 'see private exception evidence',
                'automatic_retries': 0, 'worker_failover': False})
            raise

    def _next(self, kind: str, worker: str) -> Path:
        before = self.quota.receipt()
        identity = f'{len(before["claims"]):03d}_{worker}_{kind}'
        self.quota.reserve(identity, {'ssh': int(kind == 'ssh'), 'get': int(kind == 'get')})
        out = self.output / identity
        out.mkdir(mode=0o700, exist_ok=False)
        return out

    def _ssh(self, worker: str) -> dict:
        from .user_confirmed_admission import make_user_server_evidence
        out = self._next('ssh', worker)
        original = (self.root / SSH_SOURCE).read_bytes()
        command = list(json.loads(original)['ssh_argv'])
        command[command.index('-E') + 1] = str(out / 'ssh_client.log')
        command[-1] = f'python3 - --worker-id {worker} --engineering-pilot'
        if (command[-2] != 'risk-agent-remote' or command[0] != 'ssh'
                or any(flag in command for flag in ('-L', '-R', '-D', '-N'))
                or not all(x in command for x in ('BatchMode=yes', 'StrictHostKeyChecking=yes',
                    'ClearAllForwardings=yes', 'ConnectionAttempts=1', 'ConnectTimeout=15',
                    'PasswordAuthentication=no', 'IdentitiesOnly=yes'))):
            raise LiveAdmissionDenied('reviewed_SSH_command_changed')
        code = (self.root / 'scripts/collect_worker1_identity.py').read_bytes()
        audit = {'evidence_role': 'live_read_only_ssh_collection', 'user_approval_reference': self.reference,
            'ssh_attempts': 1, 'remote_commands': 1, 'automatic_retries': 0, 'tunnels_created': 0,
            'batch_mode': True, 'strict_host_key_checking': True, 'clear_all_forwardings': True,
            'HTTP_requests': 0, 'Qwen_calls': 0, 'GPU_modifications': 0, 'vllm_modifications': 0,
            'engineering_pilot_only': True, 'research_dataset_eligible': False,
            'collector_sha256': hashlib.sha256(code).hexdigest(), 'ssh_argv': command,
            'argv_source_sha256': hashlib.sha256(original).hexdigest(), 'timeout_seconds': 120,
            'started_at': datetime.now(timezone.utc).isoformat(), 'worker_id': worker}
        started = time.monotonic()
        process = None
        stdout = stderr = b''
        try:
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, start_new_session=True)
            audit['local_ssh_pid'] = process.pid
            try:
                stdout, stderr = process.communicate(input=code, timeout=120)
            except subprocess.TimeoutExpired:
                audit['local_timeout'] = True
                os.killpg(process.pid, signal.SIGTERM)
                try: stdout, stderr = process.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    stdout, stderr = process.communicate(timeout=5)
        finally:
            if process is not None and process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try: stdout, stderr = process.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    stdout, stderr = process.communicate(timeout=5)
            (out / 'server_metadata.stdout').write_bytes(stdout)
            (out / 'ssh.stderr').write_bytes(stderr)
            audit.update(ssh_exit_code=process.returncode if process else None,
                ssh_process_reaped=process is not None and process.poll() is not None,
                stdout_sha256=hashlib.sha256(stdout).hexdigest(), stderr_sha256=hashlib.sha256(stderr).hexdigest(),
                elapsed_seconds=time.monotonic()-started, ended_at=datetime.now(timezone.utc).isoformat())
            write_json(out / 'ssh_audit.json', audit)
            # This local-only check addresses precisely the Windows proxy we own.
            try:
                release = self._release_proxy(stderr)
            except BaseException as exc:
                release = {'released':False, 'error_type':type(exc).__name__,
                    'other_processes_touched':False}
            write_json(out / 'resource_release.json', release)
        try:
            if audit['ssh_exit_code'] != 0:
                raise LiveAdmissionDenied('SSH_FAILED_STOP_NO_RETRY:' + str(audit['ssh_exit_code']))
            if release['released'] is not True:
                raise LiveAdmissionDenied('owned_SSH_proxy_release_unconfirmed')
            log = (out / 'ssh_client.log').read_text(errors='replace')
            if 'using "publickey"' not in log or 'Exit status 0' not in log:
                raise LiveAdmissionDenied('SSH_public_key_authentication_or_exit_evidence_missing')
            evidence = make_user_server_evidence(root=self.root, settings=self.settings, raw_metadata=stdout,
                ssh_audit=audit, worker_id=worker, allow_unknown_vllm_version=True)
            (out / 'server_evidence.json').write_bytes(evidence)
            return {'metadata': json.loads(stdout), 'server_evidence': evidence}
        finally:
            publish_manifest(out)

    @staticmethod
    def _release_proxy(stderr: bytes) -> dict:
        match = re.search(rb'RISK_WINDOWS_TCP_PROXY pid=(\d+) start=([^\s]+)', stderr)
        if not match:
            return {'released': False, 'reason': 'owned_proxy_receipt_missing', 'other_processes_touched': False}
        pid = int(match[1]); start = match[2].decode('ascii')
        if not re.fullmatch(r'[0-9T:.+Z-]+', start):
            return {'released': False, 'reason': 'invalid_proxy_start_receipt', 'other_processes_touched': False}
        script = (f"$p=Get-Process -Id {pid} -ErrorAction SilentlyContinue; "
            "if ($null -eq $p) { [Console]::WriteLine('OWNED_PROXY_EXITED') } else { "
            "$s=$p.StartTime.ToUniversalTime().ToString('o'); "
            f"if ($s -eq '{start}') {{ Stop-Process -Id {pid} -ErrorAction Stop; "
            "[Console]::WriteLine('OWNED_PROXY_TERMINATED') } else { [Console]::WriteLine('PID_REUSED_NO_ACTION') } }")
        result = subprocess.run(['/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe',
            '-NoProfile', '-NonInteractive', '-Command', script], capture_output=True, timeout=15)
        status = result.stdout.decode(errors='replace').strip()
        return {'local_only': True, 'owned_proxy_pid': pid, 'owned_start_time': start,
            'exit_code': result.returncode, 'status': status, 'other_processes_touched': False,
            'released': result.returncode == 0 and status in (
                'OWNED_PROXY_EXITED', 'OWNED_PROXY_TERMINATED', 'PID_REUSED_NO_ACTION')}

    def _get(self, worker: str) -> dict:
        from .live_experiment_launch import execute_b0
        from .user_confirmed_admission import make_user_envelope
        out = self._next('get', worker)
        reference = self.reference + ':' + out.name
        binding = self.bindings[worker]
        envelope = make_user_envelope(root=self.root, binding=binding, settings=self.settings,
            scope='GATE_B0_MODELS_PREFLIGHT', approval_reference=reference)
        receipt = execute_b0(root=self.root, binding=binding, settings=self.settings,
            approval=envelope.proof, output=out, approval_reference=reference, approval_mode='user-confirmed')
        return {'b0': receipt, 'b0_bytes': (out / 'b0_live_preflight.json').read_bytes()}
