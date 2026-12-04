"""Unknown runtime-package metadata is auditable only in the engineering Pilot."""
import hashlib
import json
import runpy
from pathlib import Path
from datetime import datetime,timedelta

import httpx2
import pytest

from live_gate_helpers import ROOT, no_live_network
from test_user_confirmed_admission import binding, setup, server_record, b0_receipt, b1_envelope
from risk_agent.intervention.server_identity_attestation import validate_metadata
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent.intervention.user_confirmed_admission import make_user_server_evidence
from risk_agent.intervention.trusted_operator_verifier import canonical_bytes


def unknown_metadata(setup):
    d=json.loads(server_record(setup));m=d['metadata']
    m.update(vllm_version='UNKNOWN',vllm_version_status='UNKNOWN',engineering_pilot_only=True,
        research_dataset_eligible=False,vllm_version_audit=dict(status='UNKNOWN',version='UNKNOWN',reason='METADATA_MATCH_COUNT_NOT_ONE',match_count=0))
    return m,d['ssh_audit']


@pytest.mark.parametrize('case',['missing','multiple','newer','no_version','verified'])
def test_package_metadata_audit_keeps_unknown_reasons_without_inventing_version(tmp_path,case):
    inspect=runpy.run_path(str(ROOT/'scripts/collect_worker1_identity.py'))['inspect_vllm_metadata']
    environment=tmp_path/'venv';exe=environment/'bin/python'
    if case!='missing':
        path=environment/'lib/python3.12/site-packages/vllm-1.2.3.dist-info/METADATA'
        path.parent.mkdir(parents=True);path.write_text('Name: vllm\n'+('' if case=='no_version' else 'Version: 1.2.3\n'))
        if case=='multiple':
            other=path.parent.parent/'vllm-2.dist-info/METADATA';other.parent.mkdir();other.write_text('Version: 2\n')
    result=inspect(exe,0 if case=='newer' else 1e12)
    assert result['status']==('VERIFIED_METADATA_PREDATES_PROCESS' if case=='verified' else 'UNKNOWN')
    assert result['version']==('1.2.3' if case=='verified' else 'UNKNOWN')
    if case in ('missing','multiple'):assert result['reason']=='METADATA_MATCH_COUNT_NOT_ONE'
    if case=='newer':assert result['reason']=='METADATA_NEWER_THAN_PROCESS'
    if case=='no_version':assert result['reason']=='METADATA_VERSION_MISSING'


def test_unknown_is_allowed_only_for_explicit_engineering_metadata(setup):
    m,_=unknown_metadata(setup)
    validate_metadata(m,ROOT,allow_unknown_vllm_version=True)
    with pytest.raises(LiveAdmissionDenied,match='explicit_engineering_pilot'):
        validate_metadata(m,ROOT)


@pytest.mark.parametrize('field,value',[('engineering_pilot_only',False),('research_dataset_eligible',True),
    ('vllm_version_status','VERIFIED'),('vllm_version_audit',{}),('vllm_version','claimed-known-version')])
def test_unknown_cannot_be_relabelled_as_verified_or_formal(setup,field,value):
    m,_=unknown_metadata(setup);m[field]=value
    with pytest.raises(LiveAdmissionDenied):validate_metadata(m,ROOT,allow_unknown_vllm_version=True)


@pytest.mark.parametrize('field,value',[('weights',{}),('listener_owned_by_process',False),
    ('deployment_ownership_verified',False),('weight_files_predate_process_start',False),
    ('context_window',4096),('gpu_uuid',''),('process_alive_before_after',False),('ca_sha256','')])
def test_unknown_package_version_does_not_relax_core_identity_guards(setup,field,value):
    m,_=unknown_metadata(setup);m[field]=value
    with pytest.raises(LiveAdmissionDenied):validate_metadata(m,ROOT,allow_unknown_vllm_version=True)


def test_full_original_engine_reports_unknown_runtime_but_preserves_model_snapshot(setup,tmp_path,monkeypatch):
    from risk_agent.intervention import live_experiment_launch as launch
    from risk_agent.intervention.live_production_adapter import LiveProductionAdapter
    from risk_agent.intervention.pilot_mock_provider import PublicPilotMockProvider
    from production_adapter_helpers import local_binding
    b=local_binding(tmp_path,setup[0]);pair=(b,setup[1])
    m,audit=unknown_metadata(pair);raw_metadata=canonical_bytes(m)
    audit['stdout_sha256']=hashlib.sha256(raw_metadata).hexdigest()
    raw=make_user_server_evidence(root=ROOT,settings=pair[1],raw_metadata=raw_metadata,ssh_audit=audit)
    b0=b0_receipt(pair);e=b1_envelope(pair,b0,raw)
    # The fake server receipt and Session share one UTC; wall-clock adjustments
    # must not turn an unrelated version-audit regression into stale evidence.
    from risk_agent.intervention import live_pilot_admission
    original_open=live_pilot_admission.open_b1_user_session
    def open_fixed_clock(**kwargs):
        session=original_open(**kwargs)
        session._utc_clock=lambda:datetime.fromisoformat(e.authorization.issued_at)+timedelta(seconds=1)
        return session
    monkeypatch.setattr(live_pilot_admission,'open_b1_user_session',open_fixed_clock)
    def adapter(**kwargs):return LiveProductionAdapter(**kwargs,transport=httpx2.MockTransport(PublicPilotMockProvider()))
    monkeypatch.setattr(launch,'LiveProductionAdapter',adapter)
    out=tmp_path/'engineering';out.mkdir()
    result=launch.execute_b1(root=ROOT,binding=b,settings=pair[1],approval=e.proof,b0_attestation=b0,
        server_attestation=raw,output=out,approval_reference='OFFLINE_B1_FIXTURE',approval_mode='user-confirmed')
    assert len(result['branches'])==3 and result['stop_reason'] is None
    assert result['environment_limitations']==['VLLM_RUNTIME_VERSION_UNKNOWN']
    assert result['research_dataset_eligible'] is False and result['formal_experiment'] is False
    assert result['evidence_role']=='offline_or_admission_failure_not_formal'
    for row in result['branches']:
        assert row['vllm_runtime_version']=='UNKNOWN' and row['vllm_runtime_version_status']=='UNKNOWN'
        assert row['model_version']==b.record['model_version']
        assert row['y']==1 and row['source_unchanged'] and row['client_closed']
    assert not (out/'b2_execution_plan.json').exists()


@pytest.mark.parametrize('matching_certificate',[True,False])
def test_real_peer_pin_path_accepts_positional_only_SSL_API_and_rejects_mismatch(binding,tmp_path,matching_certificate):
    from dataclasses import replace
    from live_gate_helpers import setup_live
    from risk_agent.intervention.live_pilot_admission import run_live_branch
    from risk_agent.intervention.pilot_mock_provider import PublicPilotMockProvider
    provider=PublicPilotMockProvider();holder={};der=b'offline-certificate-DER'
    class TLS:
        def getpeercert(self,der_flag=False,/):
            assert der_flag is True
            holder['adapter']._is_mock=True
            return der
    class Stream:
        def get_extra_info(self,name):
            assert name=='ssl_object'
            return TLS()
    def handler(request):
        response=provider(request)
        response.extensions['network_stream']=Stream()
        # Enter the exact post-response peer-pin code path without creating a
        # real transport or bypassing production session admission in the app.
        holder['adapter']._is_mock=False
        return response
    b,adapter,runner,_=setup_live(tmp_path,binding,handler=handler)
    holder['adapter']=adapter
    adapter.server_evidence=replace(adapter.server_evidence,
        peer_certificate_sha256=hashlib.sha256(der if matching_certificate else b'wrong-cert').hexdigest())
    result=run_live_branch(runner,b,'CONTINUE',adapter)
    assert result['source_unchanged'] and result['client_closed']
    assert result['real_network_requests']==0
    if matching_certificate:
        assert result['status']=='VERIFIED' and result['y']==1
    else:
        assert result['status']=='INFRASTRUCTURE_CENSORING' and result['y'] is None
