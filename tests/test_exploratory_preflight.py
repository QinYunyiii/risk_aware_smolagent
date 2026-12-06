"""Local MockTransport coverage of the new-cohort GET and admission seal."""
from dataclasses import replace
from datetime import datetime,timezone
import hashlib
import json
from types import SimpleNamespace

import httpx2
import pytest

import risk_agent.collection.exploratory_preflight as module
from risk_agent.collection.exploratory_preflight import ExpansionPreflight
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from test_exploratory_trajectory import setup,offline,proof


@pytest.mark.parametrize('model_ok,peer_ok',[(True,True),(False,True),(True,False)])
def test_get_is_one_strict_mock_request_and_always_released(tmp_path,monkeypatch,model_ok,peer_ok):
    c,b,_=setup(tmp_path)
    binding=b.bindings[0]
    e=proof(b.settings,binding,900)['evidence']
    e=replace(e,peer_certificate_sha256=hashlib.sha256(b'fixture-peer').hexdigest())
    class SSL:
        def getpeercert(self,flag):return b'fixture-peer' if peer_ok else b'wrong-peer'
    class Stream:
        def get_extra_info(self,name):return SSL()
    calls=[]
    def handle(request):
        calls.append(request)
        return httpx2.Response(200,json={'data':[{'id':b.settings.model_id if model_ok else 'wrong-model'}]},
            extensions={'network_stream':Stream()})
    monkeypatch.setattr(module.httpx2,'HTTPTransport',lambda **kw:httpx2.MockTransport(handle))
    monkeypatch.setattr(module,'decode_user_server_evidence',lambda raw:e)
    p=object.__new__(ExpansionPreflight)
    p.batch,p.settings=b,b.settings
    p.cache={'worker-0':{'server_evidence':b'fixture'}}
    out=tmp_path/'get';out.mkdir()
    p._next=lambda kind,worker:out
    if model_ok and peer_ok:
        result=p._get('worker-0')
        assert result['b0']['TLS_verified'] and result['b0']['client_closed']
    else:
        with pytest.raises(LiveAdmissionDenied):p._get('worker-0')
    receipt=json.loads((out/'b0.json').read_text())
    assert receipt['models_get_count']==len(calls)==1 and receipt['client_closed']
    assert calls[0].method=='GET' and calls[0].url.path=='/v1/models'
    assert receipt['model_generations']==0 and (out/'artifact_manifest.json').exists()


def test_fixture_batch_cannot_be_promoted_to_live(tmp_path):
    c,b,_=setup(tmp_path)
    b.offline=False
    with pytest.raises(LiveAdmissionDenied,match='scope_modified'):b.check()
    assert b.failed
