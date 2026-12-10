import hashlib
import json
from pathlib import Path

import pytest
from risk_agent_epr.integration.c4_replay import historical_inputs, verify_inventory, measure_options, RUN
from risk_agent_epr.integration.context_budget import ContextBlocked, ContextMeter, fixture_meter, load_pinned_meter
from risk_agent_epr.models import digest
from test_p2_d10c5_response_replay import FIXTURE


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def inputs():
    return historical_inputs(ROOT)


def test_original_provenance_and_decision_evidence(inputs):
    before = verify_inventory(ROOT / RUN)
    assert before["files"] == 125 and before["manifests"] == 7
    compact = inputs.compact
    assert [o["obligation_id"] for o in compact["obligations"]] == ["O001", "O002", "O003", "O004"]
    assert all(o["status"] == "UNRESOLVED" and o["supporting_evidence_ids"] == [] for o in compact["obligations"])
    evidence, = compact["evidence"]["current"]
    event, = compact["operations"]
    assert event["source_hash"] == evidence["source_hash"] and evidence["status"] == "ERROR_ONLY"
    assert event["tool"] == "read_csv" and event["error"] and event["result"] is None
    assert event["arguments"] == {"path":"data/a.csv"} and "503" in compact["visible_errors"][0]
    assert compact["source_prefix_hash"] == "b0c76b3a13b2200bc2b9853fe865afe885d1e2679ed248cbf41af69f0fcb78cb"
    assert inputs.legacy["tools"] == inputs.option_a["tools"] == inputs.option_b["tools"]
    assert len(inputs.option_b["tools"]) == 7 and len(inputs.option_b["messages"]) == 2
    assert compact["public_task"]["prompt"] in json.dumps(inputs.option_b["messages"])
    assert len(inputs.calibration) == 12
    assert verify_inventory(ROOT / RUN) == before


def test_fixture_is_linked_to_actual_sdk_response_and_original_exception():
    epr = ROOT / RUN / "collection/EPR"
    def read(name):
        return json.loads((epr / name).read_text())
    provider = read("provider_audit/provider_response_audit.jsonl")
    parsing = read("provider_audit/parsing_outcome_audit.jsonl")
    fixture = json.loads(FIXTURE.read_text())
    assert provider["audit_request_id"] == parsing["audit_request_id"]
    assert digest(provider["raw_response_snapshot"]) == provider["raw_response_sha256"] == fixture["source_sha256"]
    assert fixture["response"]["choices"][0]["message"]["content"] == provider["raw_response_snapshot"]["choices"][0]["message"]["content"]
    assert parsing["parsing_error"] == fixture["historical_parse_error"]
    assert read("result.json")["exception_chain"][0]["type"] == "TypeError"
    assert fixture["run_id"] == Path(RUN).name
    from openai.types.chat import ChatCompletion
    from smolagents.models import ChatMessage
    from risk_agent_epr.integration.planner import parse_response
    sdk = ChatCompletion.model_validate(provider["raw_response_snapshot"])
    assert digest(sdk.model_dump(mode="json")) == fixture["source_sha256"]
    message = ChatMessage(role="assistant", content=sdk.choices[0].message.content, raw=sdk)
    with pytest.raises(ValueError, match=fixture["historical_parse_error"]):
        parse_response(message)
    with pytest.raises(TypeError, match="ChatCompletion is not JSON serializable"):
        digest(message.dict())


def test_budget_boundaries_and_component_attribution(inputs):
    assert ContextMeter("fixture", lambda _:6656).inspect(inputs.option_b)["prompt_tokens"] == 6656
    with pytest.raises(ContextBlocked) as blocked:
        ContextMeter("fixture", lambda _:6657).inspect(inputs.option_b)
    assert blocked.value.receipt["prompt_tokens"] == 6657
    with pytest.raises(ContextBlocked) as missing:
        ContextMeter("missing", None).inspect(inputs.option_b)
    assert missing.value.receipt["prompt_tokens"] is None
    synthetic = measure_options(inputs, fixture_meter())
    assert synthetic["identity"] == "SYNTHETIC_FIXTURE_TOKENIZER"
    for variant, deltas in synthetic["component_tokens"].items():
        assert sum(deltas.values()) == synthetic[variant]
        assert all(deltas[k] > 0 for k in ("original_six_tools","candidate_tool","template_and_empty_user"))
    assert measure_options(inputs, ContextMeter("missing",None))["component_tokens"] is None


def test_tokenizer_hash_checked_before_loading_or_rendering(tmp_path):
    files = {}
    for name in ("tokenizer.json", "chat_template.jinja", "tokenizer_config.json"):
        (tmp_path / name).write_bytes(b"{}")
        files[name] = hashlib.sha256(b"{}").hexdigest()
    files["tokenizer.json"] = "0"*64
    with pytest.raises(ValueError, match="tokenizer_hash_mismatch"):
        load_pinned_meter(tmp_path, {"files":files}, [])


def test_partial_values_lineage_and_model_notes_remain_visible():
    from risk_agent_epr.fixtures import fixture_suite, materialize
    from risk_agent_epr.integration.context import compact_projection
    from risk_agent_epr.ledger import ObligationLedger
    fixture = next(f for f in fixture_suite() if len(f.events) > 1)
    ledger = materialize(fixture)
    snapshot = list(ObligationLedger(ledger.view).update(ledger))
    body = dict(public_view=ledger.view.summary(), public_task={"prompt":ledger.view.public_goal},
        evidence=ledger.export(), obligations=snapshot, budget={"remaining":{}},
        visible_errors=["prior public error"], source_prefix_hash="source")
    messages = [{"role":"assistant","content":"partial, unverified model note"}]
    compact = compact_projection(body, ledger, messages)
    assert compact["prior_assistant_notes"] == [dict(source_message=0, content=messages[0]["content"])]
    assert compact["obligations"] == snapshot and compact["evidence"]["current"] == ledger.export()["current"]
    assert [o["result"] for o in compact["operations"]] == [e.result for e in ledger.events]
