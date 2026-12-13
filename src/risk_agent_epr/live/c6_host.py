"""Controlling-terminal confirmation; witness and grant never round-trip through JSON."""
from __future__ import annotations

from datetime import datetime,timezone
import json
import os
from pathlib import Path
import uuid

from risk_agent.intervention.live_preflight import git_head
from .contracts import C6,require,sha


def terminal_confirmation(prompt: str, expected: str) -> str:
    # A pipe, a CLI flag or a pre-existing JSON file is not a terminal event.
    # Buffered update mode (r+) requires a seekable stream. A TTY is a
    # character device, so open each direction on the controlling TTY.
    with open('/dev/tty', 'r', encoding='utf-8', newline='\n') as reader, \
            open('/dev/tty', 'w', encoding='utf-8') as writer:
        require(os.isatty(reader.fileno()) and os.isatty(writer.fileno()),
                'C6_controlling_terminal_required')
        writer.write(prompt + '\n' + expected + '\n请完整输入上面一行确认：\n')
        writer.flush()
        typed = reader.readline()
    require(typed == expected + '\n', 'C6_actual_terminal_confirmation_mismatch')
    return typed[:-1]


def plan(root: Path) -> dict:
    path = root/C6.manifest
    if not path.exists():
        path = root/(C6.manifest.removesuffix('.json')+'.pending.json')
    return dict(stage=C6.stage,status='PLAN_ONLY_NO_AUTHORIZATION',manifest=C6.manifest,
        proposal_file=path.relative_to(root).as_posix() if path.exists() else None,
        manifest_sha256=sha(path) if path.exists() else None,
        renderer_prepared=json.loads(path.read_bytes()).get('renderer_prepared',False) if path.exists() else False,
        real_gate_requires_separate_review=True,production_nonce_claims=0,real_network_requests=0,
        research_dataset_eligible=False)


def run_from_terminal(root: Path):
    from .c6_validation import validate_readiness
    from .admission import c6_grant_from_trusted_user_event
    from .runner import execute_live
    require((root/C6.manifest).exists() and (root/C6.acceptance).exists(),
            'C6_ready_artifacts_missing_renderer_preparation_required')
    manifest = json.loads((root/C6.manifest).read_bytes())
    acceptance = json.loads((root/C6.acceptance).read_bytes())
    validate_readiness(root,manifest,acceptance)
    head = git_head(root)
    reference = C6.approval_prefix+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ_')+uuid.uuid4().hex[:8]
    expected = f'批准执行 P2-D10-C6 {head} {sha(root/C6.manifest)} {reference}'
    prompt = json.dumps(dict(manifest=manifest,final_head=head,approval_reference=reference,
        warning='Parent 初始化会一次性消费 Approval、Nonce 和 Run ID；预检失败也不能复用。',
        operations='一个 Source；CONTINUE→EPR→REPLAN；SSH≤2，GET≤1，无重试。'),ensure_ascii=False,indent=2)
    event = terminal_confirmation(prompt,expected)
    grant,witness = c6_grant_from_trusted_user_event(root=root,user_message=event,
        user_event_id='user:tty:'+uuid.uuid4().hex,approval_reference=reference)
    return execute_live(root=root,grant_bytes=grant,confirmation_witness=witness,protocol=C6)
