"""Offline analysis integrity checks; synthetic containers never count as real data."""
import hashlib
import json
from pathlib import Path

import pytest

from scripts.analyze_frozen_b2 import verified_manifest,analyze,paired_cost_intervals
from risk_agent.intervention.model_backed_runner import publish_manifest,write_json
from live_gate_helpers import no_live_network


def test_manifest_checks_exact_bytes_size_and_explicit_digest(tmp_path):
    (tmp_path/'evidence.bin').write_bytes(b'\x00\xff\n')
    publish_manifest(tmp_path)
    sha=hashlib.sha256((tmp_path/'artifact_manifest.json').read_bytes()).hexdigest()
    assert len(verified_manifest(tmp_path,sha))==1
    with pytest.raises(ValueError):verified_manifest(tmp_path,'0'*64)
    (tmp_path/'evidence.bin').write_bytes(b'\x00\xfe\n')
    with pytest.raises(ValueError):verified_manifest(tmp_path,sha)


def test_manifest_path_escape_is_rejected(tmp_path):
    outside=tmp_path/'outside';outside.write_bytes(b'x')
    root=tmp_path/'inner';root.mkdir()
    write_json(root/'artifact_manifest.json',{'../outside':{'sha256':hashlib.sha256(b'x').hexdigest(),'size_bytes':1}})
    with pytest.raises(ValueError):verified_manifest(root)


@pytest.mark.parametrize('status,role,transport',[
    ('BLOCKED_OR_PARTIAL','live_engineering_pilot_not_formal','LiveHTTPTransport'),
    ('ENGINEERING_COMPLETED','offline_fixture_not_formal','MockTransport'),
    ('ENGINEERING_COMPLETED','live_engineering_pilot_not_formal','MockTransport')])
def test_partial_mock_or_wrong_transport_cannot_be_analyzed_as_complete_real_B2(tmp_path,status,role,transport):
    root=tmp_path;batch=root/'runs/batch';oof=root/'runs/oof';batch.mkdir(parents=True);oof.mkdir()
    for name in ('summary','predictions','folds','fold_manifest','source_context'):write_json(oof/(name+'.json'),{})
    publish_manifest(oof)
    write_json(batch/'batch_results.json',dict(status=status,evidence_role=role,research_dataset_eligible=False,
        branches=[{'transport_mode':transport} for _ in range(27)],not_applicable=[{} for _ in range(9)],
        batch={'completed_CP_count':12}))
    publish_manifest(batch)
    with pytest.raises(ValueError,match='complete real frozen'):
        analyze(root=root,batch_path=batch/'batch_results.json',oof_directory=oof,
            oof_manifest_sha256=hashlib.sha256((oof/'artifact_manifest.json').read_bytes()).hexdigest(),output=root/'output')
    assert not (root/'output').exists()


def test_analysis_cannot_read_outside_private_run_storage(tmp_path):
    with pytest.raises(ValueError,match='private local'):
        analyze(root=tmp_path,batch_path=tmp_path/'external/batch_results.json',oof_directory=tmp_path/'runs/oof',
            oof_manifest_sha256='0'*64,output=tmp_path/'output')


def test_paired_cost_bootstrap_keeps_template_clusters_and_original_cost_vector():
    names=('model_requests','total_tokens','tool_calls','wall_latency_seconds')
    rows=[{'template_id':g,'additional_cost':{n:float(i) for n in names}} for g,i in [('a',1),('a',1),('b',3)]]
    pairs={'results':{'RETRY':{'pairs':rows}}}
    a=paired_cost_intervals(pairs,repetitions=20);b=paired_cost_intervals(pairs,repetitions=20)
    assert a==b and a['unit']=='template_id' and a['model_refits']==0
    assert a['results']['RETRY']['paired_CP']==3 and a['results']['RETRY']['template_clusters']==2
    interval=a['results']['RETRY']['intervals']['total_tokens']
    assert interval['lower']==1 and interval['upper']==3 and interval['valid_resamples']==20


def test_no_cost_interval_is_invented_from_one_template():
    row={'template_id':'one','additional_cost':{n:0 for n in ('model_requests','total_tokens','tool_calls','wall_latency_seconds')}}
    value=paired_cost_intervals({'results':{'REPLAN':{'pairs':[row]}}},repetitions=20)
    assert value['results']['REPLAN']['intervals']['total_tokens']['lower'] is None
