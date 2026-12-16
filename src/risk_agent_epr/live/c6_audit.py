"""Cross-check native, provider and parent costs without changing raw outcomes."""
from __future__ import annotations
import json
from pathlib import Path
from risk_agent.collection.day5_gate import checkpoint_inventory
from risk_agent.agent.agent_state_adapter import canonical_hash
from .contracts import ORDER,require,sha,C7,C8,C9,C10,D11,D11B,D12,D12R1,D13,D13B,D13C,D13CR1,D13CR2,D14,D15,D17,D18,D19,order_for,epr_phase,pilot_protocol,audited_planner_protocol,remote_protocol
from .c6_results import strict_verdict


def accounting_receipt(parent,runner):
    providers = []
    for client in runner.clients if runner else []:
        usage = [row.get('raw_response_snapshot',{}).get('usage',{}) for row in client.wire_records]
        known = all(type(u.get(k)) is int for u in usage for k in ('prompt_tokens','completion_tokens'))
        prompt = sum(u['prompt_tokens'] for u in usage) if known else None
        completion = sum(u['completion_tokens'] for u in usage) if known else None
        session = client.session.receipt()
        receipts = [r for r in parent.receipts if r['phase'] == client.phase]
        cost = receipts[0]['cost'] if len(receipts) == 1 else None
        admitted = all(row.get('context_admission',{}).get('prompt_tokens') == u.get('prompt_tokens') and
                       row.get('context_admission',{}).get('reason') == 'admitted'
                       for row,u in zip(client.wire_records,usage))
        equal = known and admitted and cost is not None and cost['model_requests'] == len(usage) and (
            cost['joint_tokens'] == prompt+completion == client.session.prompt_tokens+client.session.completion_tokens)
        providers.append(dict(phase=client.phase,wire=client.wire_records,native_session=session,parent_cost=cost,
            model_requests=len(usage),prompt_tokens=prompt,completion_tokens=completion,known_usage=known,
            totals_match=equal,resource_release=client.lease.receipt() if hasattr(client,'lease') else None,
            objects={k:id(v) for k,v in dict(agent=client._agent,recorder=client._recorder,
                runtime=getattr(client._recorder,'live_runtime',None),session=client.session,
                model=client.models[0] if client.models else None,
                sdk_client=client.models[0].client if client.models else None).items()}))
    costs = [r['cost'] for r in parent.receipts]
    complete = [r['phase'] for r in parent.receipts] == ['source',*order_for(parent.protocol,parent.manifest)]
    branches = runner.results if runner else []
    isolation = len(branches) == 3 and len({b['workspace'] for b in branches}) == 3 and len({b['sqlite_inode'] for b in branches}) == 3
    if len(providers) == 4:
        isolation = isolation and all(len({p['objects'][key] for p in providers[1:]}) == 3 for key in providers[1]['objects'])
    else:
        isolation = False
    cleanup = bool(providers) and all(p['resource_release'] and p['resource_release']['closed'] and
        not p['resource_release']['cleanup_errors'] for p in providers)
    renderer = None
    if remote_protocol(parent.protocol):
        try:
            from .c6_remote_audit import verify_renderer_accounting
            renderer = verify_renderer_accounting(parent.renderer_lease.receipt(),providers,grant=parent.grant)
        except BaseException:
            cleanup = False
    totals = complete and all(p['totals_match'] for p in providers) and len(providers) == 4 and (
        sum(c['model_requests'] for c in costs) == parent.session.model_requests and
        sum(c['joint_tokens'] for c in costs) == parent.session.prompt_tokens+parent.session.completion_tokens)
    receipt_error = None
    if audited_planner_protocol(parent.protocol) and complete:
        from .c7_audit import verify_epr_receipts
        from risk_agent_epr.integration.recorder import error_detail
        try:
            if parent.protocol is D19:
                for branch in branches:
                    if epr_phase(D19,branch['action']):
                        verify_epr_receipts(parent.output,branch,providers,parent.offline,protocol=D19)
            else:
                verify_epr_receipts(parent.output, branches[1], providers, parent.offline, protocol=parent.protocol)
        except Exception as exc:
            # Persist the mismatched receipts and costs for diagnosis. Never award PASS.
            receipt_error = error_detail(exc)
            totals = False
    unchanged = parent.checkpoint is not None and checkpoint_inventory(parent.checkpoint.checkpoint_path) == parent.cp_inventory
    return dict(schema='p2_d10c6_accounting_v1',providers=providers,parent_session=parent.session.receipt(),
        parent_phase_receipts=parent.receipts,quota=parent.quota.receipt(),
        valid=bool(totals and unchanged and parent.closed and not parent.failed),
        **({'epr_receipt_error':receipt_error} if audited_planner_protocol(parent.protocol) else {}),
        checkpoint_unchanged=unchanged,isolation_valid=bool(isolation),cleanup_valid=cleanup,
        preflight_wall_seconds=(parent.task_started or parent.clock())-parent.started,
        actual_task_wall_seconds=parent.clock()-parent.task_started if parent.task_started else 0,
        source_counted_once=complete,real_qwen_calls=0 if parent.offline else sum(p['model_requests'] for p in providers),
        synthetic_fixture=parent.offline,remote_renderer=renderer,preflight_quota=parent.preflight_quota.receipt(),
        renderer_quota=parent.renderer_quota.receipt() if remote_protocol(parent.protocol) else None,
        research_dataset_eligible=False)


def audit_run(directory: Path, *, expected_protocol=None):
    # Recursively verify each sealed manifest. Extra receipts cannot replace raw evidence.
    from risk_agent_epr.integration.identity_observation import checked_path
    root_manifest = directory/'artifact_manifest.json'
    require(not (directory.parent/(directory.name+'.finalization_failure.json')).exists(),
            'C6_parent_finalization_failed')
    members = json.loads(root_manifest.read_bytes())
    require({p.relative_to(directory).as_posix() for p in directory.rglob('*') if p.is_file()} ==
        set(members)|{'artifact_manifest.json'},'C6_audit_file_membership')
    count = 0
    for manifest in directory.rglob('artifact_manifest.json'):
        for name,spec in json.loads(manifest.read_bytes()).items():
            path = checked_path(manifest.parent,name)
            require(sha(path) == spec['sha256'] and path.stat().st_size == spec['size_bytes'],'C6_audit_member_hash')
        count += 1
    inventory = dict(root_sha256=sha(root_manifest),files=len(members)+1,manifests=count)
    read = lambda name:json.loads((directory/name).read_bytes())
    result = read('final_result.json');accounting = read('accounting.json')
    phases = accounting['providers']
    parent = read('parent_receipt.json')
    if expected_protocol is not None:
        require(parent['schema'] == expected_protocol.grant_schema, 'audit_protocol_mismatch')
    planner_protocol = next((proto for proto in (D19, D18, D17, D15, D14, D13CR2, D13CR1, D13C, D13B, D13, D12R1, D12, D11B, D11, C10, C9, C8, C7)
        if proto.grant_schema in (parent['schema'],parent['grant']['schema'])
        or parent['grant']['run_id'].startswith('p2_'+proto.namespace+'_')), None)
    verdict_fn = strict_verdict
    if planner_protocol is D19:
        from .d19_reporting import verdict as verdict_fn
    source_only = pilot_protocol(planner_protocol) and result.get('status') == 'NO_ELIGIBLE_CHECKPOINT'
    if planner_protocol:
        synthetic = accounting['synthetic_fixture']
        require('renderer_spec_sha256' in parent['grant'] and read('renderer_release.json')['synthetic_fixture'] is synthetic
                and accounting['real_qwen_calls'] == (0 if synthetic else sum(len(p['wire']) for p in phases))
                and accounting['cleanup_valid'] is True
                and (source_only or all(accounting[key] is True for key in ('valid', 'isolation_valid',
                    'checkpoint_unchanged', 'source_counted_once'))), 'C7_accounting_disagreement')
    if 'renderer_spec_sha256' in parent['grant']:
        from .c6_remote_audit import verify_renderer_accounting
        remote = verify_renderer_accounting(read('renderer_release.json'),phases,grant=read('parent_receipt.json')['grant'])
        require(remote == accounting['remote_renderer'],'remote_audit_accounting_receipt_changed')
        preflight = accounting['preflight_quota']['claims']
        require(sum(c['reserved']['ssh'] for c in preflight.values()) == 2 and
            sum(c['reserved']['get'] for c in preflight.values()) == 1 and
            sum(c['reserved']['full_preparations'] for c in preflight.values()) == 1 and
            sum(c['reserved']['weight_bytes'] for c in preflight.values()) == 16381550382,
            'remote_audit_original_identity_quota')
        require(accounting['renderer_quota']['claims']['persistent_cpu']['reserved'] == {'ssh':1},
                'remote_audit_renderer_quota')
    order = ORDER
    if planner_protocol is D19:
        from .d19_roster import MECHANISM
        order = MECHANISM if parent['grant']['d19_cohort']=='CDE' else ORDER
        require(list(order)==parent['grant']['execution_order'], 'd19_account_phase_order')
    require([p['phase'] for p in phases] == (['source'] if source_only else ['source',*order]),'C6_audit_phase_set')
    totals = dict(model_requests=0,joint_tokens=0)
    cleanup = True
    for p in phases:
        cost = p['parent_cost'];wire = p['wire']
        usage = [r['raw_response_snapshot']['usage'] for r in wire]
        require(all(type(u.get(k)) is int and u[k] >= 0 for u in usage for k in ('prompt_tokens','completion_tokens')), 'C6_audit_usage')
        require(cost['model_requests'] == len(wire) == p['native_session']['model_requests'], 'C6_audit_requests')
        require(cost['joint_tokens'] == sum(u['prompt_tokens']+u['completion_tokens'] for u in usage), 'C6_audit_tokens')
        require(p['native_session']['closed'] is True and p['native_session']['failed'] is False and
            p['native_session']['prompt_tokens'] == sum(u['prompt_tokens'] for u in usage) and
            p['native_session']['completion_tokens'] == sum(u['completion_tokens'] for u in usage),'C6_audit_native_session')
        for row,u in zip(wire,usage):
            from risk_agent_epr.integration.context_budget import render_hash
            context = row['context_admission']
            require(context['reason'] == 'admitted' and context['prompt_tokens'] == u['prompt_tokens'] <= 6656
                and context['output_reserve'] == 1024 and context['safety_margin'] == 512 and
                context['wire_hash'] == render_hash(row['context_wire']) and
                canonical_hash(row['context_wire']['messages']) == row['sdk_messages_hash'] and
                canonical_hash(row['context_wire']['tools']) == row['sdk_tool_schema_hash'],'C6_audit_window')
        totals['model_requests'] += cost['model_requests'];totals['joint_tokens'] += cost['joint_tokens']
        release = p['resource_release']
        cleanup = cleanup and release['closed'] is True and not release['cleanup_errors']
        require(cost == accounting['quota']['claims'][p['phase']]['actual'],'C6_audit_quota')
    session = accounting['parent_session']
    require(session['closed'] is True and session['failed'] is False and totals['model_requests'] <= 19 and
        totals['joint_tokens'] <= 118432 and accounting['actual_task_wall_seconds'] < 900,'C6_audit_parent_limits')
    require(totals['model_requests'] == session['model_requests'] and
        totals['joint_tokens'] == session['prompt_tokens']+session['completion_tokens'], 'C6_audit_parent_totals')
    branches = result['branches']
    source = accounting['parent_phase_receipts'][0]['cost']
    require(len(result['sources']) == 1 and all(b.get('source_counted_again') is False for b in branches), 'C6_audit_source_once')
    pair = read('checkpoint_binding.json') if not source_only or (directory/'checkpoint_binding.json').exists() else None
    eligibility = read('source_eligibility.json')
    source_directory = Path(result['sources'][0]['directory'])
    require(source_directory.resolve().is_relative_to((directory/'collection/source').resolve()),
            'C6_source_evidence_outside_run')
    from risk_agent_epr.live.c6_results import source_eligibility
    source_state = json.loads((source_directory/'agent_state.json').read_bytes())
    prefix = source_state['payload']['canonical_next_model_input'] if pair is not None else []
    if planner_protocol in (D15, D17, D18, D19):
        from .d15 import eligibility as d15_eligibility
        expected = d15_eligibility(source_directory, prefix, pair, read("collection/fault_private.json"),
                                   parent["grant"]["fault_config_hash"])
    elif planner_protocol is D14:
        from .d14 import eligibility as d14_eligibility
        events = json.loads((source_directory / "fault_events.json").read_bytes())
        expected = d14_eligibility(events, prefix, pair, read("collection/fault_private.json"),
                                   parent["grant"]["fault_config_hash"])
    else:
        expected = source_eligibility(source_directory, prefix, pair)
    require(expected == eligibility, 'C6_audit_source_eligibility')
    if source_only:
        require(not branches and not eligibility['eligible'] and cleanup and
                (pair is None or accounting['checkpoint_unchanged'] is True) and
                session['model_requests'] > 0 and len(accounting['parent_phase_receipts']) == 1 and
                source == phases[0]['parent_cost'] == result['sources'][0]['cost'] and
                phases[0]['totals_match'] is True and not accounting['quota']['stopped'],
                'pilot_ineligible_source_integrity')
        verdict = verdict_fn(result, eligibility=eligibility, accounting_valid=accounting['valid'],
                                 isolation_valid=accounting['isolation_valid'], cleanup_valid=cleanup)
        require(verdict == read('gate_verdict.json'), 'pilot_no_checkpoint_verdict')
        return dict(verdict=verdict, inventory=inventory, accounting_totals=totals,
                    evidence_role='SYNTHETIC_AUTH_FIXTURE_NOT_LIVE_AUTHORIZATION' if synthetic else 'LIVE_SINGLE_TASK_ENGINEERING',
                    real_gate_pass=False, labels_rewritten=False, research_dataset_eligible=False)
    require(all(b['initial_hashes'] == pair['six_hashes'] and b['baseline_next_input_hash'] == pair['source_prefix_hash']
        and b['initial_model_calls'] == source['model_requests'] and b['source_unchanged'] is True for b in branches), 'C6_audit_restore')
    isolation = len(branches) == 3 and len({b['workspace'] for b in branches}) == 3 and len({b['sqlite_inode'] for b in branches}) == 3
    isolation = isolation and all(len({p['objects'][k] for p in phases[1:]}) == 3 for k in phases[1]['objects'])
    epr = next(b for b in branches if b['action'] == 'EPR')
    if planner_protocol:
        from .c7_audit import verify_epr_receipts
        verify_epr_receipts(directory, epr, phases, synthetic, protocol=planner_protocol)
    if planner_protocol is D19:
        from .d19_reporting import audit_arms
        audit_arms(directory,branches,phases,accounting,parent["grant"])
    if planner_protocol in (D18,D19):
        from .d18 import verify_budget
        verify_budget(directory, branches, accounting)
    native = epr['budget']
    from risk_agent.agent.agent_state_adapter import deserialize_memory_step
    from risk_agent_epr.integration.budget import BranchBudget
    from types import SimpleNamespace
    state = read('collection/EPR/final_agent_state.json')['payload']
    requests = read('collection/EPR/model_requests.json')
    recovered = BranchBudget(agent=SimpleNamespace(step_number=state['agent']['step_number'],memory=SimpleNamespace(
        steps=[deserialize_memory_step(s) for s in state['memory']['steps']])),runtime=None,
        model=SimpleNamespace(requests=[SimpleNamespace(**r) for r in requests]),checkpoint_id=epr['checkpoint_id'],
        source_consumed=native['source_consumed'],branch_started=0,steps=native['step_events'],
        final_dispatch_completed=native['final_dispatch_completed'])
    require(recovered.steps_verified() is True and native['steps_verified'] is True and
        len(native['step_events']) == phases[order.index('EPR')+1]['parent_cost']['agent_steps'],'C6_audit_native_steps')
    verdict = verdict_fn(result,eligibility=read('source_eligibility.json'),accounting_valid=True,
                             isolation_valid=isolation,cleanup_valid=bool(cleanup))
    if planner_protocol:
        require(verdict == read('gate_verdict.json'), 'C7_verdict_disagreement')
    return dict(verdict=verdict,inventory=inventory,accounting_totals=totals,
                evidence_role='SYNTHETIC_AUTH_FIXTURE_NOT_LIVE_AUTHORIZATION' if accounting['synthetic_fixture'] else 'LIVE_SINGLE_TASK_ENGINEERING',
                real_gate_pass=verdict['status'] == 'PASS' and accounting['synthetic_fixture'] is False,
                labels_rewritten=False,research_dataset_eligible=False)
