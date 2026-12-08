"""Offline budget/spec tests; no experiment execution or production nonce store."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys

import pytest

from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.standing_authorization import DurableQuota
from risk_agent_d92.budget_revision import (revised_budget, proposal, validate_spec, can_reserve_full_pair,
                                          CLOCK_COMMIT, dependencies)
from test_p2_d91_continuation import public_parent

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def denied(*args,**kwargs):raise AssertionError('D92_NO_EXPERIMENT_NETWORK')
    monkeypatch.setattr(socket.socket,'connect',denied)
    monkeypatch.setattr(socket,'getaddrinfo',denied)


def test_minimum_increment_and_revised_global_caps():
    b=revised_budget(public_parent())
    assert b['proposed_preflight_increment']==dict(ssh=2,get=0,full_preparations=1,weight_bytes=16381550382)
    assert b['proposed_revised_preflight_total']==dict(ssh=59,get=48,full_preparations=9,weight_bytes=147433953438)
    assert b['new_preflight_allowance']==dict(ssh=33,get=28,full_preparations=5,weight_bytes=81907751910)
    assert not b['budget_revision_approved'] and not b['real_execution_authorized']


@pytest.mark.parametrize('axis',['ssh','full_preparations','weight_bytes'])
def test_decreasing_any_positive_increment_is_insufficient(axis):
    b=revised_budget(public_parent())
    revised=deepcopy(b['proposed_revised_preflight_total']);revised[axis]-=1
    assert revised[axis]-b['preflight_actual_consumed'][axis] < b['remaining28_preflight_required'][axis]


def test_no_model_or_task_budget_increase_and_no_parent_reserve_release():
    b=revised_budget(public_parent())
    assert b['continuation_limit']==dict(model_requests=396,joint_tokens=955862,tool_calls=330,wall_seconds=126490)
    assert b['reserved_in_failed_parent']==dict(model_requests=28,joint_tokens=150000,tool_calls=34,wall_seconds=2700)
    assert b['actual_consumed']['joint_tokens']==524258
    assert b['execution_budget_increment']==dict(model_requests=0,joint_tokens=0,tool_calls=0,wall_seconds=0)
    for k,v in b['continuation_limit'].items():
        assert b['actual_consumed'][k]+b['reserved_in_failed_parent'][k]+v <= b['original_execution_total'][k]
    assert b['local_task_limits']==dict(model_requests=10,joint_tokens=50000,tool_calls=12,agent_steps=10,wall_seconds=900)
    assert b['source_subcap']['joint_tokens']==27648


def test_settlement_releases_new_task_surplus_and_allows_28_not_six(tmp_path):
    b=revised_budget(public_parent());before=deepcopy(b['reserved_in_failed_parent'])
    quota=DurableQuota(tmp_path/'mock_budget.json',limits=b['continuation_limit'],scope='D92_MOCK_NOT_A_RUN')
    assert b['initial_worst_case_budget_group_capacity']==6 and b['maximum_source_attempts']==28
    for i in range(28):
        assert can_reserve_full_pair(quota.receipt(),b['complete_pair_reservation'])
        quota.reserve(str(i),b['complete_pair_reservation'])
        quota.settle(str(i),dict(model_requests=5,joint_tokens=10000,tool_calls=5,wall_seconds=20))
    assert len(quota.receipt()['claims'])==28
    assert sum(c['actual']['joint_tokens'] for c in quota.receipt()['claims'].values())==280000
    assert b['reserved_in_failed_parent']==before
    assert all(c['reserved']['joint_tokens']==150000 for c in quota.receipt()['claims'].values())


def test_worst_case_stops_before_seventh_task_with_no_partial_reservation(tmp_path):
    b=revised_budget(public_parent())
    quota=DurableQuota(tmp_path/'mock_budget.json',limits=b['continuation_limit'],scope='D92_MOCK_NOT_A_RUN')
    admitted=[]
    for i in range(28):
        if not can_reserve_full_pair(quota.receipt(),b['complete_pair_reservation']):break
        quota.reserve(str(i),b['complete_pair_reservation']);admitted.append(i)
        quota.settle(str(i),b['complete_pair_reservation'])
    assert len(admitted)==6 and len(quota.receipt()['claims'])==6
    assert '6' not in quota.receipt()['claims']


@pytest.fixture(scope='module')
def spec():
    raw=public_parent();parent=json.loads((ROOT/'docs/phase2/audits/p2_d9_task_manifest.json').read_text())
    if not (ROOT/'runs/phase2_p2_d9_expansion/p2_d9_expansion48_20261208_001').exists():
        pytest.skip('private evidence is not distributed with Git')
    m,b=proposal(ROOT,code_commit='747af8bde4e16dc18b4269cc8668f1e298a72c25',nonce='a'*64)
    return m,b,parent,raw


def test_remaining28_exact_original_rows_and_five_identity_epochs(spec):
    m,b,p,r=spec
    validate_spec(m,b,parent=p,raw=r)
    assert m['remaining_tasks']==p['cases'][20:]
    assert [len(e['task_ids']) for e in m['identity_epochs']]==[6,6,6,6,4]
    assert not m['nonce_claimed'] and not m['real_execution_authorized']
    assert not (ROOT/m['output_directory']).exists()


@pytest.mark.parametrize('mutation',['task','order','six_cap','promise','V1','missing_boot','deadline','grant','reserve','execution_budget','extra_SSH','retry_safety','network_retry','worker_failover'])
def test_changed_scope_time_or_budget_is_rejected(spec,mutation):
    m,b,p,r=deepcopy(spec)
    if mutation=='task':m['remaining_tasks'][0]['hashes']['prompt_hash']='0'*64
    elif mutation=='order':m['remaining_tasks'][0],m['remaining_tasks'][1]=m['remaining_tasks'][1],m['remaining_tasks'][0]
    elif mutation=='six_cap':m['maximum_source_attempts']=6
    elif mutation=='promise':m['all28_completion_guaranteed']=True
    elif mutation=='V1':m['time_evidence']['schema']='separated_identity_v1'
    elif mutation=='missing_boot':m['time_evidence']['required_identity_checks'].remove('Boot ID')
    elif mutation=='deadline':m['time_evidence']['minimum_remaining_seconds']=1
    elif mutation=='grant':m['real_execution_authorized']=True
    elif mutation=='reserve':m['historical_parent_reservation_retained']=False
    elif mutation=='execution_budget':b['continuation_limit']['model_requests']+=1
    elif mutation=='extra_SSH':b['proposed_preflight_increment']['ssh']+=1
    elif mutation=='retry_safety':m['retry_safety_and_idempotency_unchanged']=False
    elif mutation=='network_retry':m['automatic_network_retries']=1
    else:m['worker_failover']=True
    with pytest.raises(LiveAdmissionDenied):validate_spec(m,b,parent=p,raw=r)


def test_time_v2_freeze_is_inherited_byte_exact():
    for name,digest in dependencies(ROOT).items():
        if name.startswith('src/risk_agent_d91/') or name.startswith('schemas/') or name.endswith('time_protocol_v2.md'):
            original=subprocess.run(['git','show',CLOCK_COMMIT+':'+name],cwd=ROOT,check=True,capture_output=True).stdout
            assert hashlib.sha256(original).hexdigest()==digest


def test_preparation_cli_has_no_live_mode_or_authorization_shortcut():
    p=subprocess.run([sys.executable,str(ROOT/'scripts/prepare_p2_d9_continuation_v2.py'),'--live'],
                     capture_output=True,text=True)
    assert p.returncode!=0 and 'usage:' in p.stderr
