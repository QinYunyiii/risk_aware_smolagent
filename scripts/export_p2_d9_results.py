"""Deterministic offline D9 exports. Raw evidence is read-only and hash-gated."""
from collections import Counter
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))
from risk_agent.agent.agent_state_adapter import canonical_hash
from scripts.export_p2_d8_results import cost_intervals

DEST = 'docs/phase2/audits/'


def read(path):
    return json.loads(path.read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_run(base):
    inventory = read(base / 'artifact_manifest.json')
    for name, item in inventory.items():
        path = (base / name).resolve()
        if (not path.is_relative_to(base.resolve()) or not path.is_file()
                or path.stat().st_size != item['size_bytes'] or sha(path) != item['sha256']):
            raise ValueError('D9_RAW_ARTIFACT_CHANGED:' + name)
    return inventory


def charged(receipt):
    return {k: sum(c.get('actual', c['reserved'])[k] for c in receipt['claims'].values())
            for k in receipt['limits']}


def build(base, *, root=ROOT):
    base = base.resolve()
    inventory = verify_run(base)
    raw = read(base / 'results.json')
    manifest_path = root / DEST / 'p2_d9_task_manifest.json'
    frozen = read(manifest_path)
    definitions = {c['task_id']: c for c in frozen['cases']}
    for name, digest in frozen['dependencies'].items():
        if sha(root / name) != digest:
            raise ValueError('D9_EXECUTED_DEPENDENCY_CHANGED:' + name)
    for task_id, case in definitions.items():
        private = base / 'collection/private_cases' / task_id
        if (canonical_hash(read(private / 'task_spec_private.json')) != case['hashes']['task_spec_hash']
                or canonical_hash(read(private / 'fault_private.json')) != case['hashes']['fault_config_hash']):
            raise ValueError('D9_PRIVATE_INSTANCE_CHANGED:' + task_id)

    def ref(path):
        return str(Path(path).resolve().relative_to(root.resolve()))

    branches = []
    for branch in raw['branches']:
        keys = ('task_id', 'template_id', 'domain', 'checkpoint_id', 'action', 'status', 'y',
                'failure_category', 'cost', 'prompt_tokens', 'completion_tokens', 'recovery_latency_seconds',
                'six_hashes_match', 'initial_hashes', 'initial_budget', 'initial_model_calls',
                'final_model_calls', 'actual_first_model_input_hash', 'expected_first_model_input_hash',
                'baseline_next_input_hash', 'intervention_prompt_hash', 'action_delta_hash',
                'first_input_contract_verified', 'client_closed', 'source_unchanged',
                'cost_may_include_conservative_reservation')
        row = {k: branch.get(k) for k in keys}
        row['research_dataset_eligible'] = False
        outcome = branch.get('outcome') or {}
        row['verifier_passed'] = outcome.get('verifier_passed')
        row['verifier_checks'] = outcome.get('verifier_checks')
        row['raw_result_ref'] = ref(Path(branch['directory']) / 'result.json')
        branches.append(row)

    checkpoints = []
    sources = []
    faults = []
    for source in raw['source_rows']:
        case = definitions[source['task_id']]
        directory = Path(source['directory'])
        row = {**source, 'template_id': case['template_id'], 'directory': ref(directory),
               'audit_only_assigned_fault': case['fault_type']}
        sources.append(row)
        cp = dict(task_id=source['task_id'], template_id=case['template_id'], domain=source['domain'],
                  checkpoint_id=source['checkpoint_id'], source_status=source['status'],
                  source_reason=source.get('reason'), research_dataset_eligible=False,
                  audit_only_assigned_fault=case['fault_type'], task_fixture_hashes=case['hashes'])
        if source['checkpoint_id']:
            capture = read(directory / 'capture.json')
            features = read(directory / 'X_t.json')
            cp_manifest = directory / 'checkpoints' / source['checkpoint_id'] / 'manifest.json'
            cp.update(capture_step=capture['capture_step'], public_triggers=capture['public_triggers'],
                      captured_at=read(cp_manifest)['identity']['created_at'], six_hashes=capture['hashes'],
                      checkpoint_manifest_sha256=sha(cp_manifest), X_t=features['X_t'],
                      feature_provenance={k: v for k, v in features.items() if k != 'X_t'})
            if features['future_data_used'] or features['hidden_fault_used']:
                raise ValueError('D9_FEATURE_LEAKAGE')
        else:
            cp.update(capture_step=None, X_t=None, actions='NOT_RUN_NO_CHECKPOINT')
        checkpoints.append(cp)
        for trace in [directory / 'internal/fault_trace.jsonl',
                      *[Path(b['directory']) / 'internal/fault_trace.jsonl'
                        for b in raw['branches'] if b['task_id'] == source['task_id']]]:
            if trace.exists():
                events = [json.loads(line) for line in trace.read_text().splitlines() if line]
                faults.append(dict(task_id=source['task_id'], assigned_fault=case['fault_type'],
                                   phase='SOURCE' if trace.is_relative_to(directory) else trace.parent.parent.name,
                                   trace_ref=ref(trace), trace_sha256=sha(trace), events=events))

    # No completed pairing may share mutable environments or reset the Source budget.
    for source in raw['source_rows']:
        rows = [b for b in raw['branches'] if b['task_id'] == source['task_id']]
        restored = [b for b in rows if b.get('initial_hashes')]
        if restored:
            if (len({json.dumps(b['initial_hashes'], sort_keys=True) for b in restored}) != 1
                    or len({json.dumps(b['initial_budget'], sort_keys=True) for b in restored}) != 1
                    or len({b['workspace'] for b in restored}) != len(restored)
                    or len({b['sqlite_inode'] for b in restored}) != len(restored)):
                raise ValueError('D9_PAIR_ISOLATION_OR_INITIAL_STATE_MISMATCH')
        for b in rows:
            if b['status'] != 'INFRASTRUCTURE_CENSORING' and (
                    not b['six_hashes_match'] or not b['source_unchanged'] or not b['client_closed']):
                raise ValueError('D9_RESTORE_OR_RELEASE_FAILURE')
            for key, maximum in [('model_requests', 10), ('joint_tokens', 50000), ('tool_calls', 12), ('wall_seconds', 900)]:
                if source['cost'][key] + b['cost'][key] > maximum + .01:
                    raise ValueError('D9_SOURCE_PLUS_BRANCH_BUDGET_EXCEEDED:' + key)

    wire = [r for path in base.glob('collection/source/*/wire.json') for r in read(path)]
    wire += [r for path in base.glob('collection/branches/*/production_wire_audit.json') for r in read(path)]
    known = [r['raw_response_snapshot']['usage'] for r in wire
             if isinstance(r.get('raw_response_snapshot'), dict)
             and isinstance(r['raw_response_snapshot'].get('usage'), dict)]
    usage = {k: sum(u.get(k, 0) for u in known) for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')}
    total = charged(raw['cohort_quota'])
    if any(total[k] > maximum for k, maximum in raw['cohort_quota']['limits'].items()):
        raise ValueError('D9_COHORT_BUDGET_EXCEEDED')
    ssh = [read(p) for p in base.glob('preflight/**/ssh_audit.json')]
    gets = [read(p) for p in base.glob('preflight/get_*/b0.json')]
    soft_path = base / 'software_metadata/audit.json'
    soft = read(soft_path) if soft_path.exists() else None
    integrity = dict(raw_manifest_members=len(inventory), raw_artifact_hashes_all_match=True,
                     raw_manifest_sha256=sha(base / 'artifact_manifest.json'),
                     SSH_attempts=len(ssh) + bool(soft), authenticated_GETs=len(gets),
                     SSH_all_exit_zero=all(r['ssh_exit_code'] == 0 for r in ssh + ([soft] if soft else [])),
                     SSH_all_reaped=all(r['ssh_process_reaped'] for r in ssh),
                     GET_TLS_and_release_verified=all(r['http_status'] == 200 and r['TLS_verified'] and r['client_closed'] for r in gets),
                     six_hash_verified_restores=sum(bool(b.get('six_hashes_match')) for b in branches),
                     branch_clients_closed=sum(bool(b.get('client_closed')) for b in branches),
                     wire_rows=len(wire), known_usage_rows=len(known), unknown_usage_rows=len(wire)-len(known),
                     feature_future_or_hidden_leakage=False)
    result = {k: v for k, v in raw.items() if k not in ('branches', 'source_rows', 'budget_ledger', 'cohort_quota', 'preflight_quota', 'failure')}
    result.update(source_rows=sources, actual_executed_branches=sum(b['y'] is not None for b in branches),
                  RETRY_NA=sum(b['action'] == 'RETRY' and b['status'] == 'NOT_APPLICABLE' for b in branches),
                  retry_actual_executed=sum(b['action'] == 'RETRY' and b['y'] is not None for b in branches),
                  source_cost={k: sum(s['cost'][k] for s in sources) for k in total},
                  actual_or_conservatively_charged_cost=total, known_provider_usage=usage,
                  evidence_integrity=integrity, raw_run_ref=ref(base), raw_results_sha256=sha(base / 'results.json'),
                  frozen_manifest_sha256=sha(manifest_path),
                  domain_results={domain: {action: dict(labelled=len(labels), success=sum(labels),
                      success_rate=sum(labels)/len(labels) if labels else None)
                      for action in ('CONTINUE', 'RETRY', 'REPLAN')
                      for labels in [[b['y'] for b in branches if b['domain'] == domain and b['action'] == action and b['y'] is not None]]}
                      for domain in sorted({c['domain'] for c in definitions.values()})},
                  fault_execution_traces=faults,
                  paired_comparisons=[{**c, 'cost_analysis': cost_intervals(c)} for c in raw['paired_comparisons']],
                  failure_counts=dict(Counter(b['failure_category'] or b['status'] for b in branches if b['y'] != 1)))
    result['checkpoint_step_counts'] = dict(Counter(c['capture_step'] for c in checkpoints if c['checkpoint_id']))
    result['public_trigger_counts'] = dict(Counter(t for c in checkpoints for t in c.get('public_triggers', [])))
    result['source_status_counts'] = dict(Counter(s['reason'] or s['status'] for s in sources))
    result['retry_publicly_applicable_CP'] = sum(bool(c.get('X_t', {}).get('public_retry_applicable'))
        for c in checkpoints if c.get('X_t'))
    result['assigned_fault_source_counts'] = dict(Counter(s['audit_only_assigned_fault'] for s in sources))
    result['source_actual_fault_trigger_counts'] = dict(Counter(s['audit_only_assigned_fault'] for s in sources if s.get('fault_triggered')))
    for action, stats in result['per_action'].items():
        executed = [b for b in branches if b['action'] == action and b['y'] is not None]
        successes = [b for b in executed if b['y'] == 1]
        stats['mean_cost_all_labelled_branches'] = {
            k: sum(b['cost'][k] for b in executed)/len(executed) if executed else None for k in total}
        stats['mean_cost_successful_subset'] = {
            k: sum(b['cost'][k] for b in successes)/len(successes) if successes else None for k in total}
        stats['total_branch_tokens_per_success_including_failed_branch_cost'] = (
            sum(b['cost']['joint_tokens'] for b in executed)/len(successes) if successes else None)
    budget = dict(run_id=raw['run_id'], actual_or_conservatively_charged=total,
                  hard_limits=raw['cohort_quota']['limits'], task_sessions=raw['budget_ledger'],
                  quota=raw['cohort_quota'], preflight=raw['preflight_quota'],
                  preflight_charged=charged(raw['preflight_quota']), known_provider_usage=usage,
                  unknown_usage_rows=len(wire)-len(known), source_counted_once=True,
                  restored_budget_reset=False, cohort_monotonic_wall_seconds=raw['cohort_wall_seconds'],
                  stop_reason=raw['stop_reason'], warnings_80_percent=raw['warnings_80_percent'])
    metadata_path = base / 'software_metadata/stdout.raw'
    runtime = dict(run_id=raw['run_id'], research_dataset_eligible=False, runtime_vllm_version='UNKNOWN',
                   metadata=read(metadata_path) if metadata_path.exists() and metadata_path.stat().st_size else None,
                   preflight_claims=charged(raw['preflight_quota']),
                   reason='Installed distribution metadata does not prove code loaded by running service.')
    verify_run(base)
    return {DEST+'p2_d9_results.json': result,
            DEST+'p2_d9_checkpoint_ledger.json': dict(run_id=raw['run_id'], rows=checkpoints),
            DEST+'p2_d9_branch_results.json': dict(run_id=raw['run_id'], rows=branches),
            DEST+'p2_d9_budget_ledger.json': budget, DEST+'p2_d9_runtime_manifest.json': runtime,
            DEST+'p2_d9_artifact_manifest.json': dict(raw_run_ref=ref(base), raw_manifest_sha256=sha(base/'artifact_manifest.json'),
                                                   raw_files=inventory, verified=True, historical_runs_modified=False)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    base = args.run_dir.resolve()
    if not base.is_relative_to(ROOT / 'runs'):
        parser.error('private run required')
    for name, value in build(base).items():
        data = (json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode()
        path = ROOT / name
        if args.check:
            if path.read_bytes() != data:
                raise SystemExit('D9_DERIVED_ARTIFACT_DRIFT:' + name)
        else:
            with path.open('xb') as output:
                output.write(data)
    print('D9_EXPORT_VERIFIED; no experiment executed; raw artifacts unchanged')


if __name__ == '__main__':
    main()
