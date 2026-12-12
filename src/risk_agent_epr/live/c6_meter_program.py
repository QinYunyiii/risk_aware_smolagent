"""Read-only CPU program; only remote_main's source is sent over authorized SSH."""
from __future__ import annotations


def remote_main(settings):
    import sys
    sys.dont_write_bytecode = True
    import os
    os.environ.update(CUDA_VISIBLE_DEVICES='',USE_TORCH='0',USE_TF='0',USE_FLAX='0',
        HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',
        TOKENIZERS_PARALLELISM='false',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1')
    import contextlib
    import datetime
    import hashlib
    import importlib.metadata as metadata
    import multiprocessing
    import pathlib
    import select
    import signal
    import socket
    import tempfile
    import time
    import traceback
    spec = settings['spec'];session_id = settings['session_id']
    temporary = tempfile.TemporaryDirectory(prefix='risk_agent_c6_remote_')
    scratch = pathlib.Path(temporary.name)
    os.environ.update(TMPDIR=str(scratch),XDG_CACHE_HOME=str(scratch/'cache'),
        TORCHINDUCTOR_CACHE_DIR=str(scratch/'torchinductor'),TRITON_CACHE_DIR=str(scratch/'triton'))
    tempfile.tempdir = str(scratch)
    closed = False;child = None;control = None;primary = None;secondary = []
    measure_count = 0;live_count = 0;startup_deadline = time.monotonic()+STARTUP_SECONDS
    def require(ok,reason):
        if not ok:
            raise ValueError(reason)
    def emit(value):
        sys.stdout.buffer.write(encode_frame(value));sys.stdout.buffer.flush()
    def signature(path):
        resolved = path.resolve(strict=True);st = resolved.stat()
        return str(resolved),st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_mode
    def sha(path):
        before = signature(path);raw = path.read_bytes()
        require(before == signature(path),'remote_file_changed_during_read')
        return hashlib.sha256(raw).hexdigest()
    def worker():
        state = json.loads(pathlib.Path(spec['ownership_file']).read_bytes())
        require(state['worker_id'] == 'worker-0' and state['model_path'] == spec['model_directory'],
                'remote_worker_ownership_changed')
        proc = pathlib.Path('/proc')/str(state['pid'])
        ticks = proc.joinpath('stat').read_text().split(') ',1)[1].split()[19]
        args = proc.joinpath('cmdline').read_bytes().rstrip(b'\0').decode().split('\0')
        env = dict(x.split('=',1) for x in proc.joinpath('environ').read_bytes().decode().split('\0') if '=' in x)
        selected = {k:env.get(k) for k in ('CUDA_VISIBLE_DEVICES','RISK_AGENT_DEPLOYMENT_ID')}
        require(ticks == str(state['proc_start_ticks']) and args[0] == spec['python'] and
            state['model_path'] in args and selected['RISK_AGENT_DEPLOYMENT_ID'] == state['deployment_id'] and
            selected['CUDA_VISIBLE_DEVICES'] == str(state['physical_gpu_id']), 'remote_worker_process_changed')
        require(not any(a.split('=',1)[0] in ('--api-key','--tokenizer','--chat-template',
            '--trust-remote-code','--skip-tokenizer-init') for a in args),'remote_unreviewed_launch_override')
        def arg(name,default=None):
            if name in args:return args[args.index(name)+1]
            return next((a.split('=',1)[1] for a in args if a.startswith(name+'=')),default)
        require(arg('--served-model-name') == spec['model_id'] and arg('--max-model-len') == '8192'
            and arg('--chat-template-content-format','auto') in ('auto','string'),'remote_worker_configuration_changed')
        identity = hashlib.sha256(json.dumps((ticks,args,selected),sort_keys=True,separators=(',',':')).encode()).hexdigest()
        require(settings.get('worker_expected_sha') in (None,identity),'remote_preflight_worker_mismatch')
        log = pathlib.Path(spec['ownership_file']).with_suffix('.log')
        require(any('(APIServer pid='+str(state['pid'])+')' in line and "content format to be 'string'" in line
            for line in log.read_text().splitlines()),'remote_worker_content_format_unproved')
        require(proc.joinpath('exe').resolve() == pathlib.Path(sys.executable).resolve(), 'remote_worker_interpreter_changed')
        return dict(worker_process_identity_sha256=identity,pid=state['pid'],process_start_ticks=ticks,
            boot_id=pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
            hostname=socket.gethostname(),uid=os.getuid(),python_executable_sha256=sha(pathlib.Path(sys.executable)))
    def worker_quick(expected):
        proc = pathlib.Path('/proc')/str(expected['pid'])
        require(proc.joinpath('stat').read_text().split(') ',1)[1].split()[19] == expected['process_start_ticks'] and
            pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip() == expected['boot_id'],
            'remote_worker_restarted')
    def child_memory():
        status = pathlib.Path('/proc')/str(child.pid)/'status'
        rss = next((int(line.split()[1]) for line in status.read_text().splitlines() if line.startswith('VmRSS:')),0)
        require(rss <= 2*1024*1024,'remote_renderer_RSS_limit')
    def render_process(pipe):
        # Native library stdout also goes to diagnostics, never the JSON protocol.
        os.dup2(2,1)
        try:
            def inside(value,fd=None):
                if isinstance(value,int):return False
                path = pathlib.Path(value)
                if not path.is_absolute():
                    path = (pathlib.Path(os.readlink('/proc/self/fd/'+str(fd))) if fd is not None and fd >= 0 else pathlib.Path.cwd())/path
                return path.resolve().is_relative_to(scratch.resolve())
            def guard(event,args):
                if event == 'subprocess.Popen':
                    if isinstance(args[1],(list,tuple)) and list(args[1]) in (['/sbin/ldconfig','-p'],['/usr/sbin/ldconfig','-p']):return
                    raise RuntimeError('remote_CPU_subprocess_forbidden')
                if event in ('socket.connect','socket.getaddrinfo','socket.sendto','os.system'):
                    raise RuntimeError('remote_CPU_network_forbidden')
                if event == 'open':
                    name=args[0]
                    if isinstance(name,(str,bytes)) and str(name).endswith(('.safetensors','.pt','.bin')):
                        raise RuntimeError('remote_CPU_weight_read_forbidden')
                    if name not in ('/dev/null',1,2) and args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
                        require(inside(name),'remote_CPU_non_temp_write_forbidden')
                if event in ('os.mkdir','os.remove','os.rmdir'):
                    fd = args[2] if event == 'os.mkdir' else args[1]
                    require(inside(args[0],fd),'remote_CPU_non_temp_mutation_forbidden')
                if event == 'os.rename':
                    require(inside(args[0],args[2]) and inside(args[1],args[3]),'remote_CPU_non_temp_rename_forbidden')
                if event == 'import' and args[0].split('.')[0] in ('tensorflow','jax','vllm'):
                    raise RuntimeError('remote_CPU_model_library_forbidden')
            sys.addaudithook(guard)
            require(socket.gethostname() == spec['hostname'] and os.getuid() == spec['uid'],'remote_host_or_uid_changed')
            current = worker()
            require(sys.version.split()[0] == spec['python_version'],'remote_Python_version_mismatch')
            versions = {p:metadata.version(p) for p in ('transformers','tokenizers','jinja2','vllm')}
            require(versions == spec['versions'],'remote_package_version_mismatch')
            model = pathlib.Path(spec['model_directory'])
            assets = {n:sha(model/n) for n in spec['files']}
            require(assets == spec['files'],'remote_tokenizer_asset_mismatch')
            package_paths = {n:pathlib.Path(v['path']) for n,v in spec['package_files'].items()}
            require(all(sha(p) == spec['package_files'][n]['sha256'] for n,p in package_paths.items()),'remote_package_file_mismatch')
            from transformers import AutoTokenizer
            tokenizer = AutoTokenizer.from_pretrained(str(model),local_files_only=True,trust_remote_code=False)
            config = json.loads((model/'tokenizer_config.json').read_bytes());template = config['chat_template']
            require(type(tokenizer).__name__ == spec['tokenizer_class'] and isinstance(template,str) and
                hashlib.sha256(template.encode()).hexdigest() == spec['chat_template_sha256'],'remote_loaded_tokenizer_or_template_mismatch')
            seals = {str(p):signature(p) for p in [*(model/n for n in spec['files']),*package_paths.values()]}
            def check():
                require(worker() == current,'remote_worker_identity_changed')
                require(all(signature(pathlib.Path(n)) == value for n,value in seals.items()),'remote_assets_or_packages_changed')
                require(not ('torch' in sys.modules and sys.modules['torch'].cuda.is_initialized()),'remote_CUDA_initialized')
            check()
            pipe.send(dict(type='loaded',worker=current,versions=versions,python_version=sys.version.split()[0],
                tokenizer_class=type(tokenizer).__name__,files=assets,CUDA_initialized=False,
                model_calls=0,http_requests=0,model_weights_read=0))
            while True:
                job = pipe.recv()
                if job['type'] == 'stop':break
                check();started = time.process_time_ns();wire = job['wire']
                require(wire['model'] == spec['model_id'] and wire['max_tokens'] == 1024 and
                    wire['chat_template_kwargs'] == {'enable_thinking':False},'remote_wire_generation_mismatch')
                messages = [{**m,'content':'\n'.join(block['text'] for block in m['content'])}
                    if isinstance(m.get('content'),list) else m for m in wire['messages']]
                kwargs = dict(tools=wire['tools'],chat_template=template,add_generation_prompt=True,
                              return_dict=False,**wire['chat_template_kwargs'])
                ids = tokenizer.apply_chat_template(messages,tokenize=True,**kwargs)
                rendered = tokenizer.apply_chat_template(messages,tokenize=False,**kwargs)
                require(isinstance(ids,list) and all(type(n) is int for n in ids) and isinstance(rendered,str)
                    and tokenizer.encode(rendered,add_special_tokens=False) == ids,'remote_render_encode_disagreement')
                check()
                pipe.send(dict(type='rendered',prompt_tokens=len(ids),cpu_ns=time.process_time_ns()-started,
                    token_ids_sha256=hashlib.sha256(json.dumps(ids,separators=(',',':')).encode()).hexdigest(),
                    rendered_utf8_sha256=hashlib.sha256(rendered.encode()).hexdigest()))
        except BaseException as exc:
            pipe.send(dict(type='fatal',error_type=type(exc).__name__,reason=str(exc)[:300]))
        finally:
            pipe.close()
    def stop_signal(*args):raise InterruptedError('remote_session_interrupted')
    signal.signal(signal.SIGTERM,stop_signal);signal.signal(signal.SIGHUP,stop_signal)
    signal.signal(signal.SIGALRM,stop_signal);signal.alarm(1050)
    def receive_child(timeout):
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            if control.poll(min(.1,max(0,deadline-time.monotonic()))):
                value = control.recv();require(value['type'] != 'fatal',value.get('reason','remote_renderer_failure'))
                return value
            require(child.is_alive(),'remote_renderer_process_exited')
            child_memory()
        raise TimeoutError('remote_renderer_deadline')
    try:
        require(settings['mode'] in ('AUDIT','GATE'),'remote_mode')
        context = multiprocessing.get_context('fork');control,remote = context.Pipe()
        child = context.Process(target=render_process,args=(remote,),name='c6-cpu-tokenizer')
        child.start();remote.close()
        loaded = receive_child(STARTUP_SECONDS)
        require(loaded['type'] == 'loaded','remote_initialization_response')
        pid = child.pid;ticks = pathlib.Path('/proc',str(pid),'stat').read_text().split(') ',1)[1].split()[19]
        meter_identity = digest(dict(pid=pid,ticks=ticks,supervisor_pid=os.getpid(),session_id=session_id,
            program=settings['program_sha256'],boot_id=loaded['worker']['boot_id']))
        identity = dict(tokenizer_identity_hash=digest(identity_projection(spec)),
            worker_process_identity_sha256=loaded['worker']['worker_process_identity_sha256'],
            chat_template_sha256=spec['chat_template_sha256'],content_format='string',context_window=8192,
            renderer_version=RENDERER_VERSION,versions=loaded['versions'],python_version=loaded['python_version'],
            renderer_program_sha256=settings['program_sha256'],meter_process_identity_sha256=meter_identity)
        emit(dict(protocol=PROTOCOL,type='hello',session_id=session_id,identity=identity,loaded=loaded,
            meter_pid=pid,meter_start_ticks=ticks,supervisor_pid=os.getpid(),mode=settings['mode'],
            spec_sha256=digest(spec),independent_server_attestation=False))
        sequence = 0;seen = set();calibration_count = 0
        while True:
            ready,_,_ = select.select([sys.stdin.buffer],[],[],.2)
            worker_quick(loaded['worker'])
            require(child.is_alive(),'remote_renderer_process_exited')
            child_memory()
            if not ready:continue
            raw = sys.stdin.buffer.readline(REQUEST_BYTES+1)
            if not raw:raise EOFError('remote_channel_EOF_without_close')
            request = decode_frame(raw,REQUEST_BYTES)
            require(request.get('protocol') == PROTOCOL and request.get('session_id') == session_id,'remote_request_scope')
            if request.get('type') == 'close':
                require(set(request) == {'protocol','type','session_id','measurements'} and request['measurements'] == measure_count,
                        'remote_close_count_mismatch')
                closed = True;break
            require(set(request) == {'protocol','type','session_id','sequence','request_id','wire_hash','wire','purpose'}
                and request['type'] == 'measure' and type(request['sequence']) is int and request['sequence'] == sequence+1
                and type(request['request_id']) is str and request['request_id'] not in seen and
                request['request_id'] == session_id+':'+str(request['sequence']) and
                request['wire_hash'] == wire_hash(request['wire']),'remote_measure_request_binding')
            purpose = request['purpose'];require(purpose in ('calibration','live'),'remote_measure_purpose')
            if purpose == 'live':
                live_count += 1;require(live_count <= LIVE_LIMIT and calibration_count == CALIBRATION_LIMIT,'remote_live_quota_or_calibration')
            else:
                calibration_count += 1;require(calibration_count <= CALIBRATION_LIMIT and live_count == 0,'remote_calibration_quota')
                require(time.monotonic() < startup_deadline,'remote_calibration_startup_deadline')
            sequence += 1;seen.add(request['request_id']);measure_count += 1
            require(measure_count <= MEASUREMENT_LIMIT,'remote_measurement_quota')
            control.send(dict(type='measure',wire=request['wire']))
            value = receive_child(RPC_SECONDS);require(value.pop('type') == 'rendered','remote_renderer_result')
            emit(dict(protocol=PROTOCOL,type='measurement',session_id=session_id,sequence=sequence,
                request_id=request['request_id'],wire_hash=request['wire_hash'],measurement_status='PASS',**identity,**value))
    except BaseException as exc:
        primary = dict(type=type(exc).__name__,reason=str(exc)[:300])
        try:emit(dict(protocol=PROTOCOL,type='fatal',session_id=session_id,error=primary))
        except BaseException as failure:secondary.append(dict(phase='fatal_frame',type=type(failure).__name__))
    finally:
        try:
            if child is not None:
                if closed and child.is_alive():control.send(dict(type='stop'));child.join(2)
                if child.is_alive():child.terminate();child.join(2)
                if child.is_alive():child.kill();child.join(2)
                require(not child.is_alive(),'remote_child_not_reaped')
        except BaseException as exc:secondary.append(dict(phase='child_cleanup',type=type(exc).__name__))
        try:temporary.cleanup();require(not scratch.exists(),'remote_temp_remains')
        except BaseException as exc:secondary.append(dict(phase='temp_cleanup',type=type(exc).__name__))
        try:emit(dict(protocol=PROTOCOL,type='closed',session_id=session_id,measurements=measure_count,
            child_reaped=child is not None and not child.is_alive(),temporary_directory_removed=not scratch.exists(),
            clean=closed and primary is None and not secondary,primary_exception=primary,secondary_errors=secondary))
        except BaseException:pass
        signal.alarm(0)
    if primary is not None or secondary:raise SystemExit(2)
