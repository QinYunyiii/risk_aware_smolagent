import json
import hashlib
from pathlib import Path

import httpx2
import pytest

from risk_agent_epr.integration.budget import BranchBudget
from risk_agent_epr.integration.context_budget import ContextMeter
from risk_agent_epr.integration.outcomes import summarize
from risk_agent_epr.integration.recorder import ResultRecorder
from risk_agent_epr.live.runner import SingleTaskRunner
from risk_agent_epr.live.provider import SingleTaskProvider
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from test_p2_d10c4_admission import SDKFixture, ready, offline
from test_p2_d10c5_response_replay import FIXTURE


class ReplaySDK(SDKFixture):
    def __call__(self, phase):
        if phase != "EPR":
            return super().__call__(phase)
        def reply(request):
            self.calls.append((phase, json.loads(request.content)))
            return httpx2.Response(200, json=json.loads(FIXTURE.read_text())["response"])
        return httpx2.MockTransport(reply)


@pytest.mark.parametrize("scenario", ["valid", "reject", "truncated", "over_budget",
                                     "audit_failure", "cleanup_failure", "count_failure"])
def test_source_checkpoint_three_phase_gate(tmp_path, monkeypatch, scenario):
    parent, _ = ready(tmp_path)
    sdk = (ReplaySDK(parent) if scenario in ("truncated", "audit_failure", "count_failure", "cleanup_failure")
           else SDKFixture(parent, mutation="reject_plan" if scenario == "reject" else None))
    runner = SingleTaskRunner(parent, fixture_provider=sdk)
    if scenario == "over_budget":
        monkeypatch.setattr(runner, "context_meter", lambda: ContextMeter("SYNTHETIC_OVER_BUDGET", lambda _: 6657))
    if scenario == "audit_failure":
        append = ResultRecorder.append
        def broken(self, kind, value):
            if kind == "candidate_parse_failed":
                raise OSError("synthetic disk failure")
            append(self, kind, value)
        monkeypatch.setattr(ResultRecorder, "append", broken)
    if scenario == "count_failure":
        monkeypatch.setattr(BranchBudget, "record_step", lambda *args: None)
    if scenario == "cleanup_failure":
        acquire = SingleTaskProvider.acquire
        def faulty_lease(self):
            lease = acquire(self)
            if self.phase == "EPR":
                close = lease.model.client.close
                def broken_close():
                    close()
                    raise OSError("fixture close failed after releasing pool")
                monkeypatch.setattr(lease.model.client, "close", broken_close)
            return lease
        monkeypatch.setattr(SingleTaskProvider, "acquire", faulty_lease)
    fatal = scenario in ("audit_failure", "cleanup_failure", "count_failure")
    if fatal:
        with pytest.raises(LiveAdmissionDenied):
            runner.run()
        assert parent.failed and not any(p == "REPLAN" for p, _ in sdk.calls)
    else:
        result = runner.run()
        assert [r["action"] for r in result["branches"]] == ["CONTINUE","EPR","REPLAN"]
        assert parent.closed and not parent.failed and result["execution_completed"]
        assert result["pairing_valid"] == (scenario == "valid")
        assert result["status"] == ("PAIRED_SINGLE_TASK_COMPLETE" if scenario == "valid" else "BLOCKED")
        assert result["research_dataset_eligible"] is False
        assert result["paired_analysis"]["REPLAN"]["binary_pair_count"] == 1
        if scenario != "valid":
            assert result["paired_analysis"]["EPR"] == dict(binary_pair_count=0, rescue=None, harm=None)
    epr = json.loads((runner.directory / "EPR/result.json").read_text())
    assert epr["initial_hashes"] == parent.pair["six_hashes"] and epr["source_unchanged"]
    assert sum(p == "source" for p, _ in sdk.calls) == 1
    assert epr["correction_requests"] == 0 and not epr["fallback_used"]
    assert epr["candidate_requests"] == (0 if scenario == "over_budget" else 1)
    assert epr["final_answer_requests"] == int(scenario == "valid")
    assert epr["y"] == (1 if scenario == "valid" else None)
    assert epr["tool_attempts"] == (5 if scenario == "valid" else 0)
    if scenario == "valid":
        assert result["all_verifier_checks_passed"] and epr["verifier"]["passed"]
    else:
        assert not epr.get("verifier")
    if not fatal:
        receipt = next(r for r in parent.receipts if r["phase"] == "EPR")
        actual = sum(p == "EPR" for p, _ in sdk.calls) + epr["tool_attempts"]
        assert epr["budget"]["branch_cost"]["agent_steps"] == receipt["cost"]["agent_steps"] == actual
        assert actual <= 7 and len(parent.receipts) == 4
    if scenario == "reject":
        assert epr["status"] == epr["validator"]["decision"] == "REJECT"
    if scenario == "truncated":
        assert epr["status"] == "TRUNCATED_OUTPUT" and "validator" not in epr
        assert receipt["cost"]["joint_tokens"] == 8192
    if scenario == "over_budget":
        assert epr["status"] == "BLOCKED_CONTEXT_BUDGET" and "validator" not in epr
        assert epr["context_budget"]["prompt_tokens"] == 6657
    if scenario == "audit_failure":
        assert epr["failure_category"] == "AUDIT_PERSISTENCE_FAILURE"
        assert epr["primary_exception"]["message"] == "provider_finish_reason_length"
    if scenario == "count_failure":
        assert epr["accounting_error"] and not epr["budget"]["steps_verified"]
    if scenario == "cleanup_failure":
        assert epr["resource_release"]["cleanup_errors"]
    assert all(c.is_closed for a in runner.clients for c in a.http_clients)
    transport = {adapter.phase: adapter.wire_records for adapter in runner.clients}
    (tmp_path / "c5_transport.json").write_text(json.dumps(transport, sort_keys=True))
    artifacts = {"transport": tmp_path / "c5_transport.json", "epr": runner.directory / "EPR/result.json",
        "requests": runner.directory / "EPR/model_requests.json",
        "provider": runner.directory / "EPR/provider_audit/provider_response_audit.jsonl",
        "parsing": runner.directory / "EPR/provider_audit/parsing_outcome_audit.jsonl",
        "state": runner.directory / "EPR/final_agent_state.json",
        "runtime": runner.directory / "EPR/final_runtime.json",
        "context": runner.directory / "EPR/epr_audit.jsonl",
        "checkpoint_binding": parent.output / "checkpoint_binding.json",
        "quota": parent.output / "task_quota.json",
        "CONTINUE_RESULT": runner.directory / "CONTINUE_result.json",
        "REPLAN_RESULT": runner.directory / "REPLAN_result.json"}
    artifacts.update({phase: parent.output / (phase+"_receipt.json") for phase in ("source", "CONTINUE", "EPR", "REPLAN")})
    available = {name: dict(path=path.relative_to(tmp_path).as_posix(), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
                 for name, path in artifacts.items() if path.is_file()}
    evidence = dict(artifacts=available, scenario=scenario, branch_status=epr["status"], failure_category=epr.get("failure_category"),
        generation_failure=epr.get("generation_failure"), label=epr["y"], source_count=len(transport["source"]),
        candidate_requests=epr["candidate_requests"], final_requests=epr["final_answer_requests"],
        native_steps=epr["budget"]["branch_cost"]["agent_steps"],
        parent_steps=None if fatal else receipt["cost"]["agent_steps"], tool_attempts=epr["tool_attempts"],
        sdk_fixture_sends=sum(p == "EPR" for p, _ in sdk.calls), gate="BLOCKED" if fatal else result["status"],
        replan_executed=any(p == "REPLAN" for p, _ in sdk.calls),
        pairing_valid=False if fatal else result["pairing_valid"],
        paired_analysis=None if fatal else result["paired_analysis"], steps_verified=epr["budget"]["steps_verified"])
    (tmp_path / "c5_scenario.json").write_text(json.dumps(evidence, sort_keys=True))



def test_verified_binary_failure_is_in_denominator():
    rows = [dict(action=a, y=v, outcome=dict(verifier_passed=bool(v), y_continue=v, outcome_status="verified_failure", verifier_checks={"result":bool(v)}))
            for a, v in (("CONTINUE",0), ("REPLAN",0))]
    rows.append(dict(action="EPR", status="VERIFIED", y=1, verifier=dict(passed=True, checks={"result":True})))
    result = summarize(rows, integrity=True)
    assert result["pairing_valid"] and not result["all_verifier_checks_passed"]
    assert result["paired_analysis"]["EPR"] == dict(binary_pair_count=1, rescue=1, harm=0)
    rows[0].update(y=1, outcome=dict(verifier_passed=True, y_continue=1, outcome_status="verified_success", verifier_checks={"result":True}))
    assert summarize(rows, integrity=True)["paired_analysis"]["REPLAN"]["harm"] == 1


def test_oversized_execution_observations_block_only_final_request(tmp_path, monkeypatch):
    parent, _ = ready(tmp_path)
    sdk = SDKFixture(parent)
    runner = SingleTaskRunner(parent, fixture_provider=sdk)
    def count(wire):
        return 6657 if wire["tool_choice"]["function"]["name"] == "final_answer" else 100
    monkeypatch.setattr(runner, "context_meter", lambda: ContextMeter("SYNTHETIC_FINAL_LIMIT", count))
    result = runner.run()
    epr = result["branches"][1]
    assert epr["status"] == "BLOCKED_CONTEXT_BUDGET" and epr["y"] is None
    assert epr["final_answer_requests"] == 0 and epr["model_requests"] == 1
    assert epr["tool_attempts"] == 5 and epr["cost"]["agent_steps"] == 6
    assert result["execution_completed"] and not result["pairing_valid"]


def test_changed_render_after_admission_never_reaches_fixture_transport(tmp_path, monkeypatch):
    parent, _ = ready(tmp_path)
    sdk = SDKFixture(parent)
    send = SingleTaskProvider._send
    def changed(self, request, backend):
        if self.phase == "EPR":
            body = json.loads(request.content)
            body["messages"][0]["content"] = "unbound replacement"
            request = httpx2.Request(request.method, request.url, headers=request.headers, json=body)
        return send(self, request, backend)
    monkeypatch.setattr(SingleTaskProvider, "_send", changed)
    with pytest.raises(LiveAdmissionDenied):
        SingleTaskRunner(parent, fixture_provider=sdk).run()
    assert parent.failed and all(phase != "EPR" for phase, _ in sdk.calls)
