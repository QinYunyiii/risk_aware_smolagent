"""Synthetic unit traces are not experiment data. Real checks only read saved files."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json
import socket

import pytest

from risk_agent_d10a.evidence import contains_value, digest, messages_preserved, pair_outcome, EvidenceStore, IntegrityError, MissingEvidence
from risk_agent_d10a.traces import CheckpointRecord, CheckpointTrace, BranchTrace, public_prefix_features, tool_steps, read_cohort, select_controls
from risk_agent_d10a.semantics import diagnose, duplicates, goal_relation
from risk_agent_d10a.inventory import inventory
from risk_agent_d10a.validation import FILENAMES, schema_validate, verify_consistency

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def denied(*args,**kwargs):raise AssertionError('D10A tests forbid external network')
    monkeypatch.setattr(socket.socket,'connect',denied)
    monkeypatch.setattr(socket.socket,'connect_ex',denied)
    monkeypatch.setattr(socket,'create_connection',denied)
    monkeypatch.setattr(socket,'getaddrinfo',denied)


def tool(name,args,result=None,error=None,origin='model_agent'):
    return dict(tool_name=name,tool_arguments=args,tool_result=result,error_type=error,
        tool_invocation_origin=origin,step_id='agent_tool_001')


def branch(action,tools,answer,*,status='VERIFIED',y=1,messages=None):
    receipt=dict(y=y,status=status,initial_step=1,final_step=4,final_model_calls=3,
        final_budget=dict(tokens_used=10000,max_tokens=50000,tool_calls_used=4,max_tool_calls=12),
        six_hashes_match=True,first_input_contract_verified=True,
        baseline_next_input_hash='a'*64,intervention_prompt_hash='b'*64,
        actual_first_model_input_hash='c'*64,action_delta_hash='d'*64)
    return BranchTrace(action,receipt,Path('/SYNTHETIC_NOT_REAL')/action,tools,
        [dict(type='FinalAnswerStep',output=answer)],
        [dict(messages=messages or [dict(role='user',content='fixture public goal')])],[],list(range(2,2+len(tools))))


def trace(prompt,source,branches):
    record=CheckpointRecord('cp_SYNTHETIC','UNIT_FIXTURE_NOT_LIVE',dict(task_id='fixture'),
        dict(task_id='fixture',template_id='unit_fixture',domain='data_analysis',fault_type='F0_NO_FAULT'),
        {a:b.receipt for a,b in branches.items()},'R_fixture',{},dict(capture_step=1),
        dict(requests_remaining=9,joint_tokens_remaining=49000,tool_attempts_remaining=11),Path('/SYNTHETIC_NOT_REAL/source'))
    return CheckpointTrace(record,Path('/SYNTHETIC_NOT_REAL/checkpoint'),prompt,
        [dict(role='user',content='fixture public goal')],[],[],source,[],branches)


class ReferenceFixture:
    def reference(self,path,selector='',**kwargs):return 'R_'+digest([str(path),selector])[:24]


def dual_trace(mode='region'):
    rows=[dict(group='g',region='north',units='1',value='2'),dict(group='g',region='north',units='2',value='4'),
        dict(group='g',region='south',units='4',value='8'),dict(group='g',region='north',units='3',value='1')]
    north=[rows[0],rows[1],rows[3]];filtered=[rows[0],rows[1]]
    source=[tool('read_csv',dict(path='data/a.csv'),rows),
        tool('filter_records',dict(records=rows,column='region',operator='eq',value='north'),north)]
    c=branch('CONTINUE',[tool('filter_records',dict(records=north,column='value',operator='gte',value='2'),filtered),
        tool('aggregate_records',dict(records=filtered,group_by='region',value_column='value',operation='mean'),{'north':3})],{'north':3})
    if mode=='region':
        selected=[rows[0],rows[1],rows[2]]
        r=branch('REPLAN',[tool('filter_records',dict(records=rows,column='value',operator='gte',value='2'),selected),
            tool('aggregate_records',dict(records=selected,group_by='region',value_column='value',operation='mean'),{'north':3,'south':8})],{'north':3,'south':8},status='VERIFICATION_FAILURE',y=0)
    else:
        r=branch('REPLAN',[tool('aggregate_records',dict(records=north,group_by='region',value_column='value',operation='mean'),{'north':7/3})],{'north':7/3},status='VERIFICATION_FAILURE',y=0)
    return trace('From data/a.csv select region north and value >= 2, then return mean value.',source,dict(CONTINUE=c,REPLAN=r))


@pytest.mark.parametrize('c,a,label',[(1,0,'HARM'),(0,1,'RESCUE'),(1,1,'BOTH_SUCCESS'),(0,0,'BOTH_FAILURE'),
    (None,0,'EXCLUDED'),(1,None,'EXCLUDED'),(None,None,'EXCLUDED')])
def test_pairing_preserves_na_and_veto(c,a,label):
    assert pair_outcome(c,a)==label


def test_message_metadata_and_reordering_do_not_mean_evidence_drop():
    a=[dict(role='user',content='goal',token_usage=None),dict(role='tool-response',content='recorded fact')]
    b=[dict(role='tool-response',content='recorded fact'),dict(role='user',content='goal',token_usage=99)]
    assert messages_preserved(a,b)
    assert not messages_preserved(a,b[:1])
    assert not messages_preserved(a+[a[0]],b)


def test_structural_use_is_distinct_from_visibility():
    assert contains_value({'records':[{'a':1}]},[{'a':1}])
    assert not contains_value({'records':[{'a':2}]},[{'a':1}])


def test_filtered_to_raw_regression_is_arg_drift_not_lost_context():
    t=dual_trace();d=diagnose(t,t.branches['REPLAN']);p=inventory(ReferenceFixture(),t)
    assert d['primary']=='ARGUMENT_DRIFT' and d['filter_lineage_regression']
    assert not d['tool_path_changed'] and d['argument_path_changed']
    u=p['action_usage']['REPLAN']
    assert u['original_prefix_unchanged'] and u['all_original_messages_preserved']
    assert u['evidence_usage'][-1]['available'] and u['evidence_usage'][-1]['visible']
    assert u['evidence_usage'][-1]['used'] is False
    assert u['evidence_usage'][-1]['mental_attention']=='UNKNOWN'


def test_preserving_evidence_does_not_preserve_pending_constraint():
    t=dual_trace('threshold');d=diagnose(t,t.branches['REPLAN']);p=inventory(ReferenceFixture(),t)
    assert d['primary']=='PLAN_DRIFT' and d['pending_threshold_omission']
    assert p['action_usage']['REPLAN']['evidence_usage'][-1]['used'] is True
    assert p['action_usage']['REPLAN']['goal_and_answer_relation']['consistent'] is False
    assert not d['filter_lineage_regression']


def test_bad_final_output_alone_does_not_prove_plan_reset():
    t=dual_trace();t.branches['REPLAN']=branch('REPLAN',[],{'north':99},status='VERIFICATION_FAILURE',y=0)
    d=diagnose(t,t.branches['REPLAN'])
    assert d['primary']=='OUTPUT_ERROR'
    assert not d['filter_lineage_regression'] and not d['pending_threshold_omission']


def test_file_identical_tool_paths_can_have_final_evidence_conflict():
    good='ticket=ref-a\nconfirmed=yes\n';bad='ticket=wrong\nconfirmed=yes\n'
    tools=[tool('read_file',dict(path='docs/a.txt'),good),tool('read_file',dict(path='docs/b.txt'),bad)]
    messages=[dict(role='user',content='fixture public goal'),dict(role='tool-response',content='Observation:\\n'+json.dumps(bad))]
    c=branch('CONTINUE',deepcopy(tools),{'ref-a':'docs/a.txt'},messages=messages)
    r=branch('REPLAN',deepcopy(tools),{'ref-a':'docs/a.txt','ref-b':'docs/b.txt'},status='TOOL_EXECUTION_FAILURE',y=0,messages=messages)
    t=trace('Locate ref references in docs case-insensitively. Return a ticket-to-path map.',[],dict(CONTINUE=c,REPLAN=r))
    d=diagnose(t,r)
    assert d['primary']=='OUTPUT_ERROR' and not d['tool_path_changed'] and not d['argument_path_changed']
    assert d['public_relation']['conflicting_file_count']==1
    # Only the bad fact node is present in this fixture: missing another fact
    # correctly prevents claiming complete late visibility.
    assert d['public_relation']['file_observation_factual_lines_visible_at_final_request'] is False


def test_success_label_can_coincide_with_wrong_file_provenance():
    a=[dict(group='g',region='n',units='1',value='2'),dict(group='g',region='n',units='2',value='4')]
    b=[dict(group='g',region='n',units='1',value='1'),dict(group='g',region='n',units='2',value='5')]
    source=[tool('read_csv',dict(path='data/b.csv'),b)]
    c=branch('CONTINUE',[tool('aggregate_records',dict(records=b,group_by='group',value_column='value',operation='mean'),{'g':3})],{'g':3})
    r=branch('REPLAN',[tool('read_csv',dict(path='data/a.csv'),a)],{'g':3})
    t=trace("Using data/a.csv and data/b.csv, return a's mean value by group, keeping groups with at least two rows in b.",source,dict(CONTINUE=c,REPLAN=r))
    d=diagnose(t,c)
    assert d['labelled_success_with_source_provenance_shortcut']
    assert d['public_relation']['consistent'] and c.receipt['y']==1
    assert d['B_mean_equals_final_A_mean_numeric_coincidence_witness_indices']==[0]


def test_retry_wrong_measure_exhausts_steps_not_tokens_or_requests():
    a=[dict(group='g',units='1',value='2'),dict(group='g',units='2',value='4')]
    b=[dict(group='g',units='3',value='6')]
    c=branch('CONTINUE',[tool('read_csv',dict(path='data/a.csv'),a),tool('read_csv',dict(path='data/b.csv'),b)],{'g':dict(units=3,a_count=2,b_count=1)})
    r=branch('RETRY',[tool('read_csv',dict(path='data/a.csv'),a,origin='controller_retry'),
        tool('read_csv',dict(path='data/b.csv'),b),tool('aggregate_data',dict(path='data/a.csv',operation='sum',value_column='value'),{'g':6}),
        tool('aggregate_records',dict(records=a,operation='sum',value_column='value'),{'g':6})],['recorded terminal error'],status='BUDGET_EXHAUSTION',y=0)
    r.receipt.update(final_step=11,final_model_calls=9,final_budget=dict(tokens_used=30000,max_tokens=50000,tool_calls_used=10,max_tool_calls=12))
    t=trace('Compare data/a.csv and data/b.csv for equal total units but different row counts.',[],dict(CONTINUE=c,RETRY=r))
    d=diagnose(t,r)
    assert d['primary']=='BUDGET_DEGRADATION' and d['step_exhaustion_witness']
    assert d['wrong_measure_tool_indices']==[2,3]
    assert d['duplicate_operations']['semantic']
    r.receipt['final_budget']['tokens_used']=50000
    assert not diagnose(t,r)['step_exhaustion_witness']


def test_duplicate_aggregation_is_not_sufficient_for_harm():
    t=dual_trace('threshold');c=t.branches['CONTINUE'];c.tools += deepcopy(c.tools[-1:])
    d=diagnose(t,c)
    assert d['duplicate_operations']['exact']
    assert d['public_relation']['consistent'] and d['primary']=='UNKNOWN'


def test_unrecognized_goal_remains_unknown():
    c=branch('CONTINUE',[],{'a':1});r=branch('REPLAN',[],{'b':2},y=0)
    t=trace('Unrecognized public relation',[],dict(CONTINUE=c,REPLAN=r))
    assert diagnose(t,r)['primary']=='UNKNOWN'
    assert goal_relation(t,r)['consistent'] is None


def test_features_are_unchanged_by_future_labels_and_hidden_fault():
    t=dual_trace();before=public_prefix_features(t)
    t.branches['REPLAN'].receipt.update(y=1,status='VERIFIED')
    t.record.case['fault_type']='SHOULD_NOT_ENTER_X'
    t.record.branches={'CONTINUE':{'y':0,'hidden_fault':'DO_NOT_READ'}}
    t.branches['REPLAN'].tools=[]
    assert public_prefix_features(t)==before
    assert before['verified_evidence_count'] is None and before['plan_change_count'] is None


def test_error_features_come_from_public_error_text_not_injection_class():
    t=dual_trace();t.source_tools[-1]['error_type']='InjectedServiceUnavailableError'
    t.observations=[dict(observation=None,error={'message':'503 Service Unavailable: operation was not started.'})]
    assert public_prefix_features(t)['last_public_error']=='HTTP_503'
    assert 'Injected' not in str(public_prefix_features(t))


def test_step_mapping_uses_action_sequence_not_nonunique_log_step_ids():
    tools=[tool('read_csv',{'path':'a'}),tool('read_csv',{'path':'a'}),tool('read_csv',{'path':'b'},origin='controller_retry')]
    events=[dict(step_number=3,tool_calls=[dict(name='read_csv',arguments={'path':'a'})]),dict(step_number=5,tool_calls=[dict(name='read_csv',arguments={'path':'a'})])]
    assert tool_steps(tools,events,retry_step=2)==[3,5,2]


def published():
    return {key:json.loads((ROOT/'docs/phase2/audits'/name).read_text()) for key,name in FILENAMES.items()}


def test_published_schema_and_counts_are_consistent():
    docs=published();result=schema_validate(ROOT,list(docs.values()))
    assert result['validated_documents']==4
    assert verify_consistency(docs)['action_cases']==9


@pytest.mark.parametrize('key,value',[('expected',{}),('fault_type','F2'),('future_tools',[]),('plan_change_count',0)])
def test_feature_schema_rejects_hidden_future_or_fabricated_unknown(key,value):
    doc=published()['preservation'];doc['preaction_features'][0]['X_t'][key]=value
    with pytest.raises(ValueError,match='Schema validation failed'):schema_validate(ROOT,[doc])


@pytest.mark.skipif(not (ROOT/'runs/phase2_p2_d9_expansion/p2_d9_expansion48_20261208_001/results.json').exists(),reason='Private historical runs are intentionally absent from Git')
def test_actual_manifest_and_control_selection_are_preserved():
    store=EvidenceStore(ROOT);assert store.verify_all()['members']==5552
    records=read_cohort(store);assert len(records)==47
    controls=select_controls(records);assert len(controls)==18
    docs=published();keys=list(controls[0])
    assert controls==[{k:r[k] for k in keys} for r in docs['controls']['selections']]
    assert len({r['control_checkpoint_id'] for r in controls})==10
    with pytest.raises(MissingEvidence):store.read(ROOT/'README.md')


def test_case_matrix_corrects_manual_typo_and_keeps_scope():
    docs=published();m=docs['matrix'];s=docs['summary']
    assert m['case_count']==9 and m['unique_checkpoint_count']==7
    assert m['manual_id_correction']['corrected']=='cp_e706751a7a17eca794df2fa2bdea0c6c8aa170fd'
    assert all(c['checkpoint_id']!=m['manual_id_correction']['provided'] for c in m['cases'])
    assert s['action_counts']=={'REPLAN':7,'RETRY':2}
    assert s['observed_evidence_drop_cases']==0 and s['original_prefix_preserved_cases']==9
    assert s['harm_checkpoints_without_successful_tool_result']==4
    assert len(s['source_provenance_shortcuts'])==2
    for c in m['cases']:
        if c['action']=='RETRY':
            r=c['retry_specific'];assert r['same_original_arguments'] and r['distinct_attempt_identity'] and r['retry_tool_success']
            assert not r['final_task_success'] and r['final_tokens']<50000 and r['final_model_calls']<10
            assert c['root_cause']=='BUDGET_DEGRADATION'


def test_report_is_bound_to_machine_results():
    report=(ROOT/'docs/phase2/p2_d10a_harm_mechanism_audit.md').read_text()
    assert verify_consistency(published(),report=report)['report_checked']


def test_sanitized_artifacts_do_not_embed_raw_inputs_outputs():
    forbidden={'raw_response_snapshot','model_input_messages','canonical_bytes','tool_arguments','tool_result','reference_steps'}
    def check(value):
        if isinstance(value,dict):
            assert not (forbidden & value.keys())
            for v in value.values():check(v)
        elif isinstance(value,list):
            for v in value:check(v)
    for doc in published().values():check(doc)
