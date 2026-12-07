"""Instrument the existing read-only collector without changing its evidence.

No SSH, client creation or remote writes here. A capped diagnostic can never
produce a server identity attestation. Complete hashes remain mandatory.
"""
from __future__ import annotations

import ast
import base64
import hashlib
import json
from pathlib import Path

PREFIX = 'RISK_IDENTITY_PROGRESS_V1 '


def instrument(source: str) -> str:
    tree = ast.parse(source)
    collect = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'collect')
    loop = next(n for n in collect.body if isinstance(n, ast.For)
                and isinstance(n.target, ast.Name) and n.target.id == 'name')
    updates = [(parent, i) for parent in ast.walk(loop) if isinstance(parent, ast.For)
               for i, n in enumerate(parent.body)
               if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
               and isinstance(n.value.func, ast.Attribute) and n.value.func.attr == 'update'
               and isinstance(n.value.func.value, ast.Name) and n.value.func.value.id == 'h'
               and ast.unparse(n.value.args[0]) == 'block']
    if len(updates) != 1:
        raise ValueError('unknown_collector_weight_hash_loop')
    reads = [n for n in ast.walk(loop) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == 'read'
             and isinstance(n.func.value, ast.Name) and n.func.value.id == 'f'
             and len(n.args) == 1]
    if len(reads) != 1:
        raise ValueError('unknown_collector_weight_read')
    # Enforce the byte cap before I/O, including a cap smaller than an 8 MiB
    # original block. Observing bytes only after read would overshoot it.
    reads[0].args[0] = ast.Call(func=ast.Name(id='min', ctx=ast.Load()),
        args=[reads[0].args[0], ast.Call(func=ast.Name(id='_identity_read_limit', ctx=ast.Load()),
                                     args=[ast.Name(id='name', ctx=ast.Load())], keywords=[])], keywords=[])
    parent, index = updates[0]
    # AST insertion runs after h.update(block), including when the original for
    # and update share one source line. No frame-local/line-number assumptions.
    parent.body.insert(index + 1, ast.parse(
        "_identity_progress('weight_block_hashed', name=name, block_bytes=len(block))").body[0])
    loop.body.insert(0, ast.parse(
        "_identity_progress('weight_file_started', name=name, size_bytes=(model/name).stat().st_size)").body[0])
    loop.body.append(ast.parse("_identity_progress('weight_file_completed', name=name)").body[0])
    collect.body.insert(0, ast.parse("_identity_progress('collector_started')").body[0])
    index = collect.body.index(loop)
    collect.body.insert(index, ast.parse("_identity_progress('ownership_prefix_passed')").body[0])
    collect.body.insert(collect.body.index(loop) + 1,
                        ast.parse("_identity_progress('all_weights_hashed')").body[0])
    for i in reversed(range(len(collect.body))):
        node = collect.body[i]
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            phase = {'gpu': 'gpu_query_started', 'der': 'certificate_metadata_started'}.get(node.targets[0].id)
            if phase:
                collect.body.insert(i, ast.parse(f'_identity_progress({phase!r})').body[0])
    return ast.unparse(ast.fix_missing_locations(tree))


def build_program(source: bytes, *, worker_id: str, timeout_seconds: float,
                  diagnostic_weight_cap: int | None = None) -> str:
    if worker_id not in ('worker-0', 'worker-1'):
        raise ValueError('unregistered_worker')
    if isinstance(timeout_seconds, bool) or not 0 < timeout_seconds <= 3600:
        raise ValueError('explicit_bounded_timeout_required')
    if diagnostic_weight_cap is not None and (type(diagnostic_weight_cap) is not int
                                               or not 0 < diagnostic_weight_cap <= 128*1024*1024):
        raise ValueError('diagnostic_cap_must_be_at_most_128_MiB')
    modified = instrument(source.decode('utf-8'))
    settings = dict(worker_id=worker_id, timeout=timeout_seconds, cap=diagnostic_weight_cap,
                    source_sha256=hashlib.sha256(source).hexdigest())
    return f'''import base64,json,sys,time,signal
SETTINGS=json.loads({json.dumps(settings)!r})
SOURCE=base64.b64decode({base64.b64encode(modified.encode()).decode()!r})
class DiagnosticStop(Exception):pass
def main():
 started=time.monotonic();cpu=time.process_time();total=0;last_emit=started-1
 def progress(event,**values):
  nonlocal total,last_emit
  if event=='weight_block_hashed' and values['name'].endswith('.safetensors'):
   total+=values['block_bytes']
  capped=SETTINGS['cap'] is not None and total>=SETTINGS['cap']
  now=time.monotonic()
  if event!='weight_block_hashed' or now-last_emit>=1 or capped:
   print({PREFIX!r}+json.dumps(dict(event=event,elapsed_seconds=now-started,
    cpu_seconds=time.process_time()-cpu,weight_bytes_hashed=total,**values)),file=sys.stderr,flush=True)
   last_emit=now
  if capped:raise DiagnosticStop('DIAGNOSTIC_BYTE_CAP_REACHED')
 def alarm(*args):raise DiagnosticStop('REMOTE_DEADLINE_EXHAUSTED')
 def read_limit(name):
  return max(0,SETTINGS['cap']-total) if SETTINGS['cap'] is not None and name.endswith('.safetensors') else 2**63-1
 previous=signal.signal(signal.SIGALRM,alarm)
 signal.setitimer(signal.ITIMER_REAL,SETTINGS['timeout'])
 try:
  ns={{'__name__':'identity_library','_identity_progress':progress,'_identity_read_limit':read_limit}}
  exec(compile(SOURCE,'<read-only-identity-with-progress>','exec'),ns)
  result=ns['collect'](ns['ownership_path'](SETTINGS['worker_id']),
    worker_id=SETTINGS['worker_id'],engineering_pilot=True)
  if SETTINGS['cap'] is not None:
   result=dict(status='DIAGNOSTIC_COMPLETE',full_weight_identity_verified=False,
     weight_bytes_hashed=total,elapsed_seconds=time.monotonic()-started)
  print(json.dumps(result,sort_keys=True),flush=True)
  return 0
 except DiagnosticStop as exc:
  print(json.dumps(dict(status=str(exc),full_weight_identity_verified=False,
    weight_bytes_hashed=total,elapsed_seconds=time.monotonic()-started,
    cpu_seconds=time.process_time()-cpu)),flush=True)
  return 0 if SETTINGS['cap'] is not None else 124
 except Exception as exc:
  print({PREFIX!r}+json.dumps(dict(event='collector_error',error_type=type(exc).__name__)),file=sys.stderr,flush=True)
  return 2
 finally:
  signal.setitimer(signal.ITIMER_REAL,0);signal.signal(signal.SIGALRM,previous)
if __name__=='__main__':raise SystemExit(main())
'''


def parse_progress(stderr: bytes) -> list[dict]:
    events = []
    for line in stderr.decode('utf-8', errors='replace').splitlines():
        if line.startswith(PREFIX):
            events.append(json.loads(line[len(PREFIX):]))
    return events


def main() -> None:
    """Offline plan or emit a capped probe; never launches SSH itself."""
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--program-output', type=Path)
    parser.add_argument('--cap-mib', type=int, default=64)
    parser.add_argument('--remote-seconds', type=float, default=50)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if not 0 < args.cap_mib <= 128 or not 0 < args.remote_seconds <= 50:
        parser.error('diagnostic cap <=128 MiB and deadline <=50 seconds required')
    if args.program_output:
        path = args.program_output.resolve()
        if not path.is_relative_to(root/'runs'):
            parser.error('new private runs/ output required')
        program = build_program((root/'scripts/collect_worker1_identity.py').read_bytes(),
                                worker_id='worker-0', timeout_seconds=args.remote_seconds,
                                diagnostic_weight_cap=args.cap_mib*1024*1024)
        with path.open('x') as stream:
            path.chmod(0o600)
            stream.write(program)
    print(json.dumps(dict(status='DIAGNOSTIC_ONLY_NO_IDENTITY_ATTESTATION',
        maximum_weight_bytes=args.cap_mib*1024*1024, remote_seconds=args.remote_seconds,
        ssh_requests=0, GET=0, Qwen=0, worker_id='worker-0')))


if __name__ == '__main__':
    main()
