#!/usr/bin/env python3
"""Read-only remote program; run via one separately approved SSH command, no HTTP/TLS handshake."""
import datetime,hashlib,json,os,pathlib,socket,subprocess


def collect(state_path):
    if socket.gethostname()!='36f825bcc5da' or os.getuid()!=0:raise RuntimeError('wrong_remote_container_or_user')
    state=json.loads(pathlib.Path(state_path).read_text());pid=state['pid'];proc=pathlib.Path('/proc')/str(pid)
    def identity():
        ticks=proc.joinpath('stat').read_text().split(') ',1)[1].split()[19]
        args=proc.joinpath('cmdline').read_bytes().rstrip(b'\0').decode().split('\0')
        env=dict(x.split('=',1) for x in proc.joinpath('environ').read_bytes().decode().split('\0') if '=' in x)
        return ticks,args,{k:env.get(k) for k in ('CUDA_VISIBLE_DEVICES','RISK_AGENT_DEPLOYMENT_ID')}
    ticks,args,env=identity()
    if (state['worker_id']!='worker-1' or state['port']!=8001 or ticks!=state['proc_start_ticks']
        or env['CUDA_VISIBLE_DEVICES']!=str(state['physical_gpu_id']) or env['RISK_AGENT_DEPLOYMENT_ID']!=state['deployment_id']):raise RuntimeError('worker_ownership_changed')
    def arg(name):return args[args.index(name)+1]
    if any(a=='--api-key' or a.startswith('--api-key=') for a in args):raise RuntimeError('credential_in_argv_refuse_capture')
    model=pathlib.Path(state['model_path'])
    if str(model) not in args or arg('--port')!='8001' or arg('--host')!='127.0.0.1':raise RuntimeError('model_endpoint_changed')
    btime=int(next(x.split()[1] for x in pathlib.Path('/proc/stat').read_text().splitlines() if x.startswith('btime ')))
    start_seconds=btime+int(ticks)/os.sysconf('SC_CLK_TCK')
    weights={};weight_times={}
    for name in ['config.json','model.safetensors.index.json']+[f'model-{i:05d}-of-00005.safetensors' for i in range(1,6)]:
        h=hashlib.sha256()
        with (model/name).open('rb') as f:
            for block in iter(lambda:f.read(8*1024*1024),b''):h.update(block)
        weights[name]=h.hexdigest()
        s=(model/name).stat();weight_times[name]={'mtime':s.st_mtime,'ctime':s.st_ctime}
    listener=False
    for line in pathlib.Path('/proc/net/tcp').read_text().splitlines()[1:]:
        f=line.split()
        if f[1]=='0100007F:1F41' and f[3]=='0A':listener=any(str(p.readlink())=='socket:['+f[9]+']' for p in proc.joinpath('fd').iterdir())
    gpu=subprocess.run(['nvidia-smi','--id='+str(state['physical_gpu_id']),'--query-gpu=index,uuid,memory.used,utilization.gpu','--format=csv,noheader,nounits'],check=True,capture_output=True,text=True,timeout=10).stdout.strip().split(',')
    if gpu[1].strip()!=state['gpu_uuid']:raise RuntimeError('GPU_UUID_changed')
    cert=arg('--ssl-certfile');ca=pathlib.Path('/root/.config/risk-agent/tls/ca.crt')
    der=subprocess.run(['/usr/bin/openssl','x509','-in',cert,'-outform','DER'],check=True,capture_output=True,timeout=5).stdout
    before=(ticks,args,env);after=identity()
    if before!=after:raise RuntimeError('worker_changed_during_audit')
    started=datetime.datetime.fromtimestamp(start_seconds,datetime.timezone.utc).isoformat()
    exe=pathlib.Path(args[0]);environment=exe.parent.parent
    versions=list(environment.glob('lib/python*/site-packages/vllm-*.dist-info/METADATA'))
    if len(versions)!=1 or max(versions[0].stat().st_mtime,versions[0].stat().st_ctime)>start_seconds:
        raise RuntimeError('running_vllm_version_not_unambiguously_attestable')
    version=next(x.split(': ',1)[1] for x in versions[0].read_text().splitlines() if x.startswith('Version: '))
    defaults=model/'generation_config.json'
    return {'hostname':socket.gethostname(),'uid':os.getuid(),'worker_id':'worker-1','host':arg('--host'),'port':8001,
        'pid':pid,'process_start_ticks':ticks,'process_start_time':started,'deployment_id':state['deployment_id'],
        'deployment_ownership_verified':True,'listener_owned_by_process':listener,'process_alive_before_after':True,
        'worker_process_identity_sha256':hashlib.sha256(json.dumps(before,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
        'physical_gpu_id':state['physical_gpu_id'],'gpu_uuid':gpu[1].strip(),'gpu_memory_used_MiB':int(gpu[2]),'gpu_utilization_percent':int(gpu[3]),'vllm_version':version,
        'model_id':arg('--served-model-name'),'model_path':str(model),'weights':weights,
        'weight_file_times':weight_times,'weight_files_predate_process_start':all(max(v.values())<=start_seconds for v in weight_times.values()),
        'context_window':int(arg('--max-model-len')),'dtype':arg('--dtype'),'tool_call_parser':arg('--tool-call-parser'),
        'automatic_tool_choice':'--enable-auto-tool-choice' in args,
        'model_generation_defaults':json.loads(defaults.read_text()) if defaults.exists() else None,
        'peer_certificate_sha256':hashlib.sha256(der).hexdigest(),'ca_sha256':hashlib.sha256(ca.read_bytes()).hexdigest(),
        'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}


if __name__=='__main__':
    import sys
    # Ownership record was created by the reviewed deployment; absence/mismatch stops, no discovery/failover.
    path='/mnt/risk-aware-smolagents/logs/vllm/qwen_gpu0_gpu2_20261202_371c187e/worker-1.json'
    try:print(json.dumps(collect(path),sort_keys=True))
    except Exception as exc:
        print(json.dumps({'status':'BLOCKED','error_type':type(exc).__name__}),file=sys.stderr);raise SystemExit(2)
