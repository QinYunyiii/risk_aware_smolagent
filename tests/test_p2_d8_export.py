"""Offline evidence-integrity and small-sample reporting boundaries."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('d8_export',ROOT/'scripts/export_p2_d8_results.py')
export=importlib.util.module_from_spec(spec);spec.loader.exec_module(export)


@pytest.mark.parametrize('change',['content','missing','size'])
def test_modified_evidence_is_never_exported_as_verified(tmp_path,change):
    p=tmp_path/'evidence.json';p.write_bytes(b'{}')
    inventory={'evidence.json':{'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'size_bytes':2}}
    (tmp_path/'artifact_manifest.json').write_text(json.dumps(inventory))
    assert export.verify_run(tmp_path)==inventory
    if change=='missing':p.unlink()
    elif change=='size':p.write_bytes(b'[]\n')
    else:p.write_bytes(b'[]')
    with pytest.raises(ValueError,match='RAW_ARTIFACT_CHANGED'):export.verify_run(tmp_path)


def test_manifest_path_escape_is_rejected(tmp_path):
    base=tmp_path/'run';base.mkdir();outside=tmp_path/'outside';outside.write_bytes(b'{}')
    inventory={'../outside':{'sha256':hashlib.sha256(b'{}').hexdigest(),'size_bytes':2}}
    (base/'artifact_manifest.json').write_text(json.dumps(inventory))
    with pytest.raises(ValueError,match='RAW_ARTIFACT_CHANGED'):export.verify_run(base)


def test_single_template_per_domain_cannot_produce_cost_confidence_claim():
    value=export.cost_intervals(dict(pairs=[dict(checkpoint_id='cp1',domain='data',template_id='t1')],
        costs=[dict(checkpoint_id='cp1',delta_joint_tokens=-100,delta_tool_calls=-1,delta_recovery_latency=-.1)]))
    assert value['status']=='UNKNOWN_NOT_ESTIMABLE_SINGLE_TEMPLATE_PER_STRATUM'
    assert value['confidence_intervals'] is None
