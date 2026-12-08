"""Residual task identity and conservative cross-Run budget constraints."""
from copy import deepcopy
import json
from pathlib import Path
import socket

import pytest
import yaml

from risk_agent_d91.continuation import budget_from_parent, remaining_cases, protected_parent, proposal
from risk_agent_d91.time_evidence import schema_document
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*args,**kwargs):raise AssertionError('D91_OFFLINE_BUDGET_ONLY')
    monkeypatch.setattr(socket.socket,'connect',deny);monkeypatch.setattr(socket,'getaddrinfo',deny)


def public_parent():
    b=json.loads((ROOT/'docs/phase2/audits/p2_d9_budget_ledger.json').read_text())
    r=json.loads((ROOT/'docs/phase2/audits/p2_d9_results.json').read_text())
    return dict(cohort_quota=b['quota'],budget_ledger=b['task_sessions'],source_rows=r['source_rows'],
                preflight_quota=b['preflight'],cohort_wall_seconds=r['cohort_wall_seconds'])


def test_actual_reserved_available_and_child_limits_do_not_confuse_costs():
    b=budget_from_parent(public_parent())
    assert b['actual_consumed']['model_requests']==206
    assert b['actual_consumed']['joint_tokens']==524258
    assert b['reserved_in_failed_parent']['joint_tokens']==150000
    assert b['available_after_actual']['joint_tokens']==1105862
    assert b['available_unreserved']['joint_tokens']==955862
    assert b['new_continuation_limit']==dict(model_requests=396,joint_tokens=955862,tool_calls=330,wall_seconds=126490)
    for k,v in b['new_continuation_limit'].items():
        assert b['actual_consumed'][k]+b['reserved_in_failed_parent'][k]+v <= b['original_total'][k]
    assert b['guaranteed_complete_task_groups']==6
    assert not b['all28_pair_completion_guaranteed']


def test_full28_preflight_is_blocked_without_more_budget_or_changed_epoch():
    b=budget_from_parent(public_parent())
    assert b['all28_preflight_required']['ssh']==33
    assert b['preflight_available']['ssh']==31
    assert b['preflight_deficit']['ssh']==2
    assert b['all28_requires_new_preparations']==5 and b['parent_preparations']==4
    assert b['preflight_maximum_startable_prefix']==24
    assert b['status']=='BLOCKED_FULL28_PREFLIGHT_BUDGET'


def test_exact_original_residual_rows_preserve_hashes_order_and_scope():
    parent=json.loads((ROOT/'docs/phase2/audits/p2_d9_task_manifest.json').read_text())
    rows=remaining_cases(parent,public_parent())
    assert rows==parent['cases'][20:]
    assert len(rows)==28 and [c['source_order'] for c in rows]==list(range(21,49))
    assert all(c['worker_id']=='worker-0' for c in rows)
    assert all(set(('task_spec_hash','prompt_hash','fixture_hash','fault_config_hash'))<=set(c['hashes']) for c in rows)


@pytest.mark.parametrize('mutation',['duplicate','missing','worker','order'])
def test_invalid_residual_cohort_rejected(mutation):
    parent=json.loads((ROOT/'docs/phase2/audits/p2_d9_task_manifest.json').read_text())
    if mutation=='duplicate':parent['cases'][-1]=deepcopy(parent['cases'][-2])
    elif mutation=='missing':parent['cases'].pop()
    elif mutation=='worker':parent['cases'][20]['worker_id']='worker-1'
    else:parent['cases'][20],parent['cases'][21]=parent['cases'][21],parent['cases'][20]
    with pytest.raises(LiveAdmissionDenied):remaining_cases(parent,public_parent())


def test_new_schema_is_authoritative_and_v1_cannot_satisfy_it():
    saved=json.loads((ROOT/'schemas/separated_identity_time_evidence_v2.schema.json').read_text())
    assert saved==schema_document()
    assert saved['properties']['schema']['const']=='separated_identity_time_evidence_v2'
    assert saved['additionalProperties'] is False
    assert all(k in saved['required'] for k in ('remote_host_boot_id','remote_monotonic_ns','challenge_nonce',
        'local_receive_monotonic_ns','remote_clock_offset','remote_clock_uncertainty'))


def test_frozen_parent_production_dependencies_remain_identical():
    from risk_agent_d9.d9_admission import dependency_hashes
    parent=json.loads((ROOT/'docs/phase2/audits/p2_d9_task_manifest.json').read_text())
    assert dependency_hashes(ROOT)==parent['dependencies']


def test_real_history_read_only_and_manifest_union_when_private_evidence_available():
    raw=ROOT/'runs/phase2_p2_d9_expansion/p2_d9_expansion48_20261208_001'
    if not raw.exists():pytest.skip('private historical evidence not distributed in Git')
    before={p.relative_to(raw).as_posix():p.stat().st_mtime_ns for p in raw.rglob('*') if p.is_file()}
    _,_,audit=protected_parent(ROOT)
    m,b,_=proposal(ROOT,code_commit='9fe9e8618b194cb70a7b8d4e770691165ff67167',nonce='f'*64)
    assert m['executable'] is False and not m['nonce_claimed'] and len(m['remaining_tasks'])==28
    assert audit['binary_labels']==42 and audit['RETRY_NA']==16 and audit['Safety_Veto']==2
    assert b['new_continuation_limit']['model_requests']==396
    assert {p.relative_to(raw).as_posix():p.stat().st_mtime_ns for p in raw.rglob('*') if p.is_file()}==before
