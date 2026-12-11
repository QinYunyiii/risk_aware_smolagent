"""Separate renderer preparation; no production authorization and no dependency download."""
from __future__ import annotations
import os
os.environ.update(CUDA_VISIBLE_DEVICES='',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',
                  HF_HUB_DISABLE_TELEMETRY='1',TOKENIZERS_PARALLELISM='false')
import argparse
from datetime import datetime,timezone
import inspect
import json
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import threading
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from risk_agent_epr.live.contracts import require,sha


def prepare():
    from risk_agent_epr.live.c6_host import terminal_confirmation
    from risk_agent_epr.live.c6_export import remote_export
    from risk_agent_epr.live.c6_prepare import validate_inventory,extract_export,create_environment
    from risk_agent.intervention.standing_preflight import SSH_SOURCE,StandingPreflight
    from risk_agent.intervention.live_preflight import git_head,require_clean_worktree
    from risk_agent_epr.integration.recorder import CandidateAuditFailure
    require_clean_worktree(ROOT)
    head = git_head(ROOT)
    terminal_confirmation('仅准备 CPU Tokenizer：独立于 Gate 的一次只读 SSH；不读取模型权重、不发 HTTP、无生产 Nonce。\n'
        '远端只允许本 helper 的临时目录；本地建立独立环境，不运行 pip、不变更项目环境。',
        '批准准备 P2-D10-C6 Renderer '+head)
    preparation_id = 'renderer_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ_')+uuid.uuid4().hex[:8]
    directory = ROOT/'runs/phase2_p2_d10c6_prepare'/preparation_id
    directory.mkdir(parents=True,exist_ok=False,mode=0o700)
    program = inspect.getsource(remote_export)+'\nremote_export()\n'
    (directory/'remote_export.py').write_text(program)
    command = list(json.loads((ROOT/SSH_SOURCE).read_bytes())['ssh_argv'])
    require(command[-2] == 'risk-agent-remote' and not any(a in command for a in ('-L','-R','-D','-N'))
        and all(a in command for a in ('BatchMode=yes','StrictHostKeyChecking=yes','ClearAllForwardings=yes',
            'ConnectionAttempts=1','ConnectTimeout=15','PasswordAuthentication=no','IdentitiesOnly=yes')),
        'C6_reviewed_SSH_scope')
    command[command.index('-E')+1] = str(directory/'ssh_client.log')
    command[-1] = '/root/miniconda3/envs/risk-agent-vllm/bin/python -I -B -u -c '+shlex.quote(program)
    failure = CandidateAuditFailure();process = None;timer = None;inventory = None;result = None
    started = datetime.now(timezone.utc)
    def stop_owned():
        if process is not None and process.poll() is None:
            os.killpg(process.pid,signal.SIGTERM)
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid,signal.SIGKILL);process.wait(timeout=5)
    with (directory/'stderr.raw').open('wb') as stderr:
        try:
            process = subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=stderr,start_new_session=True)
            timer = threading.Timer(1800,stop_owned);timer.daemon = True;timer.start()
            raw = process.stdout.readline(32*1024*1024+1)
            require(raw.endswith(b'\n') and len(raw) <= 32*1024*1024,'C6_bounded_inventory_required')
            inventory = json.loads(raw)
            validate_inventory(inventory)
            (directory/'export_inventory.json').write_bytes(raw)
            digest = __import__('hashlib').sha256(raw.rstrip(b'\n')).hexdigest()
            terminal_confirmation(json.dumps(dict(packages=inventory['packages'],files=len(inventory['files']),
                total_bytes=inventory['total_bytes'],inventory_sha256=digest,inventory_file=str(directory/'export_inventory.json'),
                warning='请确认完整文件清单和实际体积；拒绝即关闭本次 SSH，不重连。'),ensure_ascii=False,indent=2),
                '批准转存 P2-D10-C6 Renderer '+digest+' '+str(inventory['total_bytes']))
            require(shutil_disk_free(directory) > 3*inventory['total_bytes']+1024**3,'C6_insufficient_local_disk')
            process.stdin.write(('EXPORT:'+digest+'\n').encode());process.stdin.flush();process.stdin.close()
            transfer = extract_export(process.stdout,inventory,directory/'export')
            # Consume tar padding/EOF; there may be no unaccounted trailing payload.
            trailing = process.stdout.read(1024*1024)
            require(not trailing.strip(b'\0'),'C6_unexpected_export_trailing_data')
            require(process.wait(timeout=30) == 0,'C6_export_SSH_failed')
            log = (directory/'ssh_client.log').read_text(errors='replace')
            require('using "publickey"' in log and 'Exit status 0' in log,'C6_SSH_authentication_or_exit_unproved')
            python = create_environment(ROOT,directory,directory/'export',inventory)
            completed = subprocess.run([str(python),str(Path(__file__).resolve()),'--mode','calibrate','--preparation',str(directory)],
                cwd=ROOT,check=True,capture_output=True,text=True,timeout=900,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
            (directory/'calibration_console.txt').write_text(completed.stdout+completed.stderr)
            result = dict(status='LOCAL_DYNAMIC_RENDERER_CALIBRATED',preparation_id=preparation_id,
                          scope_file=str(directory/'scope.json'),transfer=transfer)
        except BaseException as exc:
            failure.set_primary(exc,'renderer.prepare')
            raise
        finally:
            if timer is not None:timer.cancel()
            failure.attempt('renderer.stop_owned_SSH',stop_owned)
            stderr.flush()
            release = failure.attempt('renderer.release_owned_proxy',lambda:StandingPreflight._release_proxy((directory/'stderr.raw').read_bytes()))
            def persist():
                require(release is not None and release.get('released') is True,'C6_export_proxy_release_failed')
                receipt = dict(schema='p2_d10c6_renderer_preparation_receipt_v1',status=(result or {}).get('status','BLOCKED'),
                    preparation_id=preparation_id,source_HEAD=head,program_sha256=sha(directory/'remote_export.py'),
                    inventory_sha256=sha(directory/'export_inventory.json') if inventory is not None else None,
                    started_at=started.isoformat(),finished_at=datetime.now(timezone.utc).isoformat(),
                    ssh_attempts=1,automatic_retries=0,HTTP_requests=0,Qwen_calls=0,production_nonce_claims=0,
                    dependency_downloads=0,project_environment_modified=False,release=release,
                    primary_exception=failure.primary,secondary_errors=failure.audit_errors,
                    independent_server_attestation=False,real_gate_authorized=False)
                (directory/'preparation_receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
                if result is not None:
                    scope = json.loads((directory/'scope.proposed.json').read_bytes())
                    scope['preparation_receipt_sha256'] = sha(directory/'preparation_receipt.json')
                    with (directory/'scope.json').open('x') as scope_file:
                        scope_file.write(json.dumps(scope,indent=2)+'\n')
            failure.attempt('persist:renderer_preparation_receipt',persist)
            failure.raise_if_failed()
    return result


def shutil_disk_free(directory):
    import shutil
    return shutil.disk_usage(directory).free


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=('plan','prepare','calibrate'),default='plan')
    parser.add_argument('--preparation',type=Path)
    args = parser.parse_args()
    if args.mode == 'plan':
        result = dict(status='RENDERER_PREPARATION_PROPOSED_NOT_AUTHORIZED',SSH=1,GET=0,Qwen=0,
            production_nonce_claims=0,dependency_downloads=0,real_gate_authorized=False,
            transfer_requires_actual_inventory_and_second_terminal_confirmation=True)
    elif args.mode == 'prepare':
        require(args.preparation is None,'C6_no_preparation_path_override');result = prepare()
    else:
        from risk_agent_epr.live.c6_prepare import finish_preparation
        directory = args.preparation.resolve()
        require(directory.is_relative_to(ROOT/'runs/phase2_p2_d10c6_prepare') and
            Path(sys.executable).absolute() == directory/'environment/bin/python','C6_prepared_interpreter_only')
        result = finish_preparation(ROOT,directory,json.loads((directory/'export_inventory.json').read_bytes()))
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
