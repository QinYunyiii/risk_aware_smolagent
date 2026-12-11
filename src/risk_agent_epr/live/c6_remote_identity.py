"""Read-only C6 collector extension; importing this module performs no I/O.

The function source is embedded in the existing two challenge-bound programs.
Package metadata and process continuity are observations, not signed attestation.
"""
from __future__ import annotations


def collect_context_identity(document):
    import hashlib
    import json
    import pathlib

    meta = document['metadata']
    proc = pathlib.Path('/proc')/str(meta['pid'])
    before = proc.joinpath('stat').read_text().split(') ', 1)[1].split()[19]
    args = proc.joinpath('cmdline').read_bytes().rstrip(b'\0').decode().split('\0')
    if before != str(meta['process_start_ticks']):
        raise ValueError('C6_worker_changed')
    forbidden = ('--chat-template', '--tokenizer', '--skip-tokenizer-init', '--trust-remote-code')
    if any(a.split('=', 1)[0] in forbidden for a in args):
        raise ValueError('C6_unreviewed_tokenizer_override')
    def argument(name, default=None):
        for i, arg in enumerate(args):
            if arg == name:
                return args[i+1]
            if arg.startswith(name+'='):
                return arg.split('=', 1)[1]
        return default
    if argument('--chat-template-content-format', 'auto') not in ('auto', 'string'):
        raise ValueError('C6_content_format_override')
    from datetime import datetime
    start_ns = int(datetime.fromisoformat(meta['process_start_time']).timestamp()*1e9)
    contents = {}
    def signature(st):
        return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_mode)
    def record(path):
        # File identity must remain stable across the read, including symlink target.
        target = path.resolve(strict=True)
        s = target.stat()
        if not target.is_file() or max(s.st_mtime_ns, s.st_ctime_ns) > start_ns:
            raise ValueError('C6_file_newer_than_worker')
        raw = target.read_bytes()
        if path.name == 'tokenizer_config.json':
            contents[path.name] = raw
        if signature(s) != signature(target.stat()) or path.resolve(strict=True) != target:
            raise ValueError('C6_context_file_changed_during_read')
        return dict(path=str(path), resolved=str(target), size_bytes=len(raw),
                    sha256=hashlib.sha256(raw).hexdigest(), device=s.st_dev, inode=s.st_ino,
                    mtime_ns=s.st_mtime_ns, ctime_ns=s.st_ctime_ns)
    model = pathlib.Path(meta['model_path'])
    names = ('merges.txt', 'tokenizer.json', 'tokenizer_config.json', 'vocab.json')
    assets = {name: record(model/name) for name in names}
    if sum(r['size_bytes'] for r in assets.values()) > 15881072:
        raise ValueError('C6_tokenizer_read_budget')
    config = json.loads(contents['tokenizer_config.json'])
    template = config['chat_template']
    if not isinstance(template, str) or config.get('tokenizer_class') != 'Qwen2Tokenizer':
        raise ValueError('C6_template_or_tokenizer_class')
    environment = pathlib.Path(args[0]).parent.parent
    packages = {}
    for package in ('vllm', 'transformers', 'tokenizers', 'jinja2'):
        paths = {p.resolve() for p in environment.glob('lib/python*/site-packages/'+package+'-*.dist-info/METADATA')}
        if len(paths) != 1:
            raise ValueError('C6_distribution_ambiguous')
        path = paths.pop()
        info = record(path)
        versions = [s.split(': ', 1)[1].strip() for s in path.read_text().splitlines() if s.startswith('Version: ')]
        if len(versions) != 1:
            raise ValueError('C6_distribution_version_missing')
        module = record(path.parent.parent/package/'__init__.py')
        packages[package] = dict(version=versions[0], metadata=info, module_init=module)
    # The active server's startup log, bound to this PID, confirms auto => string.
    log = pathlib.Path('/mnt/risk-aware-smolagents/logs/vllm')/meta['deployment_id']/'worker-0.log'
    marker = '(APIServer pid='+str(meta['pid'])+')'
    observations = [dict(line_number=i, sha256=hashlib.sha256(line.encode()).hexdigest())
                    for i, line in enumerate(log.read_text().splitlines(), 1)
                    if marker in line and "content format to be 'string'" in line]
    if not observations:
        raise ValueError('C6_active_content_format_unproved')
    if proc.joinpath('stat').read_text().split(') ', 1)[1].split()[19] != before or args != proc.joinpath('cmdline').read_bytes().rstrip(b'\0').decode().split('\0'):
        raise ValueError('C6_worker_changed_during_context_read')
    for name, item in assets.items():
        path = model/name; st = path.stat()
        if (str(path.resolve()) != item['resolved'] or
                (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns) !=
                tuple(item[k] for k in ('device','inode','size_bytes','mtime_ns','ctime_ns'))):
            raise ValueError('C6_tokenizer_changed_during_collection')
    context = dict(schema='p2_d10c6_current_context_identity_v1', worker_id=meta['worker_id'],
        model_id=meta['model_id'], worker_process_identity_sha256=meta['worker_process_identity_sha256'],
        pid=meta['pid'], process_start_ticks=before, context_window=meta['context_window'],
        files={k:v['sha256'] for k,v in assets.items()}, asset_records=assets,
        tokenizer_bytes_read=sum(r['size_bytes'] for r in assets.values()),
        versions={k:v['version'] for k,v in packages.items()}, packages=packages,
        tokenizer_class=config['tokenizer_class'], chat_template_source='tokenizer_config.json#chat_template',
        chat_template_sha256=hashlib.sha256(template.encode()).hexdigest(),content_format='string',
        content_format_log=observations, independent_server_attestation=False)
    meta.update(vllm_version=packages['vllm']['version'],
        vllm_version_status='VERIFIED_METADATA_PREDATES_PROCESS',
        vllm_version_audit=dict(status='VERIFIED_METADATA_PREDATES_PROCESS',
            version=packages['vllm']['version'], reason=None, **packages['vllm']['metadata']))
    return context
