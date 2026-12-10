import copy
import json
from pathlib import Path

from openai.types.chat import ChatCompletion
import pytest
from smolagents.models import ChatMessage

from risk_agent.monitoring.provider_response_audit import ProviderResponseAudit, ProviderAuditContext
from risk_agent_epr.integration.planner import read_candidate
from risk_agent_epr.integration.recorder import ResultRecorder, CandidateAuditFailure, CandidateFailure
from risk_agent_epr.models import digest

FIXTURE = Path(__file__).parent / "fixtures/p2_d10c5/truncated_response.json"


class ParserAudit:
    def __init__(self, directory):
        self.audit = ProviderResponseAudit(directory)

    def bind(self, raw):
        sdk = ChatCompletion.model_validate(raw)
        native = sdk.choices[0].message
        message = ChatMessage(role=native.role, content=native.content, tool_calls=native.tool_calls, raw=sdk)
        self.audit.record_response(context=ProviderAuditContext("fixture", "replay", 1, "worker-0", raw["model"],
            "replay", "offline://fixture", "candidate"), audit_request_id="fixture",
            input_hash="0"*64, generation_config_hash="0"*64, message=message,
            request_started_at="offline", latency_seconds=0)
        return message

    def record_parsing_outcome(self, message, **kwargs):
        self.audit.record_parsing_outcome(message=message, **kwargs)


@pytest.mark.parametrize("finish,calls,expected", [
    ("length", None, "TRUNCATED_OUTPUT"), ("length", "{}", "TRUNCATED_OUTPUT"),
    ("length", "{", "TRUNCATED_OUTPUT"), ("stop", None, "INVALID_CANDIDATE_RESPONSE"),
    ("stop", [], "INVALID_CANDIDATE_RESPONSE"), ("tool_calls", "{", "CANDIDATE_PARSE_FAILURE"),
    ("tool_calls", "{}", "INVALID_CANDIDATE_RESPONSE"),
    ("tool_calls", '{"candidate":{}}', "CANDIDATE_PARSE_FAILURE")])
def test_sdk_response_stops_before_validation(tmp_path, finish, calls, expected):
    fixture = json.loads(FIXTURE.read_text())
    raw = copy.deepcopy(fixture["response"])
    assert fixture["evidence_role"] == "REAL_RESPONSE_REPLAY_FIXTURE"
    assert fixture["derived_response_sha256"] == digest(raw)
    choice = raw["choices"][0]
    choice["finish_reason"] = finish
    choice["message"]["tool_calls"] = ([dict(id="fixture-call", type="function",
        function=dict(name="epr_candidate_plan", arguments=calls))] if isinstance(calls, str) else calls)
    parser = ParserAudit(tmp_path / "provider")
    msg = parser.bind(raw)
    recorder = ResultRecorder(tmp_path)
    with pytest.raises(CandidateFailure) as err:
        read_candidate(msg, parser, recorder)
    assert err.value.status == expected
    failure, = recorder.rows
    metadata = failure["value"]["response"]
    assert failure["kind"] == "candidate_parse_failed" and metadata["finish_reason"] == finish
    assert [metadata[k] for k in ("prompt_tokens","completion_tokens","total_tokens")] == [7232,960,8192]
    provider = json.loads(parser.audit.response_path.read_text())
    assert metadata["raw_response_sha256"] == digest(provider["raw_response_snapshot"])
    assert metadata["audit_request_id"] == json.loads(parser.audit.parsing_path.read_text())["audit_request_id"]


@pytest.mark.parametrize("fail_provider,fail_recorder", [(False,True), (True,False), (True,True)])
def test_primary_survives_both_audit_outlets(tmp_path, monkeypatch, fail_provider, fail_recorder):
    parser = ParserAudit(tmp_path / "provider")
    msg = parser.bind(json.loads(FIXTURE.read_text())["response"])
    # A transport helper is outside the audit contract and cannot mask truncation.
    msg.raw = object()
    recorder = ResultRecorder(tmp_path)
    def fail(*args, **kwargs):
        raise OSError("authorization=secret-test-value")
    if fail_provider:
        monkeypatch.setattr(parser, "record_parsing_outcome", fail)
    if fail_recorder:
        monkeypatch.setattr(recorder, "append", fail)
    with pytest.raises(CandidateAuditFailure) as err:
        read_candidate(msg, parser, recorder)
    assert err.value.__cause__.status == "TRUNCATED_OUTPUT"
    assert err.value.primary["message"] == "provider_finish_reason_length"
    assert len(err.value.audit_errors) == fail_recorder + fail_provider
    assert "secret-test-value" not in json.dumps(err.value.audit_errors)
    assert bool(recorder.rows) == (not fail_recorder)


def test_real_recorder_hash_failure_preserves_truncation(tmp_path, monkeypatch):
    import risk_agent_epr.integration.recorder as module
    parser = ParserAudit(tmp_path / "provider")
    msg = parser.bind(json.loads(FIXTURE.read_text())["response"])
    def reject(value):
        raise TypeError("auxiliary SDK object")
    monkeypatch.setattr(module, "digest", reject)
    with pytest.raises(CandidateAuditFailure) as err:
        read_candidate(msg, parser, ResultRecorder(tmp_path))
    assert err.value.primary["message"] == "provider_finish_reason_length"
    assert err.value.audit_errors[0]["cause_type"] == "TypeError"
    assert json.loads(parser.audit.parsing_path.read_text())["parsing_status"] == "failed"


def test_result_write_failure_keeps_primary_even_after_cleanup(tmp_path, monkeypatch):
    from risk_agent_epr.integration import branch
    from risk_agent_epr.integration.fixtures import epr_client
    # Build a synthetic local checkpoint. No SDK transport is used in this test.
    from risk_agent_epr.integration.harness import capture_fake_source
    from risk_agent_epr.integration.fixtures import fixture_task, ordinary_client
    root = Path(__file__).resolve().parents[1]
    task, contract = fixture_task(root)
    cp = capture_fake_source(root=root, directory=tmp_path/"source", task=task, contract=contract,
                             client=ordinary_client(task.prompt, initial_read=True))
    client = epr_client()
    def primary(*args, **kwargs):
        raise CandidateFailure("TRUNCATED_OUTPUT", "original_response_failure")
    monkeypatch.setattr(branch.PlanGenerator, "generate", primary)
    write = branch.write_json
    def fail_result(path, value):
        if path.name == "result.json":
            raise OSError("fixture disk full")
        write(path, value)
    monkeypatch.setattr(branch, "write_json", fail_result)
    with pytest.raises(CandidateAuditFailure) as err:
        branch.run_epr(root=root, directory=tmp_path/"branch", checkpoint=cp, contract=contract, client=client)
    assert err.value.__cause__.status == "TRUNCATED_OUTPUT" and client.client.closed
    assert err.value.audit_errors[0]["artifact"] == "result.json"
