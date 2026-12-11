"""CPU renderer inventory/export program. Run only after separate terminal approval."""
from __future__ import annotations


def remote_export():
    import sys
    sys.dont_write_bytecode = True
    import os
    os.environ.update(CUDA_VISIBLE_DEVICES='',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',
                      HF_HUB_DISABLE_TELEMETRY='1',TOKENIZERS_PARALLELISM='false')
    import contextlib
    import hashlib
    import importlib.metadata as md
    import io
    import json
    import pathlib
    import socket
    import sys
    import tarfile
    import tempfile
    import time
    import signal
    # Finite owned helper lifetime, including a user who abandons the second prompt.
    signal.signal(signal.SIGALRM,lambda *a: (_ for _ in ()).throw(TimeoutError('C6_prepare_deadline')))
    signal.alarm(1800)
    def interrupted(*args):
        raise SystemExit('C6_export_interrupted')
    signal.signal(signal.SIGTERM,interrupted)
    signal.signal(signal.SIGHUP,interrupted)
    if socket.gethostname() != '36f825bcc5da' or os.getuid() != 0:
        raise ValueError('C6_export_wrong_remote_identity')
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    model = pathlib.Path('/mnt/risk-aware-smolagents/remote_models/Qwen3-8B')
    state = json.loads(pathlib.Path('/mnt/risk-aware-smolagents/logs/vllm/qwen_gpu0_gpu2_20261202_371c187e/worker-0.json').read_bytes())
    proc = pathlib.Path('/proc')/str(state['pid'])
    def worker():
        ticks = proc.joinpath('stat').read_text().split(') ',1)[1].split()[19]
        args = proc.joinpath('cmdline').read_bytes().rstrip(b'\0').decode().split('\0')
        if ticks != str(state['proc_start_ticks']) or str(model) not in args or args[0] != '/root/miniconda3/envs/risk-agent-vllm/bin/python':
            raise ValueError('C6_export_worker_changed')
        return dict(pid=state['pid'],process_start_ticks=ticks,model_path=str(model),
                    worker_id=state['worker_id'],python=args[0],deployment_id=state['deployment_id'])
    identity = worker()
    # A task-owned temporary directory is the only remote filesystem write.
    with tempfile.TemporaryDirectory(prefix='risk-agent-c6-renderer-') as temporary:
        os.environ.update(TMPDIR=temporary,XDG_CACHE_HOME=temporary+'/cache',TORCH_HOME=temporary+'/torch',
            TRITON_CACHE_DIR=temporary+'/triton',HF_HOME=temporary+'/huggingface')
        tempfile.tempdir = temporary
        # Keep stdout exclusively for the framed inventory and tar stream.
        with contextlib.redirect_stdout(sys.stderr):
            import torch
            from transformers import AutoTokenizer
            tokenizer = AutoTokenizer.from_pretrained(str(model),local_files_only=True,trust_remote_code=False)
            if type(tokenizer).__name__ != 'Qwen2Tokenizer' or torch.cuda.is_initialized():
                raise ValueError('C6_export_tokenizer_or_CUDA_identity')
            tokenizer.apply_chat_template([{'role':'user','content':'C6 offline renderer probe'}],
                tokenize=True,add_generation_prompt=True,enable_thinking=False)
        distributions = {};pending = ['transformers','tokenizers','jinja2','torch']
        owners = md.packages_distributions()
        for module in list(sys.modules.values()):
            name = getattr(module,'__name__','').split('.')[0]
            filename = getattr(module,'__file__',None)
            if filename and 'site-packages' in pathlib.Path(filename).parts:
                pending.extend(owners.get(name,[]))
        while pending:
            name = canonicalize_name(pending.pop())
            if name in distributions:
                continue
            if name == 'vllm':
                raise ValueError('C6_export_vllm_dependency_forbidden')
            dist = md.distribution(name)
            distributions[name] = dist
            for text in dist.requires or []:
                req = Requirement(text)
                if req.marker is None or req.marker.evaluate({'extra':''}):
                    dependency = md.distribution(req.name)
                    if req.specifier and not req.specifier.contains(dependency.version,prereleases=True):
                        raise ValueError('C6_export_dependency_conflict')
                    pending.append(req.name)
        files = {};paths = {};snapshots = {}
        def signature(st):
            return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_mode)
        def add(name,path):
            target = path.resolve(strict=True);st = target.stat()
            if not target.is_file():
                raise ValueError('C6_export_nonregular_file')
            raw = target.read_bytes()
            if signature(st) != signature(target.stat()):
                raise ValueError('C6_export_file_changed')
            item = dict(size_bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
            if name in files and files[name] != item:
                raise ValueError('C6_export_duplicate_file_conflict')
            files[name] = item;paths[name] = path;snapshots[name] = (str(target),signature(st))
        site = pathlib.Path(sys.prefix)/'lib'/('python'+str(sys.version_info.major)+'.'+str(sys.version_info.minor))/'site-packages'
        for dist in distributions.values():
            for entry in dist.files or []:
                path = pathlib.Path(dist.locate_file(entry)).absolute()
                if not path.is_relative_to(site) or '..' in pathlib.Path(entry).parts:
                    # Console wrappers are unnecessary for importing the renderer.
                    continue
                if path.suffix in ('.pyc','.pth') or '__pycache__' in path.parts:
                    continue
                if not path.resolve().is_relative_to(site.resolve()):
                    raise ValueError('C6_export_package_escape')
                add('site-packages/'+path.relative_to(site).as_posix(),path)
        for name in ('merges.txt','tokenizer.json','tokenizer_config.json','vocab.json'):
            add('bundle/'+name,model/name)
        inventory = dict(schema='p2_d10c6_renderer_export_v1',worker=identity,
            python_version=list(sys.version_info[:3]),python_executable_sha256=hashlib.sha256(pathlib.Path(sys.executable).read_bytes()).hexdigest(),
            packages={k:v.version for k,v in sorted(distributions.items())},files=files,
            total_bytes=sum(v['size_bytes'] for v in files.values()),tokenizer_class=type(tokenizer).__name__,
            CUDA_initialized=False,model_weights_read=0,http_requests=0,production_nonce_claims=0,
            independent_server_attestation=False,remote_writes='OWNED_TEMPORARY_DIRECTORY_ONLY')
        raw = json.dumps(inventory,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
        if len(raw) > 32*1024*1024:
            raise ValueError('C6_inventory_too_large')
        digest = hashlib.sha256(raw).hexdigest()
        sys.stdout.buffer.write(raw+b'\n');sys.stdout.buffer.flush()
        if sys.stdin.buffer.readline(256).decode().strip() != 'EXPORT:'+digest:
            raise ValueError('C6_exact_export_confirmation_missing')
        if worker() != identity:
            raise ValueError('C6_export_worker_changed_before_transfer')
        with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as archive:
            for name,item in sorted(files.items()):
                path = paths[name];target = path.resolve()
                if snapshots[name] != (str(target),signature(target.stat())):
                    raise ValueError('C6_export_file_identity_changed')
                raw = target.read_bytes()
                if hashlib.sha256(raw).hexdigest() != item['sha256'] or len(raw) != item['size_bytes']:
                    raise ValueError('C6_export_file_hash_changed')
                member = tarfile.TarInfo(name);member.size = len(raw);member.mode = 0o600
                archive.addfile(member,io.BytesIO(raw))
        if worker() != identity or torch.cuda.is_initialized():
            raise ValueError('C6_export_final_identity_changed')
    signal.alarm(0)
