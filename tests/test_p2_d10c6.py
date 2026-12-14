"""C6 uses synthetic identities/SDKs only. No positive production consent is issued."""
from __future__ import annotations
import ast
from datetime import datetime,timedelta,timezone
import copy
import hashlib
import io
import json
from pathlib import Path
import socket
import tarfile
from types import SimpleNamespace
import uuid

import certifi
import httpx2
import pytest
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.live_gate_authorization import NonceLedger,LiveAdmissionDenied
from risk_agent.intervention.live_preflight import git_head
from risk_agent_epr.live.contracts import C4,C6,ROLE,bindings,sha,validate_grant
from risk_agent_epr.live.c6_proposal import manifest_c6,verify_c5
from risk_agent_epr.live.admission import _open,open_c6_parent
from risk_agent_epr.live.preflight import SinglePreflight
from risk_agent_epr.live.runner import SingleTaskRunner
from risk_agent_epr.integration.context_budget import ContextMeter,fixture_meter,ContextBlocked
from test_p2_d10c4_admission import SDKFixture
from test_p2_d93_production import FakeIdentity
import test_p2_d93_production as d93_fixture

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.timeout(240)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*a,**k):
        raise AssertionError('C6_OFFLINE_NETWORK_FORBIDDEN')
    monkeypatch.setattr(socket.socket,'connect',deny)
    monkeypatch.setattr(socket.socket,'connect_ex',deny)
    monkeypatch.setattr(socket,'getaddrinfo',deny)
    monkeypatch.setenv('RISK_AGENT_API_KEY','c6-fixture-not-a-real-key')
    monkeypatch.setenv('RISK_AGENT_CA_BUNDLE',certifi.where())


def proposal():
    return manifest_c6(ROOT,code_freeze_commit='f'*40,
                       run_id='p2_d10c6_single_20261212T000000Z_'+uuid.uuid4().hex[:8])


def grant(manifest,raw):
    now = datetime.now(timezone.utc)
    return dict(bindings(manifest,hashlib.sha256(raw).hexdigest(),git_head(ROOT),
        RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml'),protocol=C6),
        reference='fixture:'+uuid.uuid4().hex,nonce='fixture:'+uuid.uuid4().hex,
        # Model an already active fixture under local UTC steps. Keep its 14,402 s lifetime.
        issued_at=(now-timedelta(seconds=8)).isoformat(),
        expires_at=(now+timedelta(hours=4, seconds=-6)).isoformat(),evidence_role=ROLE)


def setup(tmp_path,*,ledger=None):
    manifest = proposal();raw = json.dumps(manifest).encode();g = grant(manifest,raw)
    ledger = ledger or NonceLedger(tmp_path/'fixture_nonces.sqlite3')
    parent = _open(root=ROOT,directory=tmp_path/'fixture_parent',manifest=manifest,raw_manifest=raw,
                   grant=g,witness=None,offline=True,ledger=ledger,protocol=C6)
    return parent


def context_document(doc,profile):
    meta = doc['metadata'];meta.update(vllm_version='0.34.0',vllm_version_status='VERIFIED_METADATA_PREDATES_PROCESS',
        vllm_version_audit=dict(status='VERIFIED_METADATA_PREDATES_PROCESS',version='0.34.0',reason=None))
    return dict(schema='p2_d10c6_current_context_identity_v1',
        **{k:profile[k] for k in ('files','chat_template_source','chat_template_sha256','content_format')},
        worker_id='worker-0',model_id='Qwen/Qwen3-8B',context_window=8192,tokenizer_class='Qwen2Tokenizer',
        versions={**profile['versions'],'vllm':'0.34.0'},
        worker_process_identity_sha256=meta['worker_process_identity_sha256'],pid=meta['pid'],
        process_start_ticks=str(meta['process_start_ticks']),content_format_log=[{'fixture_only':True}],
        tokenizer_bytes_read=15881072,independent_server_attestation=False)


def ready(tmp_path,monkeypatch,*,mutation=None,meter=None):
    parent = setup(tmp_path)
    original = d93_fixture.packet
    def packet(*args,**kwargs):
        value = original(*args,**kwargs);doc = value['document']
        doc['context_identity'] = context_document(doc,parent.manifest['identity_requirements']['context_profile'])
        if mutation:
            mutation(doc)
        return value
    monkeypatch.setattr(d93_fixture,'packet',packet)
    if meter is not None:
        import risk_agent_epr.integration.context_budget as cb
        monkeypatch.setattr(cb,'fixture_meter',lambda:meter(parent))
    identity = FakeIdentity(parent)
    preflight = SinglePreflight(parent,tmp_path/'preflight',fixture=identity.fixture())
    proof = preflight(parent.binding);parent.accept_preflight(preflight,proof)
    return parent,identity


class C6SDK(SDKFixture):
    def __init__(self,parent,*,usage_delta=0,**kwargs):
        super().__init__(parent,**kwargs);self.usage_delta = usage_delta

    def __call__(self,phase):
        old = super().__call__(phase)
        def reply(request):
            body = json.loads(request.content);response = old.handle_request(request);data = response.json()
            n = self.parent.context_meter.count(body)+self.usage_delta
            data['usage'] = dict(prompt_tokens=n,completion_tokens=12,total_tokens=n+12)
            if self.mutation == 'unknown_usage':
                data['usage'] = {}
            if self.mutation == 'truncated' and phase == 'EPR':
                data['choices'][0].update(finish_reason='length',message=dict(role='assistant',content='truncated',tool_calls=None))
            response.close()
            return httpx2.Response(200,json=data)
        return httpx2.MockTransport(reply)


def test_C5_protected_history_and_all_blobs_remain_unchanged():
    evidence = verify_c5(ROOT)
    assert evidence['protected_files'] == 16 and evidence['c4_inventory']['files'] == 125


def test_C6_proposal_is_new_scope_and_never_authorization():
    manifest = proposal()
    assert manifest['stage'] == 'P2-D10-C6' and not manifest['renderer_prepared']
    assert manifest['nonce'] is manifest['approval_reference'] is None and not manifest['run_created']
    assert manifest['execution_order'] == ['CONTINUE','EPR','REPLAN']
    assert manifest['budget']['cohort_maximum']['joint_tokens'] == 118432
    assert manifest['preflight']['ssh_limit'] == 2 and manifest['preflight']['authenticated_GET_limit'] == 1
    assert manifest['preflight']['maximum_weight_read_bytes'] == 16381550382


@pytest.mark.parametrize('field',['schema','final_head','manifest_sha256','fault_config_hash','context_identity_hash',
                                'execution_order','identity_requirements','nonce_scope'])
def test_C6_wrong_grant_never_opens_parent_or_claims(tmp_path,field):
    import sqlite3
    manifest = proposal();raw = json.dumps(manifest).encode();g = grant(manifest,raw);g[field] = 'WRONG'
    ledger = NonceLedger(tmp_path/'fixture_denied.sqlite3')
    with pytest.raises(LiveAdmissionDenied):
        _open(root=ROOT,directory=tmp_path/'denied',manifest=manifest,raw_manifest=raw,grant=g,
              witness=None,offline=True,ledger=ledger,protocol=C6)
    with sqlite3.connect(ledger.path) as db:
        assert db.execute('SELECT COUNT(*) FROM claims').fetchone()[0] == 0
    assert not (tmp_path/'denied').exists()


def test_C6_fake_witness_cannot_open_production_ledger(monkeypatch):
    import risk_agent_epr.live.admission as admission
    monkeypatch.setattr(admission,'_open_local_ledger',lambda:pytest.fail('production ledger touched'))
    with pytest.raises(LiveAdmissionDenied):
        open_c6_parent(root=ROOT,grant_bytes=b'{}',confirmation_witness={})


@pytest.mark.parametrize('claim',['approval','nonce','run'])
def test_C6_partial_claim_is_recorded_without_reuse(tmp_path,claim,monkeypatch):
    from risk_agent_epr.integration.recorder import CandidateAuditFailure
    ledger = NonceLedger(tmp_path/'fixture_failure.sqlite3');original = ledger.claim_record
    def fail(key,digest):
        if key.startswith('d10c6:'+claim+':'):
            raise OSError('fixture claim unavailable')
        return original(key,digest)
    monkeypatch.setattr(ledger,'claim_record',fail)
    with pytest.raises(OSError):
        setup(tmp_path,ledger=ledger)
    receipts = list(tmp_path.glob('*.admission_failure.json'))
    assert len(receipts) == 1
    row = json.loads(receipts[0].read_bytes())
    assert row['claim_progress'][claim] == 'attempting' and row['authorization_reusable'] is False
    assert row['primary_exception']['type'] == 'OSError'


@pytest.mark.parametrize('field',['files','chat_template_sha256','content_format','context_window','tokenizer_class',
                                'versions','worker_process_identity_sha256','pid','process_start_ticks'])
def test_C6_current_worker_change_rejected_before_GET_and_models(tmp_path,monkeypatch,field):
    def mutate(doc):
        doc['context_identity'][field] = 'CHANGED'
    with pytest.raises(LiveAdmissionDenied):
        ready(tmp_path,monkeypatch,mutation=mutate)


def test_C6_full_mock_two_SSH_one_GET_three_independent_branches(tmp_path,monkeypatch):
    from risk_agent_epr.live.c6_audit import accounting_receipt,audit_run
    from risk_agent_epr.live.c6_results import strict_verdict
    from risk_agent.intervention.model_backed_runner import write_json,publish_manifest
    parent,identity = ready(tmp_path,monkeypatch);sdk = C6SDK(parent)
    runner = SingleTaskRunner(parent,fixture_provider=sdk);result = runner.run()
    assert parent.closed and not parent.failed and len(identity.ssh) == 2 and len(identity.gets) == 1
    assert runner.eligibility['eligible'] and len(runner.sources) == 1
    assert [b['action'] for b in result['branches']] == ['CONTINUE','EPR','REPLAN']
    assert [b['y'] for b in result['branches']] == [1,1,1]
    accounting = accounting_receipt(parent,runner)
    assert accounting['valid'] and accounting['isolation_valid'] and accounting['cleanup_valid']
    assert len(sdk.calls) == parent.session.model_requests == sum(p['model_requests'] for p in accounting['providers'])
    verdict = strict_verdict(result,eligibility=runner.eligibility,accounting_valid=True,isolation_valid=True,cleanup_valid=True)
    assert verdict['status'] == 'PASS'
    write_json(parent.output/'final_result.json',result);write_json(parent.output/'accounting.json',accounting)
    publish_manifest(parent.output)
    audited = audit_run(parent.output)
    assert audited['verdict']['status'] == 'PASS' and audited['labels_rewritten'] is False


@pytest.mark.parametrize('role',['source','CONTINUE','candidate','final','REPLAN'])
@pytest.mark.parametrize('tokens',[6656,6657])
def test_C6_all_request_roles_use_live_window_limit(tmp_path,monkeypatch,role,tokens):
    baseline = fixture_meter()
    def meter(parent):
        def count(wire):
            choice = wire.get('tool_choice')
            actual = choice['function']['name'] if isinstance(choice,dict) else parent.active['name']
            target = {'candidate':'epr_candidate_plan','final':'final_answer'}.get(role,role)
            return tokens if actual == target else baseline.count(wire)
        return ContextMeter('SYNTHETIC_C6_BOUNDARY',count)
    parent,_ = ready(tmp_path,monkeypatch,meter=meter);sdk = C6SDK(parent)
    runner = SingleTaskRunner(parent,fixture_provider=sdk)
    if tokens == 6657 and role in ('source','CONTINUE','REPLAN'):
        with pytest.raises(BaseException):runner.run()
    else:
        result = runner.run()
        epr = next(b for b in result['branches'] if b['action'] == 'EPR')
        if tokens == 6657:
            assert epr['status'] == 'BLOCKED_CONTEXT_BUDGET' and epr['y'] is None
            assert epr['candidate_requests'] == (0 if role == 'candidate' else 1)
            assert epr['final_answer_requests'] == 0
        else:
            assert epr['status'] == 'VERIFIED'
    target_phase = 'EPR' if role in ('candidate','final') else role
    if tokens == 6657:
        calls = [(p,b) for p,b in sdk.calls if p == target_phase]
        assert len(calls) == (1 if role == 'final' else 0)
    assert all(c.is_closed for a in runner.clients for c in a.http_clients)


def test_C6_usage_mismatch_stops_once_and_cleans_up(tmp_path,monkeypatch):
    parent,_ = ready(tmp_path,monkeypatch);sdk = C6SDK(parent,usage_delta=1)
    runner = SingleTaskRunner(parent,fixture_provider=sdk)
    with pytest.raises(BaseException):runner.run()
    assert parent.failed and len(sdk.calls) == 1 and not runner.results
    assert all(c.is_closed for a in runner.clients for c in a.http_clients)


def test_C6_actual_wire_changed_after_measurement_never_delegates(tmp_path,monkeypatch):
    from risk_agent_epr.live.provider import SingleTaskProvider
    original = SingleTaskProvider._send
    def changed(self,request,backend):
        body = json.loads(request.content);body['messages'][0]['content'] += ' tampered'
        return original(self,httpx2.Request(request.method,request.url,headers=request.headers,json=body),backend)
    monkeypatch.setattr(SingleTaskProvider,'_send',changed)
    parent,_ = ready(tmp_path,monkeypatch);sdk = C6SDK(parent);runner = SingleTaskRunner(parent,fixture_provider=sdk)
    with pytest.raises(BaseException):runner.run()
    assert not sdk.calls and parent.failed


def test_C6_untriggered_source_never_starts_branches(tmp_path,monkeypatch):
    from risk_agent_epr.live import c6_results
    original = c6_results.source_eligibility
    def ineligible(directory,prefix,pair):
        row = original(directory,prefix,pair)
        return {**row,'eligible':False,'status':'NO_ELIGIBLE_CHECKPOINT'}
    monkeypatch.setattr(c6_results,'source_eligibility',ineligible)
    parent,_ = ready(tmp_path,monkeypatch);sdk = C6SDK(parent)
    result = SingleTaskRunner(parent,fixture_provider=sdk).run()
    assert result['status'] == 'NO_ELIGIBLE_CHECKPOINT' and result['branches'] == []
    assert parent.closed and [p for p,_ in sdk.calls] == ['source']


@pytest.mark.parametrize('mutation',['not_triggered','wrong_tool','second_call','no_visible_error','no_checkpoint'])
def test_C6_source_eligibility_requires_actual_fault_and_visible_prefix(tmp_path,mutation):
    from risk_agent_epr.live.c6_results import source_eligibility
    event = dict(triggered=True,fault_type='F2_API_503',tool_name='read_csv',call_index=1)
    prefix = [{'role':'tool','content':'503 Service Unavailable'}];pair = {'six_hashes':{}}
    if mutation == 'not_triggered':event['triggered'] = False
    elif mutation == 'wrong_tool':event['tool_name'] = 'filter_rows'
    elif mutation == 'second_call':event['call_index'] = 2
    elif mutation == 'no_visible_error':prefix = []
    else:pair = None
    (tmp_path/'fault_events.json').write_text(json.dumps([event]))
    assert source_eligibility(tmp_path,prefix,pair)['eligible'] is False


def good_result():
    checks = {k:True for k in ('result','typed_result','exact_orders','exact_inventory','idempotency_count',
        'idempotency_business_identity','immutable_file:data/a.csv','immutable_file:data/b.csv','exact_files')}
    return dict(status='PAIRED_SINGLE_TASK_COMPLETE',branches=[dict(action=a,y=1,status='VERIFIED',
        verifier=dict(passed=True,checks=checks.copy()),budget=dict(steps_verified=True,final_dispatch_completed=True))
        for a in ('CONTINUE','EPR','REPLAN')])


@pytest.mark.parametrize('fault',['contract_y1','missing_check','false_check','not_dispatched','steps','null','order','accounting','isolation','cleanup'])
def test_C6_strict_success_does_not_rewrite_raw_labels(fault):
    from risk_agent_epr.live.c6_results import strict_verdict
    result = good_result();epr = result['branches'][1]
    flags = dict(accounting_valid=True,isolation_valid=True,cleanup_valid=True)
    if fault == 'contract_y1':epr['status'] = 'FINAL_ANSWER_CONTRACT_FAILURE'
    elif fault == 'missing_check':epr['verifier']['checks'].pop('result')
    elif fault == 'false_check':epr['verifier']['checks']['result'] = False
    elif fault == 'not_dispatched':epr['budget']['final_dispatch_completed'] = False
    elif fault == 'steps':epr['budget']['steps_verified'] = False
    elif fault == 'null':epr['y'] = None
    elif fault == 'order':result['branches'].reverse()
    else:flags[fault+'_valid'] = False
    before = copy.deepcopy(result)
    assert strict_verdict(result,eligibility={'eligible':True},**flags)['status'] == 'BLOCKED'
    assert result == before


@pytest.mark.parametrize('text',['yes','批准执行 P2-D10-C4','不批准执行 P2-D10-C6','{"approved":true}'])
def test_C6_negative_event_never_issues_production_witness(text):
    from risk_agent.intervention.user_confirmed_admission import witness_c6_user_message
    now = datetime.now(timezone.utc)
    with pytest.raises(LiveAdmissionDenied):
        witness_c6_user_message(user_message=text,user_event_id='user:tty:synthetic-negative',final_head='a'*40,
            manifest_sha256='b'*64,approval_reference=C6.approval_prefix+'negative',scope_hash='c'*64,
            issued_at=now.isoformat(),expires_at=(now+timedelta(hours=1)).isoformat())


def test_C6_default_host_plan_performs_no_authorization(monkeypatch,tmp_path):
    from risk_agent_epr.live.c6_host import plan
    result = plan(tmp_path)
    assert result['production_nonce_claims'] == result['real_network_requests'] == 0
    assert result['status'] == 'PLAN_ONLY_NO_AUTHORIZATION'


def test_C6_terminal_rejects_non_TTY(monkeypatch):
    from risk_agent_epr.live.c6_host import terminal_confirmation
    import builtins
    class Stream(io.StringIO):
        def fileno(self):return 123
    monkeypatch.setattr(builtins,'open',lambda *a,**k:Stream())
    monkeypatch.setattr('os.isatty',lambda fd:False)
    with pytest.raises(LiveAdmissionDenied):terminal_confirmation('scope','exact')


def test_C6_readiness_pending_stops_before_meter_and_ledger(tmp_path,monkeypatch):
    from risk_agent_epr.live import c6_validation as v
    manifest = proposal()
    monkeypatch.setattr(v,'require_clean_worktree',lambda root:None)
    monkeypatch.setattr(v,'verify_c5',lambda root:None)
    monkeypatch.setattr(v,'validate_manifest',lambda *a:None)
    with pytest.raises(LiveAdmissionDenied):
        v.validate_readiness(ROOT,manifest,dict(status='C6_OFFLINE_COMPATIBILITY_PASS_RENDERER_PENDING'))


def export_inventory(files):
    return dict(schema='p2_d10c6_renderer_export_v1',tokenizer_class='Qwen2Tokenizer',CUDA_initialized=False,
        http_requests=0,production_nonce_claims=0,model_weights_read=0,python_version=[3,12,3],
        packages=dict(transformers='5.22.2',tokenizers='0.23.3',jinja2='3.1.6'),
        files=files,total_bytes=sum(x['size_bytes'] for x in files.values()))


def tar_payload(*,bad=None):
    files = {'bundle/'+name:dict(size_bytes=2,sha256=hashlib.sha256(b'{}').hexdigest()) for name in
        ('tokenizer.json','tokenizer_config.json','merges.txt','vocab.json')}
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw,mode='w') as archive:
        for index,(name,spec) in enumerate(files.items()):
            member = tarfile.TarInfo(name);member.size = 2
            if index == 0 and bad == 'traversal':member.name = '../escape'
            if index == 0 and bad == 'link':member.type = tarfile.SYMTYPE;member.linkname = '/tmp/escape'
            if index == 0 and bad == 'size':member.size = 1
            data = b'xx' if index == 0 and bad == 'hash' else b'{}'
            archive.addfile(member,io.BytesIO(data))
            if index == 0 and bad == 'duplicate':archive.addfile(member,io.BytesIO(data))
    raw.seek(0)
    if bad == 'missing':files['site-packages/required.py'] = dict(size_bytes=2,sha256=hashlib.sha256(b'{}').hexdigest())
    return raw,export_inventory(files)


@pytest.mark.parametrize('bad',[None,'traversal','link','size','hash','duplicate','missing'])
def test_C6_export_is_exact_bounded_regular_files_only(tmp_path,bad):
    from risk_agent_epr.live.c6_prepare import extract_export
    raw,inventory = tar_payload(bad=bad)
    if bad is None:
        assert extract_export(raw,inventory,tmp_path/'export')['files'] == 4
    else:
        with pytest.raises(LiveAdmissionDenied):extract_export(raw,inventory,tmp_path/'export')
    assert not (tmp_path/'escape').exists()


def test_C6_remote_program_and_exporter_are_finite_and_no_execution_on_import():
    import inspect
    from risk_agent_epr.live.c6_export import remote_export
    from risk_agent_epr.live.c6_remote_identity import collect_context_identity
    ast.parse(inspect.getsource(remote_export));ast.parse(inspect.getsource(collect_context_identity))
    source = inspect.getsource(remote_export)
    assert 'local_files_only=True' in source and "os.environ.update(CUDA_VISIBLE_DEVICES=''" in source
    assert "'EXPORT:'+digest" in source and 'signal.alarm(1800)' in source


def test_C6_schema_accepts_pending_proposal_without_external_refs():
    import subprocess
    schema = json.loads((ROOT/'schemas/p2_d10c6_live_admission_v1.schema.json').read_bytes())
    payload = json.dumps(dict(schema=schema,documents=[proposal()]))
    result = subprocess.run(['/usr/bin/python3',str(ROOT/'scripts/validate_p2_d10b_json.py')],
        input=payload,text=True,capture_output=True,check=True)
    assert json.loads(result.stdout)['external_requests'] == 0


def test_C6_current_collector_stable_read_and_resolved_metadata_alias(tmp_path,monkeypatch):
    import pathlib
    import os
    from risk_agent_epr.live.c6_remote_identity import collect_context_identity
    actual_path = type(tmp_path)
    model = tmp_path/'model';model.mkdir()
    config = dict(tokenizer_class='Qwen2Tokenizer',chat_template='test actual template')
    for name in ('merges.txt','tokenizer.json','tokenizer_config.json','vocab.json'):
        (model/name).write_text(json.dumps(config) if name == 'tokenizer_config.json' else '{}')
        os.utime(model/name,ns=(0,0))
    proc = tmp_path/'proc/123';proc.mkdir(parents=True)
    (proc/'stat').write_text('123 (worker) '+' '.join(['S']+['0']*18+['555']))
    environment = tmp_path/'environment';(environment/'bin').mkdir(parents=True)
    (proc/'cmdline').write_bytes(('\0'.join([str(environment/'bin/python'),str(model)])+'\0').encode())
    packages = environment/'lib/python3.12/site-packages';packages.mkdir(parents=True)
    (environment/'lib/python3.1').symlink_to('python3.12',target_is_directory=True)
    for name,version in dict(vllm='0.34.0',transformers='5.22.2',tokenizers='0.23.3',jinja2='3.1.6').items():
        metadata = packages/(name+'-'+version+'.dist-info');metadata.mkdir();(metadata/'METADATA').write_text('Version: '+version+'\n')
        module = packages/name;module.mkdir();(module/'__init__.py').write_text('# public module\n')
    log = tmp_path/'worker.log';log.write_text("(APIServer pid=123) Detected content format to be 'string'\n")
    meta = dict(pid=123,process_start_ticks='555',process_start_time='2099-01-01T00:00:00+00:00',
        model_path=str(model),deployment_id='fixture',worker_id='worker-0',model_id='Qwen/Qwen3-8B',
        worker_process_identity_sha256='f'*64,context_window=8192)
    def mapped(value):
        if str(value) == '/proc':return tmp_path/'proc'
        if str(value) == '/mnt/risk-aware-smolagents/logs/vllm':return tmp_path/'logs'
        return actual_path(value)
    log_target = tmp_path/'logs/fixture';log_target.mkdir(parents=True);(log_target/'worker-0.log').write_text(log.read_text())
    with monkeypatch.context() as local:
        local.setattr(pathlib,'Path',mapped)
        result = collect_context_identity({'metadata':meta})
    assert result['versions']['vllm'] == '0.34.0' and result['content_format'] == 'string'
    assert result['files']['tokenizer_config.json'] == sha(model/'tokenizer_config.json')
    assert meta['vllm_version_status'] == 'VERIFIED_METADATA_PREDATES_PROCESS'


def test_C6_terminal_host_keeps_one_mock_witness_in_same_process(tmp_path,monkeypatch):
    import risk_agent_epr.live.c6_host as host
    import risk_agent_epr.live.admission as admission
    import risk_agent_epr.live.c6_validation as validation
    import risk_agent_epr.live.runner as runner
    (tmp_path/Path(C6.manifest).parent).mkdir(parents=True)
    (tmp_path/C6.manifest).write_text('{}');(tmp_path/C6.acceptance).write_text('{}')
    calls = [];witness = object()
    monkeypatch.setattr(validation,'validate_readiness',lambda *a:calls.append('readiness'))
    monkeypatch.setattr(host,'git_head',lambda root:'f'*40)
    monkeypatch.setattr(host,'terminal_confirmation',lambda prompt,exact:(calls.append('terminal') or exact))
    def issue(**kwargs):
        assert kwargs['user_event_id'].startswith('user:tty:')
        assert kwargs['user_message'].startswith('批准执行 P2-D10-C6 '+'f'*40)
        calls.append('synthetic_grant_factory');return b'SYNTHETIC_NOT_A_GRANT',witness
    def execute(**kwargs):
        assert kwargs['confirmation_witness'] is witness and kwargs['protocol'] is C6
        calls.append('synthetic_execute');return {'synthetic':True}
    monkeypatch.setattr(admission,'c6_grant_from_trusted_user_event',issue)
    monkeypatch.setattr(runner,'execute_live',execute)
    assert host.run_from_terminal(tmp_path) == {'synthetic':True}
    assert calls == ['readiness','terminal','synthetic_grant_factory','synthetic_execute']


def test_C6_partial_claim_and_audit_failure_preserve_both_errors(tmp_path,monkeypatch):
    import risk_agent_epr.live.admission as admission
    from risk_agent_epr.integration.recorder import CandidateAuditFailure
    ledger = NonceLedger(tmp_path/'fixture_combination.sqlite3')
    def primary(*a):raise OSError('fixture primary claim failure')
    def secondary(*a):raise PermissionError('fixture secondary audit failure')
    monkeypatch.setattr(ledger,'claim_record',primary)
    monkeypatch.setattr(admission,'write_json',secondary)
    with pytest.raises(CandidateAuditFailure) as caught:
        setup(tmp_path,ledger=ledger)
    assert caught.value.primary['type'] == 'OSError'
    assert any(e['type'] == 'PermissionError' for e in caught.value.audit_errors)


@pytest.mark.parametrize('bad',['added','changed','symlink'])
def test_C6_runtime_seal_rejects_changed_packages(tmp_path,monkeypatch,bad):
    from risk_agent_epr.live.c6_renderer import runtime_members
    environment = tmp_path/'environment';package = environment/'lib/python3.12/site-packages/package'
    package.mkdir(parents=True);source = package/'__init__.py';source.write_text('original')
    if bad == 'symlink':
        source.unlink();source.symlink_to(tmp_path/'outside')
        with pytest.raises(LiveAdmissionDenied):runtime_members(tmp_path,environment)
    else:
        before = {n:sha(tmp_path/n) for n in runtime_members(tmp_path,environment)}
        if bad == 'added':(package/'extra.py').write_text('added')
        else:source.write_text('modified')
        after = {n:sha(tmp_path/n) for n in runtime_members(tmp_path,environment)}
        assert before != after


@pytest.mark.parametrize('fault',[None,'failure','error','skip','hash','count','missing_suite','missing_scenario','code','input_receipt'])
def test_C6_four_independent_receipts_reject_inconsistent_evidence(tmp_path,monkeypatch,fault):
    from xml.etree import ElementTree as ET
    from risk_agent_epr.live import c6_offline as audit
    from test_p2_d10c5_acceptance import xml_for
    legacy = audit.legacy_audit(ROOT)
    historical = audit.read(ROOT/'docs/phase2/audits/p2_d10c5_final_20261211_test_freeze.json')
    monkeypatch.setattr(audit,'c6_dependencies',lambda root:{'synthetic':'code'})
    frozen = dict(stage=C6.stage,code_hashes={'synthetic':'code'},suites={})
    def write(path,value):path.write_text(json.dumps(value))
    for name,files in audit.suites(ROOT).items():
        nodes = ['tests/test_p2_d10c6.py::synthetic'] if name == 'c6_new' else historical['suites']['new' if name == 'c5_regression' else name]['nodeids']
        frozen['suites'][name] = dict(files=files,nodeids=nodes,count=len(nodes),nodeids_sha256=canonical_hash(nodes))
    freeze = tmp_path/'freeze.json';write(freeze,frozen)
    for name,spec in frozen['suites'].items():
        directory = tmp_path/name;directory.mkdir();xml = xml_for(spec['nodeids'])
        if name == 'c6_new' and fault in ('failure','error','skip'):
            tag = {'failure':'failure','error':'error','skip':'skipped'}[fault]
            ET.SubElement(xml[0][0],tag);xml[0].set({'failure':'failures','error':'errors','skip':'skipped'}[fault],'1')
        (directory/'junit.xml').write_bytes(ET.tostring(xml))
        receipt = dict(suite=name,exit_code=0,freeze_sha256=sha(freeze),
            code_hashes_sha256=canonical_hash(frozen['code_hashes']),nodeids_sha256=spec['nodeids_sha256'],
            junit_sha256='0'*64 if name == 'c6_new' and fault == 'hash' else sha(directory/'junit.xml'),scenario_sha256={})
        write(directory/'test_receipt.json',receipt)
    summaries = []
    fields = ('branch_status','candidate_requests','final_requests','tool_attempts','native_steps','parent_steps','replan_executed')
    for scenario,values in legacy.SCENARIOS.items():
        if fault == 'missing_scenario' and scenario == 'valid':continue
        path = tmp_path/'main/pytest'/scenario/'c5_scenario.json';path.parent.mkdir(parents=True)
        write(path,dict(scenario=scenario,**dict(zip(fields,values))));summaries.append(path)
    main_receipt = tmp_path/'main/test_receipt.json';receipt = audit.read(main_receipt)
    receipt['scenario_sha256'] = {p.relative_to(tmp_path/'main').as_posix():sha(p) for p in summaries};write(main_receipt,receipt)
    regression = tmp_path/'c5_regression/test_receipt.json';receipt = audit.read(regression)
    receipt['main_receipt_sha256'] = '0'*64 if fault == 'input_receipt' else sha(main_receipt);write(regression,receipt)
    monkeypatch.setattr(legacy,'verify_scenario',lambda path:audit.read(path))
    monkeypatch.setattr(audit,'legacy_audit',lambda root:legacy)
    if fault == 'count':frozen['suites']['c6_new']['count'] += 1;write(freeze,frozen)
    elif fault == 'code':frozen['code_hashes']['synthetic'] = 'changed';write(freeze,frozen)
    elif fault == 'missing_suite':(tmp_path/'provider/test_receipt.json').unlink()
    if fault is None:
        assert audit.validate_test_evidence(ROOT,tmp_path,freeze)['engineering_checks'] == 'PASS'
    else:
        with pytest.raises((LiveAdmissionDenied,ValueError,OSError)):
            audit.validate_test_evidence(ROOT,tmp_path,freeze)


def test_C6_preparation_records_cannot_be_overwritten(tmp_path):
    from risk_agent_epr.live.c6_prepare import write_new_json
    path = tmp_path/'ready.json';write_new_json(path,{'original':True})
    with pytest.raises(FileExistsError):write_new_json(path,{'original':False})
    assert json.loads(path.read_bytes()) == {'original':True}


@pytest.mark.parametrize('mutation',['reject_plan','truncated'])
def test_C6_known_abstention_settles_then_runs_independent_replan(tmp_path,monkeypatch,mutation):
    parent,_ = ready(tmp_path,monkeypatch);sdk = C6SDK(parent,mutation=mutation)
    result = SingleTaskRunner(parent,fixture_provider=sdk).run()
    epr = result['branches'][1]
    assert parent.closed and not parent.failed and epr['y'] is None
    assert epr['status'] == ('REJECT' if mutation == 'reject_plan' else 'TRUNCATED_OUTPUT')
    assert epr['candidate_requests'] == 1 and epr['final_answer_requests'] == epr['tool_attempts'] == 0
    assert result['branches'][2]['action'] == 'REPLAN' and result['branches'][2]['y'] == 1


def test_C6_unknown_usage_keeps_full_reservation_and_stops(tmp_path,monkeypatch):
    parent,_ = ready(tmp_path,monkeypatch);sdk = C6SDK(parent,mutation='unknown_usage')
    runner = SingleTaskRunner(parent,fixture_provider=sdk)
    with pytest.raises(BaseException):runner.run()
    assert parent.failed and len(sdk.calls) == 1
    assert parent.session.prompt_tokens+parent.session.completion_tokens == 9216
    assert all(c.is_closed for a in runner.clients for c in a.http_clients)


@pytest.mark.parametrize('field',['messages','tools','extra'])
def test_C6_EPR_send_integrity_failure_stops_before_replan(tmp_path,monkeypatch,field):
    from risk_agent_epr.live.provider import SingleTaskProvider
    original = SingleTaskProvider._send
    def changed(self,request,backend):
        if self.phase == 'EPR':
            body = json.loads(request.content)
            if field == 'messages':body['messages'][0]['content'] += ' modified'
            elif field == 'tools':body['tools'] = body['tools'][:-1]
            else:body['unapproved_wire_field'] = True
            request = httpx2.Request(request.method,request.url,headers=request.headers,json=body)
        return original(self,request,backend)
    monkeypatch.setattr(SingleTaskProvider,'_send',changed)
    parent,_ = ready(tmp_path,monkeypatch);sdk = C6SDK(parent)
    runner = SingleTaskRunner(parent,fixture_provider=sdk)
    with pytest.raises(BaseException):runner.run()
    assert parent.failed and not any(p in ('EPR','REPLAN') for p,_ in sdk.calls)
    assert all(c.is_closed for a in runner.clients for c in a.http_clients)
