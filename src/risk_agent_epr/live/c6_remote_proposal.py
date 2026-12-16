"""Remote R1 proposals, CPU evidence and pre-nonce admission. No network on import."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.intervention.live_preflight import require_clean_worktree,git_head,tls_metadata
from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent_epr.integration.identity_observation import checked_path,checked_json
from risk_agent_epr.integration.cpu_calibration import MEASUREMENT,MEASUREMENT_SHA256
from .contracts import (C6_REMOTE, C7, C8, C9, C10, D11, D11B, D12, D12R1, D13, D13B, D13C, D13CR1, D13CR2, D14, D15, D17, D18, D19, d13_protocol, timed_pilot, stress_protocol, pilot_protocol, audited_planner_protocol, chain_protocol, planner_for,
                        remote_protocol, require, scoped_inference_protocol, self_hosted_inference_policy, sha)
from .c6_proposal import manifest_c6,c6_dependencies,verify_c5
from .c6_offline import read
from .pilot import D11_MANIFEST_SHA, D11B_MANIFEST_SHA, D12_MANIFEST_SHA, D12R1_MANIFEST_SHA, D13_MANIFEST_SHA
from .c6_remote_spec import remote_spec,calibration_jobs
from .c6_remote_protocol import digest,PROTOCOL,STARTUP_SECONDS,RPC_SECONDS,REQUEST_BYTES,RESPONSE_BYTES

C6_DELIVERY = 'docs/phase2/audits/p2_d10c6_offline_delivery_manifest.json'
C6_DELIVERY_SHA = '02ed6fe000b2c8901b5a332c52e1865c5210e15bd184b2be69e60086fbdba2e6'


R1_DELIVERY = 'docs/phase2/audits/p2_d10c6_remote_r1_tty_delivery_manifest.json'
R1_DELIVERY_SHA = '6b3bf906debb7e767e38d39dfeff4580490475bca3c3b8a71949f7c6056767ee'


C7_DELIVERY = 'docs/phase2/audits/p2_d10c7_delivery_manifest.json'
C7_DELIVERY_SHA = 'acda9e910391e6c922ed12d3b34b37d9f8e2e20679767299e250d909e6142a18'


C8_DELIVERY = 'docs/phase2/audits/p2_d10c8_delivery_manifest.json'
C8_DELIVERY_SHA = '2fb65afa606de0b58ffd79b1afcb6ff92aa7bdb399e358238ccd2a1f2d127c77'


C9_DELIVERY = 'docs/phase2/audits/p2_d10c9_delivery_manifest.json'
C9_DELIVERY_SHA = '376dccede190ff0bcdd409640bacbe3894c3566e2f8abc8ed45c44cab7901cde'


C10_DELIVERY_SHA = '493718de8655b7cf17d1b7961a75fdeafce1207b9f1462b5809d2f071af1b516'


def _verify_delivery(root, path, expected_sha, commit):
    require(sha(root/path) == expected_sha, 'previous_delivery_changed:'+path)
    previous = read(root/path)
    for name, spec in previous['members_excluding_this_manifest'].items():
        require(sha(root/name) == spec['sha256'], 'previous_artifact_changed:'+name)
    for name, spec in previous['source_changes'].items():
        raw = subprocess.check_output(['git','show',commit+':'+name],cwd=root)
        require(hashlib.sha256(raw).hexdigest() == spec['sha256'], 'previous_source_changed:'+name)


def verify_c6_history(root, *, protocol=C6_REMOTE):
    if protocol is D19:
        from .historical_replay import archive
        from .d19_roster import FREEZE, FREEZE_SHA
        binding,_,original = archive(root)
        audit_path = "docs/phase2/audits/p2_d19_offline_review.json"
        proof = read(root/audit_path)
        require(subprocess.check_output(["git","show",D19.base+":"+audit_path],cwd=root)==(root/audit_path).read_bytes()
                and proof["tests"]==sha(root/"docs/phase2/audits/p2_d19_test_results.json")
                and proof["design"]==sha(root/"configs/p2_d19_offline_design.json"),"d19_engineering_binding")
        require(proof["offline"]=="PASS" and proof["history"]["historical_review"]==digest(original)
                and sha(root/FREEZE)==FREEZE_SHA and proof["total"]==2031,"d19_historical_gate")
        return dict(d18=binding["original_review_digest"],d19_a=digest(proof),prior=verify_c6_history(root,protocol=D18))
    require(sha(root/C6_DELIVERY) == C6_DELIVERY_SHA,'remote_C6_delivery_history_changed')
    doc = read(root/C6_DELIVERY)
    for name,spec in {**doc['members_excluding_this_manifest'],**doc['source_changes']}.items():
        raw = subprocess.check_output(['git','show',C6_REMOTE.base+':'+name],cwd=root)
        require(hashlib.sha256(raw).hexdigest() == spec['sha256'],'remote_C6_historical_blob_changed:'+name)
        if name in doc['members_excluding_this_manifest']:
            require(sha(root/name) == spec['sha256'],'remote_C6_historical_artifact_changed:'+name)
    result = dict(c5=verify_c5(root),c6_commit=C6_REMOTE.base,c6_manifest_sha256=C6_DELIVERY_SHA)
    if audited_planner_protocol(protocol):
        require(sha(root/R1_DELIVERY) == R1_DELIVERY_SHA,'C7_R1_delivery_changed')
        for name, spec in read(root/R1_DELIVERY)['members_excluding_this_manifest'].items():
            require(sha(root/name) == spec['sha256'], 'C7_R1_artifact_changed:'+name)
        result.update(remote_r1_commit=C7.base,remote_r1_delivery_sha256=R1_DELIVERY_SHA)
    if scoped_inference_protocol(protocol):
        _verify_delivery(root, C7_DELIVERY, C7_DELIVERY_SHA, C8.base)
        result.update(c7_commit=C8.base,c7_delivery_sha256=C7_DELIVERY_SHA)
    if chain_protocol(protocol):
        _verify_delivery(root, C8_DELIVERY, C8_DELIVERY_SHA, C9.base)
        result.update(c8_commit=C9.base,c8_delivery_sha256=C8_DELIVERY_SHA)
    if protocol is C10 or pilot_protocol(protocol):
        _verify_delivery(root, C9_DELIVERY, C9_DELIVERY_SHA, C10.base)
        result.update(c9_commit=C10.base,c9_delivery_sha256=C9_DELIVERY_SHA)
    if pilot_protocol(protocol):
        from .pilot import verify_predecessor
        _verify_delivery(root, 'docs/phase2/audits/p2_d10c10_delivery_manifest.json', C10_DELIVERY_SHA, D11.base)
        result.update(c10_commit=D11.base, c10_delivery_sha256=C10_DELIVERY_SHA, c10_inventory=verify_predecessor(root))
    if protocol is D11B or stress_protocol(protocol):
        from .pilot_analysis import verify_d11
        result.update(d11_commit=D11B.base, d11=verify_d11(root))
    if stress_protocol(protocol):
        from .pilot_analysis import verify_d11b
        result.update(d11b_commit=D12.base, d11b=verify_d11b(root))
    if timed_pilot(protocol):
        from .pilot_analysis import verify_d12_stop
        result.update(d12_commit=D12R1.base, d12_stop=verify_d12_stop(root))
    if d13_protocol(protocol) or protocol in (D14, D15, D17, D18):
        from .pilot_analysis import verify_d12r1
        result.update(d12r1_commit=D13.base, d12r1=verify_d12r1(root))
    if protocol in (D13B, D13C, D13CR1, D13CR2, D14, D15, D17, D18):
        from .pilot_analysis import verify_d13
        result.update(d13_commit=D13B.base, d13=verify_d13(root))
    if protocol in (D13C, D13CR1, D13CR2, D14, D15, D17, D18):
        from .pilot_analysis import verify_d13b_stop
        result.update(d13b_commit=D13C.base, d13b_stop=verify_d13b_stop(root))
    if protocol in (D13CR1, D13CR2, D14, D15, D17, D18):
        from .pilot_analysis import verify_d13c_stop
        result.update(d13c_commit=D13CR1.base, d13c_stop=verify_d13c_stop(root))
    if protocol in (D13CR2, D14, D15, D17, D18):
        from .pilot_analysis import verify_d13cr1_stop
        result.update(d13cr1_commit=D13CR2.base, d13cr1_stop=verify_d13cr1_stop(root))
    if protocol in (D14, D15, D17, D18):
        from .pilot_analysis import verify_d13cr2
        result.update(d13cr2_commit=D14.base, d13cr2=verify_d13cr2(root))
    if protocol in (D15, D17, D18):
        from .pilot_analysis import verify_d14
        result.update(d14_commit=D15.base, d14=verify_d14(root))
    if protocol in (D17, D18):
        from .pilot_analysis import verify_d15
        from .d17 import verify_d16
        result.update(d15=verify_d15(root), d16_commit=D17.base, d16=verify_d16(root))
    if protocol is D18:
        from .d18 import verify_d17_stop
        result.update(d17_commit=D18.base, d17=verify_d17_stop(root))
    return result


def remote_dependencies(root):
    return dict(sorted({**c6_dependencies(root),MEASUREMENT:MEASUREMENT_SHA256,C6_DELIVERY:C6_DELIVERY_SHA}.items()))


def manifest_remote(root,*,code_freeze_commit,run_id,renderer_audit=None,protocol=C6_REMOTE,delegation_sha256=None):
    from .c6_remote_meter import program_sha
    require(remote_protocol(protocol),'remote_protocol_required')
    prefix = 'p2_'+protocol.namespace
    require(re.fullmatch(prefix+r'_[0-9]{8}T[0-9]{6}Z_[0-9a-f]{8}',run_id) is not None,'remote_run_id')
    # Build the exact unchanged task/budget definition through the C6 factory.
    value = manifest_c6(root,code_freeze_commit=code_freeze_commit,
                        run_id=run_id.replace(prefix+'_','p2_d10c6_single_'))
    spec = remote_spec(root)
    if protocol in (D13CR1, D13CR2, D14, D15, D17, D18, D19):
        require(isinstance(renderer_audit, dict) and renderer_audit.get('sha256') ==
                '973b6fc926c068fcb491089deece8fe88a66535630f5c4a21e8cd0087edb9ea5',
                'D13CR1_fresh_cpu_readiness')
    value.update(schema_version=prefix+'_manifest_v1',stage=protocol.stage,
        previous_delivery_head=protocol.base,previous_manifest_sha256=R1_DELIVERY_SHA if protocol is C7 else C6_DELIVERY_SHA,
        dependencies=remote_dependencies(root),run_id=run_id,
        private_output='runs/phase2_'+prefix+'/'+run_id+'/',grant_schema=protocol.grant_schema,
        renderer_spec=spec,renderer_program_sha256=program_sha(),renderer_audit=renderer_audit,renderer_prepared=renderer_audit is not None,
        context_identity=dict(schema='p2_d10c6_remote_renderer_binding_v1',spec_sha256=digest(spec),
                              protocol=PROTOCOL,backend='PERSISTENT_SSH_CPU'),
        connection_limits=dict(identity_preflight_ssh=2,renderer_persistent_ssh=1,total_gate_ssh=3,GET=1),
        renderer_limits=dict(startup_seconds=STARTUP_SECONDS,rpc_seconds=RPC_SECONDS,request_bytes=REQUEST_BYTES,
            response_bytes=RESPONSE_BYTES,calibration_RPC=17,live_RPC=21,total_RPC=38,
            stderr_bytes=1024*1024,RSS_max_bytes=2*1024**3,
            automatic_reconnect=0,automatic_retries=0,CPU_threads=1),
        entry=dict(module='risk_agent_epr.live.runner.execute_live',CLI='scripts/run_'+prefix+'.py',
                   CLI_default='plan',actual_TTY_confirmation_required=True,scope_overrides=False))
    if audited_planner_protocol(protocol):
        planner = planner_for(protocol)(root)
        if scoped_inference_protocol(protocol):
            value['inference_policy'] = self_hosted_inference_policy()
            value['entry']['confirmation_scope'] = 'single_gate_shared_infrastructure'
            from .pilot_analysis import D13B_MANIFEST_SHA, D13C_MANIFEST_SHA, D13CR1_MANIFEST_SHA, D13CR2_MANIFEST_SHA, D14_MANIFEST_SHA, D15_MANIFEST_SHA, D17_MANIFEST_SHA
            value['previous_manifest_sha256'] = {
                C8: C7_DELIVERY_SHA, C9: C8_DELIVERY_SHA, C10: C9_DELIVERY_SHA, D11: C10_DELIVERY_SHA, D11B: D11_MANIFEST_SHA,
                D12: D11B_MANIFEST_SHA, D12R1: D12_MANIFEST_SHA, D13: D12R1_MANIFEST_SHA, D13B: D13_MANIFEST_SHA,
                D13C: D13B_MANIFEST_SHA, D13CR1: D13C_MANIFEST_SHA, D13CR2: D13CR1_MANIFEST_SHA,
                D14: D13CR2_MANIFEST_SHA, D15: D14_MANIFEST_SHA, D17: D15_MANIFEST_SHA, D18: D17_MANIFEST_SHA,
                D19: '347a7f85ca4b81c062119b48a97952560d3babcfcc234d6c2249ab8b7e477f10',
            }[protocol]
            value['task']['task_selection'] = f'Same-instance engineering check under {protocol.stage.split("-")[-1]} only'
        else:
            value['task']['task_selection'] = 'Proposed same-instance engineering check, pending separate C7 approval'
        if protocol in (D17, D18):
            from .d17 import request_contract
            value['epr_request_contract'] = request_contract(protocol)
            value['prompt_hashes']['epr_final_answer'] = value['epr_request_contract']['final_sha256']
        value['prompt_hash'] = hashlib.sha256(planner.prompt.encode()).hexdigest()
        value['prompt_hashes']['epr_candidate'] = value['prompt_hash']
        value['candidate_schema_base_hash'] = canonical_hash(planner.schema)
        value['dynamic_schema_rule'].update(authority=type(planner).__name__+'.bound_schema(actual_public_context)',
                                            candidate_base_hash=value['candidate_schema_base_hash'])
        value['dynamic_schema_rule']['same_bound_tools_on_final'] = True
        value['adapter_entry'].update(planner=type(planner).__module__+'.'+type(planner).__name__+'.generate',
                                      shipped_cli=value['entry']['CLI'])
    if pilot_protocol(protocol):
        from .pilot import expand
        expand(root, value, protocol=protocol)
    if delegation_sha256 is not None:
        from .pilot_delegation import bind
        bind(value, protocol, delegation_sha256)
    return value


def validate_remote_manifest(root,manifest,*,protocol=C6_REMOTE):
    require(isinstance(manifest.get('entry'), dict), 'remote_manifest_entry')
    run_id = manifest['batch_id'] if pilot_protocol(protocol) else manifest['run_id']
    expected = manifest_remote(root,code_freeze_commit=manifest['code_freeze_commit'],run_id=run_id,
                               renderer_audit=manifest['renderer_audit'],protocol=protocol,
                               delegation_sha256=manifest['entry'].get('delegation_sha256'))
    if pilot_protocol(protocol) and 'slot' in manifest:
        from .pilot import select
        expected = select(expected, manifest['run_id'])
    require(canonical_hash(manifest) == canonical_hash(expected),'remote_manifest_not_exact')


def verify_cpu_audit(root,binding):
    require(type(binding) is dict and set(binding) == {'path','sha256'},'remote_CPU_audit_binding')
    receipt_path = checked_path(root,binding['path']);receipt = checked_json(receipt_path,binding['sha256'])
    require(receipt['schema'] == 'p2_d10c6_remote_r1_CPU_audit_v1' and receipt['status'] == 'REMOTE_CPU_RENDERER_PASS'
        and receipt['real_SSH_connections'] == 1 and receipt['HTTP_requests'] == receipt['model_calls'] ==
        receipt['production_nonce_claims'] == receipt['real_runs_created'] == 0,'remote_CPU_audit_scope')
    require(receipt['spec'] == remote_spec(root),'remote_CPU_audit_spec_changed')
    from .c6_remote_meter import program_sha
    require(receipt['channel']['program_sha256'] == program_sha(),'remote_CPU_audit_program_changed')
    channel = receipt['channel']
    require(channel['closed'] is True and channel['state'] == 'CLOSED' and channel['cleanup_errors'] == []
        and channel['fatal_error'] is None and channel['synthetic_fixture'] is False
        and channel['ssh_attempts'] == 1 and channel['automatic_reconnect'] == 0
        and channel['release']['released'] is True and channel['measurements'] == channel['calibration_count'] == 17
        and channel['live_count'] == 0,'remote_CPU_audit_cleanup_or_counts')
    jobs = calibration_jobs(root)
    require(len(channel['calibration']) == len(channel['measurement_records']) == 17,'remote_CPU_audit_calibration_set')
    from .c6_remote_protocol import validate_measurement
    for job,row,record in zip(jobs,channel['calibration'],channel['measurement_records']):
        require(row['name'] == job['name'] and row['wire_hash'] == job['wire_hash']
            and record['request']['wire'] == job['wire'] and record['request']['purpose'] == 'calibration',
            'remote_CPU_audit_wire_binding')
        require(row == dict(name=job['name'],expected=job['expected'],**record['response']),
                'remote_CPU_audit_calibration_receipt_changed')
        validate_measurement(record['response'],record['request'],channel['identity'])
        for field in ('token_ids_sha256','rendered_utf8_sha256'):
            if 'expected_'+field in job:
                require(record['response'][field] == job['expected_'+field],'remote_CPU_historical_render_hash')
        require(row['prompt_tokens'] == record['response']['prompt_tokens'] and
            (job['expected'] is None or row['prompt_tokens'] == job['expected']),'remote_CPU_audit_count_mismatch')
    for name,spec in receipt['artifacts'].items():
        path = checked_path(root,name)
        require(sha(path) == spec['sha256'] and path.stat().st_size == spec['size_bytes'],'remote_CPU_audit_artifact_changed')
    base = receipt_path.parent.relative_to(root).as_posix()
    require({base+'/channel/'+n for n in ('stdout.raw','stderr.raw','ssh_client.log','epr_audit.jsonl')} <= set(receipt['artifacts']),
            'remote_CPU_raw_evidence_required')
    require(read(root/receipt['artifacts_root'])['actual_SSH_attempts'] == 1,'remote_CPU_audit_authorization_claim')
    from .c6_remote_protocol import decode_frame
    frames = [decode_frame(line) for line in (receipt_path.parent/'channel/stdout.raw').read_bytes().splitlines(keepends=True)]
    require(frames == [channel['hello'],*[r['response'] for r in channel['measurement_records']],channel['closed_frame']],
            'remote_CPU_original_stdout_binding')
    require(channel['hello']['mode'] == 'AUDIT','remote_CPU_audit_not_gate_session')
    return receipt


def verify_remote_freeze(root,manifest,*,protocol=C6_REMOTE):
    from .c6_validation import verify_freeze_blobs
    subprocess.run(['git','merge-base','--is-ancestor',protocol.base,manifest['code_freeze_commit']],
                   cwd=root,check=True,capture_output=True)
    verify_freeze_blobs(root,manifest)


def require_worker_listener(settings: RemoteModelSettings) -> None:
    """Check the WSL end of the existing loopback forward without a TCP probe."""
    worker = next(w for w in settings.workers if w.worker_id == 'worker-0')
    url = urlsplit(worker.base_url)
    require(url.hostname in ('localhost', '127.0.0.1') and url.port is not None,
            'remote_worker0_loopback_required')
    # Linux /proc/net/tcp represents 127.0.0.1 in little-endian byte order.
    address = f'0100007F:{url.port:04X}'
    rows = (line.split() for line in Path('/proc/net/tcp').read_text().splitlines()[1:])
    require(any(row[1] == address and row[3] == '0A' for row in rows),
            'remote_worker0_local_forward_missing_before_nonce')


def validate_remote_evidence(root,manifest,acceptance,*,protocol=C6_REMOTE):
    validate_remote_manifest(root,manifest,protocol=protocol)
    provenance = verify_c6_history(root,protocol=protocol)
    require(acceptance['schema'] == 'p2_'+protocol.namespace+'_acceptance_v1' and
        acceptance['status'] == protocol.acceptance_status and
        acceptance['manifest_sha256'] == sha(root/protocol.manifest) and
        acceptance['dependencies_hash'] == digest(manifest['dependencies']) and
        acceptance['code_freeze_commit'] == manifest['code_freeze_commit'],'remote_offline_acceptance_binding')
    verify_remote_freeze(root,manifest,protocol=protocol)
    verify_cpu_audit(root,manifest['renderer_audit'])
    from .c6_remote_tests import validate_remote_tests
    proof = acceptance['offline_evidence']
    tested = validate_remote_tests(root,checked_path(root,proof['directory']),checked_path(root,proof['freeze']),protocol=protocol)
    require(digest(tested) == proof['validation_hash'],'remote_offline_tests_changed')
    if audited_planner_protocol(protocol):
        require(acceptance['tests'] == tested and acceptance['renderer_audit'] == manifest['renderer_audit']
                and acceptance['provenance'] == provenance and acceptance['real_gate_authorized'] is False
                and acceptance['production_nonce_claims'] == 0 and acceptance['research_dataset_eligible'] is False,
                'C7_acceptance_changed')
    return tested


def validate_remote_readiness(root,manifest,acceptance,*,protocol=C6_REMOTE):
    require_clean_worktree(root)
    validate_remote_evidence(root,manifest,acceptance,protocol=protocol)
    settings = RemoteModelSettings.from_yaml(root/'configs/remote_model_continue_v2_2.yaml')
    require(bool(settings.resolve_api_key()),'remote_model_API_key_required');tls_metadata(settings)
    require(not (root/manifest['private_output']).exists(),'remote_new_run_required')
    require_worker_listener(settings)
    status = 'READY_FOR_DELEGATED_PILOT' if 'delegation_sha256' in manifest['entry'] else 'READY_FOR_ACTUAL_TTY_CONFIRMATION'
    return dict(status=status,renderer='REMOTE_CPU',research_dataset_eligible=False)


def open_remote_parent(*,root,grant_bytes,confirmation_witness,protocol=C6_REMOTE):
    from .admission import _open
    from .contracts import receipt_scope
    from risk_agent.intervention.operator_trust_store import strict_json
    from risk_agent.intervention.user_confirmed_admission import require_user_confirmation_witness
    from datetime import datetime,timezone
    grant = strict_json(grant_bytes)
    record = require_user_confirmation_witness(confirmation_witness,scope_hash=receipt_scope(grant),now=datetime.now(timezone.utc))
    require(remote_protocol(protocol) and record.get('stage') == protocol.stage,'remote_witness_stage')
    raw = (root/protocol.manifest).read_bytes();manifest = read(root/protocol.manifest)
    if pilot_protocol(protocol):
        from .pilot import select
        manifest = select(manifest, grant['run_id'])
    return _open(root=root,directory=root.resolve()/manifest['private_output'],manifest=manifest,raw_manifest=raw,
        grant=grant,witness=confirmation_witness,offline=False,protocol=protocol)
