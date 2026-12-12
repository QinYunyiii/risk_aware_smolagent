"""Remote R1 keeps the actual controlling-terminal witness in the executing process."""
from __future__ import annotations
from datetime import datetime,timedelta,timezone
import secrets
import uuid
from pathlib import Path

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_preflight import require_clean_worktree,git_head
from risk_agent.intervention.trusted_operator_verifier import canonical_bytes
from risk_agent.intervention.user_confirmed_admission import witness_c6_user_message,MODE
from .contracts import C6_REMOTE,require,sha,bindings,receipt_scope
from .c6_offline import read
from .c6_remote_proposal import validate_remote_readiness


def remote_grant_from_actual_event(*,root,user_message,user_event_id,approval_reference):
    require_clean_worktree(root)
    manifest = read(root/C6_REMOTE.manifest);acceptance = read(root/C6_REMOTE.acceptance)
    validate_remote_readiness(root,manifest,acceptance)
    head = git_head(root);now = datetime.now(timezone.utc)
    require(user_event_id.startswith('user:tty:') and user_message ==
        f'批准执行 {C6_REMOTE.stage} {head} {sha(root/C6_REMOTE.manifest)} {approval_reference}',
        'remote_actual_terminal_event_required')
    grant = dict(bindings(manifest,sha(root/C6_REMOTE.manifest),head,
        RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml'),protocol=C6_REMOTE),
        reference=approval_reference,nonce=secrets.token_hex(32),issued_at=now.isoformat(),
        expires_at=(now+timedelta(seconds=18000)).isoformat(),evidence_role=MODE)
    witness = witness_c6_user_message(user_message=user_message,user_event_id=user_event_id,final_head=head,
        manifest_sha256=grant['manifest_sha256'],approval_reference=approval_reference,scope_hash=receipt_scope(grant),
        issued_at=grant['issued_at'],expires_at=grant['expires_at'],protocol=C6_REMOTE)
    return canonical_bytes(grant),witness


def plan(root):
    manifest = root/C6_REMOTE.manifest
    return dict(stage=C6_REMOTE.stage,status='PLAN_ONLY_NO_AUTHORIZATION',manifest=C6_REMOTE.manifest,
        manifest_sha256=sha(manifest) if manifest.exists() else None,
        architecture='REMOTE_CPU_PERSISTENT_SSH',formal_gate_SSH_max=3,GET_max=1,
        actual_terminal_confirmation_required=True,production_nonce_claims=0,model_calls=0,
        research_dataset_eligible=False)


def run_from_terminal(root):
    import json
    from .c6_host import terminal_confirmation
    from .runner import execute_live
    require((root/C6_REMOTE.manifest).exists() and (root/C6_REMOTE.acceptance).exists(),'remote_ready_artifacts_required')
    manifest = read(root/C6_REMOTE.manifest);validate_remote_readiness(root,manifest,read(root/C6_REMOTE.acceptance))
    head = git_head(root);reference = C6_REMOTE.approval_prefix+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ_')+uuid.uuid4().hex[:8]
    text = f'批准执行 {C6_REMOTE.stage} {head} {sha(root/C6_REMOTE.manifest)} {reference}'
    event = terminal_confirmation(json.dumps(dict(manifest=manifest,final_head=head,approval_reference=reference,
        warning='Parent 初始化会一次性消费授权；预检或计量失败也不能复用。',
        operations='SSH≤3（身份2+CPU持久1），GET≤1；单任务 Source→CONTINUE→EPR→REPLAN；无重连、无重试。'),
        ensure_ascii=False,indent=2),text)
    grant,witness = remote_grant_from_actual_event(root=root,user_message=event,user_event_id='user:tty:'+uuid.uuid4().hex,
                                                 approval_reference=reference)
    return execute_live(root=root,grant_bytes=grant,confirmation_witness=witness,protocol=C6_REMOTE)
