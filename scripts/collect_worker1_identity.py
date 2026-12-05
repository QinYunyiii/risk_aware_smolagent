#!/usr/bin/env python3
"""Read-only remote program; run via one separately approved SSH command, no HTTP/TLS handshake."""
import datetime,hashlib,json,os,pathlib,socket,subprocess


def inspect_vllm_metadata(executable, start_seconds):
    """Package metadata is useful audit evidence, not proof of loaded code."""
    environment=pathlib.Path(executable).parent.parent
    files=list(environment.glob('lib/python*/site-packages/vllm-*.dist-info/METADATA'))
    audit={'status':'UNKNOWN','version':'UNKNOWN','reason':'METADATA_MATCH_COUNT_NOT_ONE',
           'guessed_environment':str(environment),'match_count':len(files)}
    if len(files)!=1:return audit
    try:
        path=files[0];s=path.stat()
        audit.update(metadata_path=str(path),mtime=s.st_mtime,ctime=s.st_ctime)
        if max(s.st_mtime,s.st_ctime)>start_seconds:
            audit['reason']='METADATA_NEWER_THAN_PROCESS';return audit
        version=next((x.split(': ',1)[1].strip() for x in path.read_text().splitlines() if x.startswith('Version: ')),None)
        if not version or version=='UNKNOWN':
            audit['reason']='METADATA_VERSION_MISSING';return audit
        audit.update(status='VERIFIED_METADATA_PREDATES_PROCESS',version=version,reason=None)
        return audit
    except (OSError,UnicodeError):
        audit['reason']='METADATA_UNREADABLE';return audit


def ownership_path(worker_id):
    """Exact existing per-Worker records from the reviewed 2026-12-02 launch."""
    if worker_id not in ('worker-0','worker-1'):raise ValueError('unregistered_worker')
    return '/mnt/risk-aware-smolagents/logs/vllm/qwen_gpu0_gpu2_20261202_371c187e/'+worker_id+'.json'


def collect(state_path, *, engineering_pilot=False, worker_id='worker-1'):
    if worker_id not in ('worker-0','worker-1'):raise ValueError('unregistered_worker')
    port={'worker-0':8000,'worker-1':8001}[worker_id]
    if socket.gethostname()!='36f825bcc5da' or os.getuid()!=0:raise RuntimeError('wrong_remote_container_or_user')
    state=json.loads(pathlib.Path(state_path).read_text());pid=state['pid'];proc=pathlib.Path('/proc')/str(pid)
    def identity():
        ticks=proc.joinpath('stat').read_text().split(') ',1)[1].split()[19]
        args=proc.joinpath('cmdline').read_bytes().rstrip(b'\0').decode().split('\0')
        env=dict(x.split('=',1) for x in proc.joinpath('environ').read_bytes().decode().split('\0') if '=' in x)
        return ticks,args,{k:env.get(k) for k in ('CUDA_VISIBLE_DEVICES','RISK_AGENT_DEPLOYMENT_ID')}
    ticks,args,env=identity()
    if (state['worker_id']!=worker_id or state['port']!=port or ticks!=state['proc_start_ticks']
        or env['CUDA_VISIBLE_DEVICES']!=str(state['physical_gpu_id']) or env['RISK_AGENT_DEPLOYMENT_ID']!=state['deployment_id']):raise RuntimeError('worker_ownership_changed')
    def arg(name):return args[args.index(name)+1]
    if any(a=='--api-key' or a.startswith('--api-key=') for a in args):raise RuntimeError('credential_in_argv_refuse_capture')
    model=pathlib.Path(state['model_path'])
    if str(model) not in args or arg('--port')!=str(port) or arg('--host')!='127.0.0.1':raise RuntimeError('model_endpoint_changed')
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
        if f[1]==f'0100007F:{port:04X}' and f[3]=='0A':listener=any(str(p.readlink())=='socket:['+f[9]+']' for p in proc.joinpath('fd').iterdir())
    gpu=subprocess.run(['nvidia-smi','--id='+str(state['physical_gpu_id']),'--query-gpu=index,uuid,memory.used,utilization.gpu','--format=csv,noheader,nounits'],check=True,capture_output=True,text=True,timeout=10).stdout.strip().split(',')
    if gpu[1].strip()!=state['gpu_uuid']:raise RuntimeError('GPU_UUID_changed')
    cert=arg('--ssl-certfile');ca=pathlib.Path('/root/.config/risk-agent/tls/ca.crt')
    der=subprocess.run(['/usr/bin/openssl','x509','-in',cert,'-outform','DER'],check=True,capture_output=True,timeout=5).stdout
    before=(ticks,args,env);after=identity()
    if before!=after:raise RuntimeError('worker_changed_during_audit')
    started=datetime.datetime.fromtimestamp(start_seconds,datetime.timezone.utc).isoformat()
    version_audit=inspect_vllm_metadata(args[0],start_seconds)
    if version_audit['status']=='UNKNOWN' and not engineering_pilot:
        raise RuntimeError('running_vllm_version_not_unambiguously_attestable')
    defaults=model/'generation_config.json'
    return {'hostname':socket.gethostname(),'uid':os.getuid(),'worker_id':worker_id,'host':arg('--host'),'port':port,
        'pid':pid,'process_start_ticks':ticks,'process_start_time':started,'deployment_id':state['deployment_id'],
        'deployment_ownership_verified':True,'listener_owned_by_process':listener,'process_alive_before_after':True,
        'worker_process_identity_sha256':hashlib.sha256(json.dumps(before,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
        'physical_gpu_id':state['physical_gpu_id'],'gpu_uuid':gpu[1].strip(),'gpu_memory_used_MiB':int(gpu[2]),'gpu_utilization_percent':int(gpu[3]),
        'vllm_version':version_audit['version'],'vllm_version_status':version_audit['status'],'vllm_version_audit':version_audit,
        'engineering_pilot_only':engineering_pilot,'research_dataset_eligible':False,
        'model_id':arg('--served-model-name'),'model_path':str(model),'weights':weights,
        'weight_file_times':weight_times,'weight_files_predate_process_start':all(max(v.values())<=start_seconds for v in weight_times.values()),
        'context_window':int(arg('--max-model-len')),'dtype':arg('--dtype'),'tool_call_parser':arg('--tool-call-parser'),
        'automatic_tool_choice':'--enable-auto-tool-choice' in args,
        'model_generation_defaults':json.loads(defaults.read_text()) if defaults.exists() else None,
        'peer_certificate_sha256':hashlib.sha256(der).hexdigest(),'ca_sha256':hashlib.sha256(ca.read_bytes()).hexdigest(),
        'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}


if __name__=='__main__':
    import sys,argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker-id',choices=('worker-0','worker-1'),default='worker-1')
    parser.add_argument('--engineering-pilot',action='store_true',help='Record unresolved package metadata as UNKNOWN for an engineering pilot only')
    options=parser.parse_args()
    # Ownership record was created by the reviewed deployment; absence/mismatch stops, no discovery/failover.
    path=ownership_path(options.worker_id)
    try:print(json.dumps(collect(path,engineering_pilot=options.engineering_pilot,worker_id=options.worker_id),sort_keys=True))
    except Exception as exc:
        print(json.dumps({'status':'BLOCKED','error_type':type(exc).__name__}),file=sys.stderr);raise SystemExit(2)
