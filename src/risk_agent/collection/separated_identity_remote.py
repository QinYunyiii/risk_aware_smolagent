"""D7-specific read-only full scan and metadata refresh, executable offline.

The original collector remains authoritative for process, GPU and certificate
checks. Only its weight loop is replaced with a bounded, mutation-aware loop.
No SSH or HTTP is started by this module.
"""
from __future__ import annotations

import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import time
from typing import Callable

FILE_SIZES = {
    'config.json': 728, 'model.safetensors.index.json': 32878,
    'model-00001-of-00005.safetensors': 3996250744,
    'model-00002-of-00005.safetensors': 3993160032,
    'model-00003-of-00005.safetensors': 3959604768,
    'model-00004-of-00005.safetensors': 3187841392,
    'model-00005-of-00005.safetensors': 1244659840,
}
WEIGHT_BYTES = sum(FILE_SIZES.values())
PROFILE = 'd7-separated-identity-v1'


def stat_record(s: os.stat_result) -> dict:
    return dict(device=s.st_dev, inode=s.st_ino, size=s.st_size,
                mtime_ns=s.st_mtime_ns, ctime_ns=s.st_ctime_ns, mode=s.st_mode)


def path_identity(path: Path) -> dict:
    """Record link identity separately from the opened, resolved target."""
    absolute = Path(os.path.abspath(path))
    chain = []
    for component in [*reversed(absolute.parents), absolute]:
        s = component.lstat()
        item = dict(path=str(component), device=s.st_dev, inode=s.st_ino, mode=s.st_mode)
        if stat.S_ISLNK(s.st_mode):
            item.update(link=os.readlink(component), mtime_ns=s.st_mtime_ns, ctime_ns=s.st_ctime_ns)
        chain.append(item)
    resolved = absolute.resolve(strict=True)
    return dict(path=str(absolute), resolved=str(resolved), chain=chain,
                target=stat_record(resolved.stat()))


def snapshot(model: Path, sizes: dict[str, int]) -> dict:
    result = {name: path_identity(model/name) for name in sizes}
    for name, item in result.items():
        if (not stat.S_ISREG(item['target']['mode']) or item['target']['size'] != sizes[name]
                or Path(name).name != name):
            raise ValueError('weight_file_set_size_or_type_changed')
    return result


def checked_weights(model: Path, sizes: dict[str, int], *, phase: str,
                    expected_snapshot: dict | None = None,
                    progress: Callable[..., None] = lambda *a, **k: None) -> tuple:
    if phase not in ('prepare', 'refresh'):
        raise ValueError('invalid_identity_phase')
    before = snapshot(model, sizes)
    if phase == 'refresh':
        if before != expected_snapshot:
            raise ValueError('prepared_weight_path_or_metadata_changed')
        return {}, {}, before, 0
    hashes, times, total = {}, {}, 0
    for name, expected_size in sizes.items():
        record = before[name]
        progress('weight_file_started', name=name, size_bytes=expected_size)
        digest = hashlib.sha256()
        fd = os.open(record['resolved'], os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, 'rb') as stream:
            if stat_record(os.fstat(stream.fileno())) != record['target']:
                raise ValueError('weight_target_changed_before_read')
            remaining = expected_size
            while remaining:
                block = stream.read(min(8*1024*1024, remaining))
                if not block:
                    raise ValueError('weight_file_truncated_during_scan')
                digest.update(block); remaining -= len(block); total += len(block)
                progress('weight_bytes_read', name=name, total_bytes=total)
            if stat_record(os.fstat(stream.fileno())) != record['target']:
                raise ValueError('weight_file_changed_during_scan')
        if path_identity(model/name) != record:
            raise ValueError('weight_path_changed_during_scan')
        hashes[name] = digest.hexdigest()
        s = record['target']; times[name] = dict(mtime=s['mtime_ns']/1e9, ctime=s['ctime_ns']/1e9)
        progress('weight_file_completed', name=name, total_bytes=total)
    if snapshot(model, sizes) != before or total != sum(sizes.values()):
        raise ValueError('weight_snapshot_changed_or_incomplete')
    return hashes, times, before, total


def instrument_collector(source: str) -> str:
    tree = ast.parse(source)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'collect')
    loops = [(i, n) for i, n in enumerate(fn.body) if isinstance(n, ast.For)
             and isinstance(n.target, ast.Name) and n.target.id == 'name']
    if len(loops) != 1 or 'h.update(block)' not in ast.unparse(loops[0][1]):
        raise ValueError('unreviewed_collector_weight_loop')
    i, _ = loops[0]
    fn.body[i] = ast.parse('weights,weight_times = _separated_weights(model)').body[0]
    return ast.unparse(ast.fix_missing_locations(tree))


def collect_document(collector_source: str, *, phase: str, binding: dict,
                     prepared_snapshot: dict | None = None,
                     progress: Callable[..., None] = lambda *a, **k: None,
                     sizes: dict[str, int] | None = None) -> dict:
    """No expected hash or model answer is supplied to the remote collector."""
    if binding['worker_id'] != 'worker-0' or phase not in ('prepare', 'refresh'):
        raise ValueError('separated_worker0_only')
    sizes = FILE_SIZES if sizes is None else sizes
    result = {}
    def weights(model):
        hashes, times, before, count = checked_weights(model, sizes, phase=phase,
            expected_snapshot=prepared_snapshot, progress=progress)
        result.update(snapshot=before, bytes_read=count, model=model)
        return hashes, times
    namespace = {'__name__': 'identity_library', '_separated_weights': weights}
    exec(compile(instrument_collector(collector_source), '<reviewed-identity-collector>', 'exec'), namespace)
    metadata = namespace['collect'](namespace['ownership_path']('worker-0'),
                                    engineering_pilot=True, worker_id='worker-0')
    if not result or snapshot(result['model'], sizes) != result['snapshot']:
        raise ValueError('weight_paths_changed_before_receipt')
    # Refresh does NOT contain copied historical hashes or pretend to recompute them.
    if phase == 'refresh':
        metadata.pop('weights', None); metadata.pop('weight_file_times', None)
        metadata.pop('weight_files_predate_process_start', None)
    metadata['observed_at'] = datetime.now(timezone.utc).isoformat()
    return dict(profile=PROFILE, phase=phase, binding=binding, metadata=metadata,
                file_snapshot=result['snapshot'], weight_bytes_read=result['bytes_read'],
                full_weight_hashes_computed=phase == 'prepare')


def build_remote_program(root: Path, *, phase: str, binding: dict,
                         prepared_snapshot: dict | None = None) -> bytes:
    """Create an in-memory program; never write to the remote filesystem."""
    helper = Path(__file__).read_text()
    collector = (root/'scripts/collect_worker1_identity.py').read_text()
    payload = json.dumps(dict(phase=phase, binding=binding, prepared_snapshot=prepared_snapshot),sort_keys=True)
    seconds = 14340 if phase == 'prepare' else 90
    launcher = f'''
import signal,sys
settings=json.loads({payload!r})
started=time.monotonic();last=[-1.0]
def emit(event,**fields):
 now=time.monotonic()-started
 if event!='weight_bytes_read' or now-last[0]>=5:
  print('D7_SEPARATED_PROGRESS '+json.dumps(dict(event=event,elapsed_seconds=now,**fields)),file=sys.stderr,flush=True);last[0]=now
def expired(*args):raise TimeoutError('remote_identity_deadline')
signal.signal(signal.SIGALRM,expired);signal.setitimer(signal.ITIMER_REAL,{seconds})
try:
 document=collect_document({collector!r},progress=emit,**settings)
 print(json.dumps(document,sort_keys=True),flush=True)
except Exception as exc:
 print('D7_SEPARATED_ERROR '+json.dumps(dict(error_type=type(exc).__name__)),file=sys.stderr,flush=True)
 raise SystemExit(2)
finally:signal.setitimer(signal.ITIMER_REAL,0)
'''
    return (helper+launcher).encode()
