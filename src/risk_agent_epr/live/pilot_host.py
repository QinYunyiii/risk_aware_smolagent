"""One finite approval, a fixed ordered cohort and one owned local forward."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import time
import uuid

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_preflight import git_head, require_clean_worktree, tls_metadata
from risk_agent.intervention.model_backed_runner import write_json
from risk_agent.intervention.standing_preflight import StandingPreflight
from risk_agent.intervention.trusted_operator_verifier import canonical_bytes
from risk_agent.intervention.user_confirmed_admission import MODE, _open_local_ledger, witness_c6_user_message
from risk_agent_d93.connection import worker0_repair_argv, validate_process
from risk_agent_epr.integration.recorder import CandidateAuditFailure
from .c6_host import terminal_confirmation
from .c6_offline import read
from .c6_remote_proposal import validate_remote_evidence
from .contracts import D11, D13B, D13C, D13CR1, D13CR2, D14, D15, D17, D18, D19, timed_pilot, pilot_protocol, bindings, receipt_scope, require, sha
from . import pilot_delegation
from .pilot import checked_size, pilot_size, select
from .pilot_analysis import aggregate, audit_member
from .runner import execute_live


_ACTIVE = ContextVar("pilot_current_admission", default=None)


def require_active_member(root, manifest, raw_manifest, grant, witness, *, protocol=D11) -> None:
    """A witness alone cannot launch a member outside its batch turn."""
    require(pilot_protocol(protocol), "pilot_protocol")
    active = _ACTIVE.get()
    require(active is not None and active[0] is witness and active[1] == receipt_scope(grant)
            and active[2] == manifest["slot"] and raw_manifest == (root/protocol.manifest).read_bytes()
            and manifest == select(read(root/protocol.manifest), grant["run_id"]), "pilot_not_current_slot")


def _listening() -> bool:
    return any(row.split()[1] == "0100007F:1F40" and row.split()[3] == "0A"
               for row in Path("/proc/net/tcp").read_text().splitlines()[1:])


def _argv(root: Path, folder: Path) -> list[str]:
    argv = worker0_repair_argv(root)
    # Retain a foreground process handle. No multiplexing or background daemon.
    argv.remove("-f")
    argv.remove("-M")
    index = argv.index("-S")
    del argv[index:index+2]
    argv[argv.index("-E")+1] = str(folder/"forward.log")
    require(argv.count("-L") == 1 and argv[argv.index("-L")+1] == "127.0.0.1:8000:127.0.0.1:8000"
            and all(opt in argv for opt in ("-N", "-T", "ConnectionAttempts=1", "BatchMode=yes",
                    "IdentitiesOnly=yes", "StrictHostKeyChecking=yes", "ForwardAgent=no",
                    "PasswordAuthentication=no", "KbdInteractiveAuthentication=no",
                    "PreferredAuthentications=publickey", "ExitOnForwardFailure=yes")), "pilot_forward_scope")
    return argv


def prepare(root: Path, *, protocol=D11) -> tuple:
    require(pilot_protocol(protocol), "pilot_protocol")
    require_clean_worktree(root)
    batch = read(root/protocol.manifest)
    require("slot" not in batch and checked_size(batch) == pilot_size(protocol.stage), "pilot_whole_roster")
    validate_remote_evidence(root, batch, read(root/protocol.acceptance), protocol=protocol)
    if protocol is D19:
        require("delegation_sha256" in batch["entry"], "d19_one_batch_delegation_required")
    if "delegation_sha256" in batch["entry"]:
        pilot_delegation.validate_live_policy(root, batch, protocol, sha(root/protocol.manifest))
    settings = RemoteModelSettings.from_yaml(root/"configs/remote_model_continue_v2_2.yaml")
    require(bool(settings.resolve_api_key()), "pilot_local_credentials")
    tls_metadata(settings)
    folder = root/batch["private_output"]
    require(not folder.exists() and folder.resolve() == folder and not _listening(), "pilot_output_or_port_in_use")
    require(shutil.disk_usage(root).free > 2*1024**3, "pilot_disk")
    return batch, _argv(root, folder), git_head(root), sha(root/protocol.manifest)


def _confirmed(root, batch, head, manifest_sha, event, reference, *, protocol=D11):
    settings = RemoteModelSettings.from_yaml(root/"configs/remote_model_continue_v2_2.yaml")
    origin = time.monotonic_ns()
    start = datetime.now(timezone.utc)
    end = start + timedelta(seconds=batch["proposed_grant_validity_seconds"])
    delegated = "delegation_sha256" in batch["entry"]
    if delegated:
        from risk_agent.intervention.user_confirmed_admission import witness_delegated_pilot
        require(event is None, "delegation_not_terminal")
        pilot_delegation.validate_live_policy(root, batch, protocol, manifest_sha)
        event_sha = pilot_delegation.event_hash(batch, head, manifest_sha, reference, start.isoformat(), end.isoformat())
    else:
        event_id = "user:tty:" + uuid.uuid4().hex
        require(event == f"批准执行 {protocol.stage} {head} {manifest_sha} {reference}", "pilot_confirmation")
        event_sha = hashlib.sha256(event.encode()).hexdigest()
    grants = {}
    for row in batch["roster"]:
        member = select(batch, row["run_id"])
        grant = dict(bindings(member, manifest_sha, head, settings, protocol=protocol),
                     reference=reference, nonce=secrets.token_hex(32), issued_at=start.isoformat(),
                     expires_at=end.isoformat(), evidence_role=pilot_delegation.MODE if delegated else MODE)
        if delegated:
            witness = witness_delegated_pilot(root=root, batch=batch, grant=grant, protocol=protocol)
        else:
            witness = witness_c6_user_message(user_message=event, user_event_id=event_id, final_head=head,
                manifest_sha256=manifest_sha, approval_reference=reference, scope_hash=receipt_scope(grant),
                issued_at=grant["issued_at"], expires_at=grant["expires_at"], protocol=protocol)
        grants[row["run_id"]] = (grant, witness)
    scope = dict(head=head, manifest_sha256=manifest_sha, issued_at=start.isoformat(), expires_at=end.isoformat(),
                 event_sha256=event_sha, source=pilot_delegation.SOURCE if delegated else "controlling_terminal",
                 reference=reference, grants={name: receipt_scope(g) for name, (g, _) in grants.items()})
    if delegated:
        scope["delegation_sha256"] = batch["entry"]["delegation_sha256"]
    if timed_pilot(protocol):
        scope["issued_monotonic_ns"] = origin
    return grants, scope


def _owned(child, argv, folder):
    deadline = time.monotonic()+30
    while child.poll() is None and time.monotonic() < deadline:
        log = folder/"forward.log"
        if log.is_file() and 'using "publickey"' in log.read_text(errors="replace") and _listening():
            stat = Path("/proc", str(child.pid), "stat").read_text()
            record = dict(worker_id="worker-0", command=argv, ssh_connection_attempts=1,
                          automatic_retries=0, master_pid=child.pid,
                          process_start_ticks=stat[stat.rindex(")")+2:].split()[19])
            write_json(folder/"owned.json", validate_process(record, expected=argv))
            return record
        time.sleep(.2)
    raise RuntimeError("pilot_forward_not_established")


def _release(child, folder: Path, failures: CandidateAuditFailure) -> None:
    def terminate():
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=15)

    failures.attempt("owned_forward", terminate)
    proxy = failures.attempt("owned_proxy", lambda: StandingPreflight._release_proxy((folder/"forward.stderr").read_bytes()))
    released = bool(proxy and proxy["released"] and child.poll() is not None and not _listening())
    failures.attempt("persist:closed", lambda: write_json(folder/"closed.json",
        dict(released=released, proxy=proxy, forward_ssh=1, automatic_retries=0)))
    failures.attempt("release_check", lambda: require(released, "pilot_release_unconfirmed"))


def sequence(batch, folder, dispatch, verify):
    """Admit a slot only after the preceding sealed evidence passed reconciliation."""
    size = checked_size(batch)
    rows = []
    for slot, spec in enumerate(batch["roster"], 1):
        require(spec["slot"] == slot <= size, "pilot_slot_order")
        if batch.get("stage")==D19.stage:
            from .d19_roster import time_check
            time_check(read(folder/"scope.json"),preflight=True)
        write_json(folder/f"start_{slot:02d}.json", dict(slot=slot, run_id=spec["run_id"], attempt=1))
        dispatch(spec)
        row = verify(spec)
        rows.append(row)
        aggregate(batch, rows)
        write_json(folder/f"audit_{slot:02d}.json", row)
        print(f"已审计 {slot}/{size}，结果 {row['labels'] or 'NO_ELIGIBLE_CHECKPOINT'}", flush=True)
    require(len(rows) == size, "pilot_short_batch")
    return aggregate(batch, rows)


def run(root: Path, *, protocol=D11) -> dict:
    os.umask(0o077)
    batch, argv, head, manifest_sha = prepare(root, protocol=protocol)
    folder = root/batch["private_output"]
    reference = protocol.approval_prefix + uuid.uuid4().hex[:16]
    expected = f"批准执行 {protocol.stage} {head} {manifest_sha} {reference}"
    size = checked_size(batch)
    limits = batch["batch_limits"]
    prompt = (
        f"{protocol.stage} 单次多任务工程实验。仅确认共享基础设施。\n"
        f"{size} 个新实例串行，每项 1 个 Source，合格后 CONTINUE → EPR → REPLAN。\n"
        f"自部署 worker-0，临时转发 1 条，身份 SSH 最多 {limits['identity_ssh']} 次，"
        f"CPU 计量 SSH 最多 {limits['cpu_ssh']} 条，GET 最多 {limits['GET']} 次。\n"
        f"校验权重合计只读最多 {limits['weight_read_bytes']} 字节。最多 {limits['model_requests']} 次生成、"
        f"{limits['joint_tokens']} Token、{limits['wall_seconds']} 秒任务时间。\n"
        "严格 TLS 和主机密钥检查，不改动 GPU 或 vLLM。无重试、替换、重连。\n"
        "授权将一次性消费，预检失败也不能复用。按 Ctrl+C 取消。\n"
        f"批次 {batch['batch_id']}，请保持此窗口打开。")
    if protocol is D19:
        prompt = prompt.replace("合格后 CONTINUE → EPR → REPLAN","系统项 A/C/B，机制项 C/D/E")
    if timed_pilot(protocol):
        from .pilot_clock import WAIT_SECONDS
        prompt += f"\n确认后本地等待 {WAIT_SECONDS} 秒再检查 UTC，校验通过才建立连接。"
    if protocol is D13B:
        prompt += (f"\n前 16 项平衡复现，后 8 项均值专项。整批授权有效期为 "
                   f"{batch['proposed_grant_validity_seconds']} 秒，含预检，任务时间之和不延长授权。")
    if protocol is D13C:
        prompt += (f"\n限原 D13-B 未启动的第 5–24 项，前 12 项平衡复现，后 8 项均值专项。"
                   f"授权有效期 {batch['proposed_grant_validity_seconds']} 秒，含预检，不续期。")
    if protocol in (D15, D17, D18):
        prompt += ("\n24 项首次公开工具错误采样。过滤第 1、2 次超时与 503 各 6 项。"
                   "整批授权 18000 秒，含预检，不续期。")
    if protocol is D14:
        prompt += ("\n24 个全新实例，首次读取超时、503、无进展各 8 项。两组各 12 项。"
                   "整批授权 18000 秒，含预检，不续期。")
    if protocol is D13CR2:
        prompt += ("\n仅原 D13-C-R1 未启动的第 2–19 项。分组为 2、8、8，第一组不平衡。"
                   "整批授权 18000 秒，含预检，不续期。")
    if protocol is D13CR1:
        prompt += ("\n仅原 D13-C 未启动的第 2–20 项。分组为 3、8、8，第一组不平衡。"
                   "整批授权 18000 秒，含预检，不续期。")
    delegated = "delegation_sha256" in batch["entry"]
    if delegated:
        print(f"{protocol.stage} 本机项目委托，批次 {batch['batch_id']}，{size} 项串行，"
              f"最多 {limits['model_requests']} 次生成。", flush=True)
    event = None if delegated else terminal_confirmation(prompt, expected)
    require(prepare(root, protocol=protocol) == (batch, argv, head, manifest_sha), "pilot_delivery_changed")
    grants, scope = _confirmed(root, batch, head, manifest_sha, event, reference, protocol=protocol)
    folder.mkdir(parents=True, exist_ok=False, mode=0o700)
    write_json(folder/"scope.json", scope)
    failures = CandidateAuditFailure()
    child = None
    try:
        ledger = _open_local_ledger()
        if protocol in (D14, D15, D17, D18, D19) and delegated:
            ledger.claim_record(protocol.namespace + ":delegation:" + scope["delegation_sha256"], canonical_hash(scope))
        ledger.claim_record(protocol.namespace+":batch:"+batch["batch_id"], canonical_hash(scope))
        ledger.claim_record(protocol.namespace+":approval:"+reference, canonical_hash(scope))
        if timed_pilot(protocol):
            from .pilot_clock import observe_clock, check_clock
            observation = observe_clock(scope)
            write_json(folder/"preconnect_clock.json", observation)
            check_clock(scope, observation)
            ledger.claim_record(protocol.namespace+":clock:"+batch["batch_id"], canonical_hash(observation))
        if delegated:
            pilot_delegation.validate_live_policy(root, batch, protocol, manifest_sha)
        with (folder/"forward.stderr").open("xb") as err:
            child = subprocess.Popen(argv, env={k:v for k,v in os.environ.items() if k != "RISK_AGENT_API_KEY"},
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err, start_new_session=True)
        record = _owned(child, argv, folder)

        def dispatch(spec):
            if delegated:
                require(pilot_delegation.active_policy(root, protocol.stage) == scope["delegation_sha256"], "pilot_delegation_changed")
            require(child.poll() is None and validate_process(record, expected=argv)["owned"], "pilot_forward_lost")
            require(shutil.disk_usage(root).free > 2*1024**3, "pilot_disk")
            grant, witness = grants.pop(spec["run_id"])
            require(scope["grants"][spec["run_id"]] == receipt_scope(grant), "pilot_grant_changed")
            print(f"正在预检并执行 {spec['slot']}/{size}。", flush=True)
            token = _ACTIVE.set((witness, receipt_scope(grant), spec["slot"]))
            try:
                with (folder/f"task_{spec['slot']:02d}.log").open("x") as out, redirect_stdout(out), redirect_stderr(out):
                    execute_live(root=root, grant_bytes=canonical_bytes(grant), confirmation_witness=witness, protocol=protocol)
            finally:
                _ACTIVE.reset(token)

        report = sequence(batch, folder, dispatch, lambda item: audit_member(root, batch, item, scope, protocol=protocol))
    except BaseException as exc:
        failures.set_primary(exc, "pilot")
        raise
    finally:
        if child is not None:
            _release(child, folder, failures)
        if failures.original is not None or failures.audit_errors:
            failures.attempt("persist:stopped", lambda: write_json(folder/"stopped.json",
                dict(status="BLOCKED", primary=failures.primary, secondary=failures.audit_errors,
                     retry_allowed=False, research_dataset_eligible=False)))
        failures.raise_if_failed()
    write_json(folder/"report.json", report)
    return report
