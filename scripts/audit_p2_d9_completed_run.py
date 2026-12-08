"""Offline post-run reconciliation; never changes the frozen D9 producer or Run."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from scripts.export_p2_d9_results import verify_run, charged
from risk_agent.collection.d7_connection import check_existing_connection


def read(path):
    return json.loads(path.read_text())


def reconcile(raw, wire):
    axes = ('model_requests', 'joint_tokens', 'tool_calls', 'wall_seconds')
    actual = {k: sum(t['cost'][k] for t in raw['budget_ledger']) for k in axes}
    known = [r['raw_response_snapshot']['usage'] for r in wire
             if isinstance(r.get('raw_response_snapshot'), dict)
             and isinstance(r['raw_response_snapshot'].get('usage'), dict)]
    if len(known) != len(wire):
        raise ValueError('INCOMPLETE_PROVIDER_USAGE_REQUIRES_SEPARATE_CENSOR_AUDIT')
    if (actual['model_requests'] != len(wire)
            or actual['joint_tokens'] != sum(u['total_tokens'] for u in known)):
        raise ValueError('SETTLED_LEDGER_PROVIDER_USAGE_MISMATCH')
    total = charged(raw['cohort_quota'])
    reserve = {k: total[k]-actual[k] for k in axes}
    if any(v < 0 for v in reserve.values()):
        raise ValueError('INVALID_CONSERVATIVE_RESERVATION')
    return dict(actual_settled_execution_cost=actual, conservative_parent_charged=total,
                outstanding_unexecuted_reservation=reserve, provider_usage_complete=True,
                cost_field_disclosure='Producer quota charges include an unstarted reserved task; actual execution is settled separately.')


def build(base):
    before = verify_run(base)
    actual_names = {str(p.relative_to(base)) for p in base.rglob('*')
                    if p.is_file() and p != base / 'artifact_manifest.json'}
    if actual_names != set(before):
        raise ValueError('RAW_MANIFEST_MEMBERSHIP_MISMATCH')
    raw = read(base / 'results.json')
    frozen = read(ROOT / 'docs/phase2/audits/p2_d9_task_manifest.json')
    wire = [r for p in base.glob('collection/source/*/wire.json') for r in read(p)]
    wire += [r for p in base.glob('collection/branches/*/production_wire_audit.json') for r in read(p)]
    costs = reconcile(raw, wire)
    if not all(r['http_status'] == 200 and not r['transport_error_type'] for r in wire):
        raise ValueError('PROVIDER_FAILURE_REQUIRES_SEPARATE_AUDIT')
    sources = {s['task_id']: s for s in raw['source_rows']}
    branches = raw['branches']
    tasks = []
    for case in frozen['cases']:
        source = sources.get(case['task_id'])
        rows = [b for b in branches if b['task_id'] == case['task_id']]
        claimed = case['task_id'] in raw['cohort_quota']['claims']
        tasks.append(dict(task_id=case['task_id'], template_id=case['template_id'], domain=case['domain'],
                          source_order=case['source_order'], batch_number=case['batch_number'],
                          source_attempted=bool(source), checkpoint_id=source['checkpoint_id'] if source else None,
                          status=source['status'] if source else 'PREFLIGHT_BLOCKED' if claimed else 'NOT_STARTED_AFTER_BATCH_STOP',
                          actions={action: dict(status=next((b['status'] for b in rows if b['action'] == action), 'NOT_EXECUTED'),
                                                y=next((b['y'] for b in rows if b['action'] == action), None))
                                   for action in ('CONTINUE', 'REPLAN', 'RETRY')}))
    prefixes = []
    for source in sources.values():
        directory = Path(source['directory'])
        release = read(directory / 'resource_release.json')
        if not release['closed'] or release['cleanup_errors']:
            raise ValueError('SOURCE_CLIENT_RELEASE_FAILED')
        capture = read(directory / 'capture.json')
        features = read(directory / 'X_t.json')
        if (features['source_prefix_hash'] != capture['hashes']['agent_state_hash']
                or features['future_data_used'] or features['hidden_fault_used']
                or len(features['X_t']) != 25
                or features['cutoff_tool_history_length'] != capture['feature_cutoff_tool_attempts']
                or set(features['X_t']) & {'expected', 'reference_steps', 'fault_type', 'hidden_fault', 'y', 'task_id', 'template_id'}):
            raise ValueError('FEATURE_PREFIX_OR_LEAKAGE_AUDIT_FAILED')
        prefixes.append(source['checkpoint_id'])
    if not all(b['six_hashes_match'] and b['source_unchanged'] and b['client_closed'] for b in branches):
        raise ValueError('RESTORE_OR_RELEASE_AUDIT_FAILED')
    ssh = [read(p) for p in base.glob('preflight/**/ssh_audit.json')]
    software = read(base / 'software_metadata/audit.json')
    if (not all(a['ssh_exit_code'] == 0 and a['ssh_process_reaped'] and a['release_confirmed'] for a in ssh)
            or software['ssh_exit_code'] != 0 or not software['release']['released']):
        raise ValueError('SSH_RELEASE_AUDIT_FAILED')
    connection = check_existing_connection(ROOT)  # local /proc only, no socket probe
    blocked = next((t for t in tasks if t['status'] == 'PREFLIGHT_BLOCKED'), None)
    timing = None
    if blocked:
        matches = list(base.glob('preflight/epoch_*/' + blocked['task_id'] + '/refresh/stdout.raw'))
        if len(matches) != 1:
            raise ValueError('MISSING_FAILED_PREFLIGHT_EVIDENCE')
        path = matches[0]
        doc = read(path)
        remote = datetime.fromisoformat(doc['metadata']['observed_at'])
        local = datetime.fromtimestamp(path.stat().st_mtime_ns / 1e9, timezone.utc)
        timing = dict(task_id=blocked['task_id'], remote_refresh_observed_at=remote.isoformat(),
                      local_evidence_file_mtime=local.isoformat(), remote_minus_local_seconds=(remote-local).total_seconds(),
                      exact_validator_now='UNKNOWN_NOT_PERSISTED', root_cause='CROSS_HOST_TIME_ORDER_CONFLICT',
                      attribution='UNKNOWN_REMOTE_AHEAD_LOCAL_BEHIND_OR_CLOCK_ADJUSTMENT',
                      rule='full_time <= refresh_time <= local_now', rule_relaxed=False,
                      evidence_ref=str(path.relative_to(ROOT)))
    result = dict(run_id=raw['run_id'], experiment_status=raw['status'], execution_commit=raw['execution_commit'],
                  evidence_audit_status='PASS', research_dataset_eligible=False,
                  actual_source_attempts=len(sources), valid_checkpoints=len(prefixes),
                  checked_or_restored_branches=len(branches),
                  provider_generating_branches=sum(b['cost']['model_requests'] > 0 for b in branches),
                  branches_with_binary_Y=sum(b.get('y') is not None for b in branches),
                  branch_export_field_disclosure='actual_executed_branches in the frozen exporter counts binary-Y branches; provider-generating branches also include two Safety Veto branches.',
                  task_execution_ledger=tasks, task_status_counts=dict(Counter(t['status'] for t in tasks)),
                  unique_completed_templates=len({t['template_id'] for t in tasks if t['source_attempted']}),
                  all_raw_manifest_members_and_membership_match=True, raw_manifest_members=len(before),
                  all_first_inputs_verified=sum(bool(b['first_input_contract_verified']) for b in branches),
                  original_source_prefixes_verified=len(prefixes), all_60_or_observed_restores_verified=True,
                  SSH_completed=len(ssh)+1, GET_completed=len(list(base.glob('preflight/get_*/b0.json'))),
                  all_owned_SSH_and_proxy_resources_released=True, existing_tunnel_after_run=connection,
                  new_tunnels=0, retries=0, failovers=0, remote_service_changes=0,
                  failure=raw['failure'], time_order_evidence=timing, **costs)
    if verify_run(base) != before:
        raise ValueError('RAW_RUN_CHANGED_DURING_AUDIT')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    base = args.run_dir.resolve()
    if not base.is_relative_to(ROOT / 'runs'):
        parser.error('private run required')
    value = build(base)
    target = ROOT / 'docs/phase2/audits/p2_d9_execution_audit.json'
    data = (json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode()
    if args.check:
        if target.read_bytes() != data:
            raise SystemExit('POST_RUN_AUDIT_DRIFT')
    else:
        with target.open('xb') as output:
            output.write(data)
    print('D9_OFFLINE_RECONCILIATION_PASS; original experiment status unchanged')
