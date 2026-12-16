"""Independent RPC/HTTP/identity ledger reconciliation, with original labels preserved."""
from __future__ import annotations
from .contracts import require
from .c6_remote_protocol import validate_measurement,PROTOCOL


def verify_renderer_accounting(channel,providers,*,grant=None):
    require(channel['closed'] is True and channel['state'] == 'CLOSED' and channel['cleanup_errors'] == [] and
        channel['fatal_error'] is None and channel['release']['released'] is True and
        channel['closed_frame']['clean'] is True and channel['closed_frame']['child_reaped'] is True and
        channel['closed_frame']['temporary_directory_removed'] is True,'remote_audit_cleanup')
    records = channel['measurement_records'];calibration = channel['calibration']
    require(channel['ssh_attempts'] == 1 and channel['automatic_reconnect'] == 0 and channel['calibration_count'] ==
        len(calibration) == 17 and channel['measurements'] == len(records) <= 38 and
        channel['live_count'] == len(records)-17 <= 21,'remote_audit_quota')
    ids = set();live = {}
    for index,row in enumerate(records,1):
        request,response = row['request'],row['response']
        require(request['sequence'] == index and request['session_id'] == channel['session_id'] and
            request['request_id'] == channel['session_id']+':'+str(index) and
            request['request_id'] not in ids,'remote_audit_request_order')
        ids.add(request['request_id']);validate_measurement(response,request,channel['identity'])
        require(request['purpose'] == ('calibration' if index <= 17 else 'live'),'remote_audit_calibration_order')
        if index > 17:live[request['request_id']] = response
    require(channel['closed_frame']['measurements'] == len(records),'remote_audit_final_count')
    require(channel['worker_expected_sha'] == channel['identity']['worker_process_identity_sha256'],
            'remote_audit_preflight_worker')
    sent = set();epr_inputs = {}
    for provider in providers:
        for row in provider['wire']:
            admission = row['context_admission'];rid = admission['remote_request_id']
            require(rid in live and rid not in sent and admission['remote_measurement'] == live[rid] and
                row['raw_response_snapshot']['usage']['prompt_tokens'] == live[rid]['prompt_tokens'] and
                live[rid]['wire_hash'] == admission['wire_hash'],'remote_audit_HTTP_binding')
            sent.add(rid)
            if provider['phase'] == 'EPR' or (grant and grant.get('schema')=='p2_d19_grant_v1' and provider['phase'] in ('EPR_D','EPR_E')):epr_inputs[live[rid]['wire_hash']] = live[rid]['prompt_tokens']
    require(len(sent) == sum(len(p['wire']) for p in providers),'remote_audit_HTTP_count')
    for response in live.values():
        if response['wire_hash'] in epr_inputs:
            require(response['prompt_tokens'] == epr_inputs[response['wire_hash']],'remote_EPR_double_admission_disagrees')
    if grant and grant.get('schema')=='p2_d19_grant_v1':
        require(grant['d19_cohort'] in ('ABC','CDE') and
                len(live) <= (15 if grant['d19_cohort']=='CDE' else 21),'d19_meter_budget')
    if grant is not None:
        require(grant['renderer_spec_sha256'] == channel['spec_sha256'] and
            grant['renderer_program_sha256'] == channel['program_sha256'] and
            grant['connection_limits'] == dict(identity_preflight_ssh=2,renderer_persistent_ssh=1,total_gate_ssh=3,GET=1),
            'remote_audit_grant_binding')
    return dict(valid=True,SSH=1,total_RPC=len(records),calibration_RPC=17,live_RPC=len(live),
        HTTP_requests=len(sent),meter_requests_billed_as_model=0,source_cost_reset=False)
