"""Offline evidence reconciliation must not conflate reservations with costs."""
import copy
import json
from pathlib import Path
import socket

import pytest
from scripts.audit_p2_d9_completed_run import reconcile

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError('OFFLINE_RECONCILIATION_ONLY')
    monkeypatch.setattr(socket.socket, 'connect', deny)
    monkeypatch.setattr(socket, 'getaddrinfo', deny)


def fixture():
    cost = dict(model_requests=2, joint_tokens=20, tool_calls=1, wall_seconds=1)
    reserve = dict(model_requests=28, joint_tokens=150000, tool_calls=34, wall_seconds=2700)
    raw = dict(budget_ledger=[dict(cost=cost)], cohort_quota=dict(limits=cost,
               claims=dict(done=dict(reserved=reserve, actual=cost), not_started=dict(reserved=reserve))))
    wire = [dict(raw_response_snapshot=dict(usage=dict(total_tokens=10))) for _ in range(2)]
    return raw, wire


def test_unstarted_task_reservation_is_not_actual_usage():
    raw, wire = fixture()
    result = reconcile(raw, wire)
    assert result['actual_settled_execution_cost']['joint_tokens'] == 20
    assert result['conservative_parent_charged']['joint_tokens'] == 150020
    assert result['outstanding_unexecuted_reservation']['model_requests'] == 28


@pytest.mark.parametrize('change', ['usage', 'missing', 'requests'])
def test_usage_reconciliation_fails_closed(change):
    raw, wire = fixture()
    if change == 'usage':
        wire[0]['raw_response_snapshot']['usage']['total_tokens'] += 1
    elif change == 'missing':
        wire[0]['raw_response_snapshot'].pop('usage')
    else:
        raw['budget_ledger'][0]['cost']['model_requests'] += 1
    with pytest.raises(ValueError):
        reconcile(raw, wire)


def test_published_stop_has_no_future_action_labels_or_false_actual_cost():
    audit = json.loads((ROOT/'docs/phase2/audits/p2_d9_execution_audit.json').read_text())
    results = json.loads((ROOT/'docs/phase2/audits/p2_d9_results.json').read_text())
    tasks = audit['task_execution_ledger']
    assert len(tasks) == 48 and sum(t['source_attempted'] for t in tasks) == 20
    for task in tasks:
        if not task['source_attempted']:
            assert task['checkpoint_id'] is None
            assert all(v['y'] is None and v['status'] == 'NOT_EXECUTED' for v in task['actions'].values())
    assert audit['actual_settled_execution_cost']['model_requests'] == results['evidence_integrity']['wire_rows']
    assert audit['actual_settled_execution_cost']['joint_tokens'] == results['known_provider_usage']['total_tokens']
    assert audit['provider_generating_branches'] > audit['branches_with_binary_Y']
    assert audit['experiment_status'] == 'BLOCKED' and not audit['research_dataset_eligible']
