"""Replay the D13-B timeout and nested finalizers using only synthetic transports."""
from pathlib import Path

import pytest

from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_epr.integration.recorder import CandidateAuditFailure
from risk_agent_epr.live import c6_remote_proposal, pilot_analysis, preflight, runner
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_meter import RemoteMeterFailure
from risk_agent_epr.live.contracts import C6_REMOTE, D13B, sha
import test_p2_d10c6_remote_r1 as fixtures
from test_p2_d10c6_remote_r1 import ROOT, jobs, no_network  # noqa: F401


def fail(exc):
    raise exc


@pytest.mark.parametrize("relation", ["same", "distinct", "absent", "first"])
def test_nested_phase_preserves_primary_and_all_secondary_errors(relation):
    original = RemoteMeterFailure("timeout")
    outer = CandidateAuditFailure(None if relation == "first" else original)
    inner = CandidateAuditFailure()
    if relation != "absent":
        inner.set_primary(OSError("other") if relation == "distinct" else original, "remote.channel")
    inner.audit_errors.extend([dict(phase="remote.close", message="unconfirmed"),
                               dict(phase="remote.proxy.release", message="release failed")])
    outer.attempt("remote_renderer.close", inner.raise_if_failed)
    outer.attempt("persist:result.json", lambda: fail(OSError("persist failed")))
    assert outer.attempt("after", lambda: 17) == 17
    with pytest.raises(CandidateAuditFailure) as exc:
        outer.raise_if_failed()
    assert exc.value.__cause__ is original and outer.primary["message"] == "timeout"
    assert outer.operations["remote_renderer.close"] == "failed" and outer.operations["after"] == "succeeded"
    errors = outer.audit_errors
    if relation == "distinct":
        assert errors[0]["nested_phase"] == "remote.channel" and errors[0]["phase"] == "remote_renderer.close"
        assert errors[0]["message"] == "other" and inner.primary["phase"] == "remote.channel"
        errors = errors[1:]
    elif relation != "absent":
        assert outer.primary["phase"] == "remote.channel"
    assert [e["message"] for e in errors] == ["unconfirmed", "release failed", "persist failed"]
    assert errors[-1]["artifact"] == "result.json"


@pytest.mark.parametrize("disk_fault", [False, True])
def test_timeout_before_source_completes_finalizers(tmp_path, monkeypatch, jobs, disk_fault):
    # Capture the existing offline parent before its first synthetic preflight.
    captured = {}

    class Ready(Exception):
        pass

    def capture(parent, output, *, fixture, renderer_fixture):
        captured["parent"] = parent
        captured["checks"] = runner.SinglePreflight(parent, output, fixture=fixture,
                                                     renderer_fixture=renderer_fixture)
        raise Ready

    # Withhold the hello, then expire the local wait without sleeping or reconnecting.
    start = fixtures.FakeCPU.popen
    calls = []

    def silent(cpu, *args, **kwargs):
        process = start(cpu, *args, **kwargs)
        process.stdout.queue.get_nowait()
        calls.append(process)
        return process

    monkeypatch.setattr(fixtures.FakeCPU, "popen", silent)
    monkeypatch.setattr(preflight, "SinglePreflight", capture)
    with pytest.raises(Ready):
        fixtures.native_parent(tmp_path, monkeypatch, jobs)
    parent = captured["parent"]
    checks = captured["checks"]
    assert parent.offline
    monkeypatch.setattr(c6_remote_proposal, "open_remote_parent", lambda **kw: parent)
    monkeypatch.setattr(runner, "SinglePreflight", lambda *_: checks)
    monkeypatch.setattr(runner, "SingleTaskRunner", lambda *_: pytest.fail("Source must never start"))
    monkeypatch.setattr(checks, "renderer_remaining", lambda: 0)
    write = runner.engine.write_json

    def persist(path, value):
        if disk_fault and path.name == "renderer_release.json":
            raise OSError("fixture write error")
        return write(path, value)

    monkeypatch.setattr(runner.engine, "write_json", persist)
    with pytest.raises(CandidateAuditFailure) as caught:
        runner.execute_live(root=ROOT, grant_bytes=b"fixture", confirmation_witness=None, protocol=C6_REMOTE)
    assert isinstance(caught.value.__cause__, RemoteMeterFailure)
    assert len(calls) == 1 and calls[0].poll() is not None
    assert parent.failed and parent.task_started is None and not parent.quota.receipt()["claims"]
    folder = parent.output
    assert not (folder/"collection").exists()
    assert read(folder/"final_result.json")["status"] == "BLOCKED"
    accounting = read(folder/"accounting.json")
    assert accounting["synthetic_fixture"] and not accounting["valid"]
    assert accounting["providers"] == [] and accounting["real_qwen_calls"] == 0
    assert "final_result.json" in read(folder/"artifact_manifest.json")
    record = read(folder.parent/(parent.run_id+".finalization_failure.json"))
    assert record["primary_exception"]["message"] == "remote_response_timeout"
    assert record["primary_exception"]["phase"] == "remote.channel"
    assert not record["authorization_reusable"] and not record["research_dataset_eligible"]
    assert record["operations"]["persist:parent_manifest"] == "succeeded"
    phases = [e["phase"] for e in record["secondary_errors"]]
    assert phases == ["remote.close"] + (["persist:renderer_release.json"] if disk_fault else [])
    if not disk_fault:
        release = read(folder/"renderer_release.json")
        assert release["state"] == "FAILED" and not release["closed"] and release["measurements"] == 0


def test_archived_stop_binds_original_prefix_without_fabricated_receipts():
    r = pilot_analysis.review(ROOT, protocol=D13B)
    assert r["status"] == "BLOCKED_OR_IN_PROGRESS"
    assert (r["started"], r["audited"], r["attempted_unaudited"], r["unstarted"]) == (4, 3, 1, 20)
    assert not r["coverage_at_least_five"] and not r["research_dataset_eligible"]
    assert r["overall"]["comparisons"]["EPR_vs_CONTINUE"]["rescue_rate"] is None


def test_archived_stop_rejects_added_receipt(tmp_path: Path):
    summary = ROOT/pilot_analysis.AUDITS/"p2_d13b_stopped_20261215_results.json"
    assert sha(summary) == pilot_analysis.D13B_STOP_SHA
    (tmp_path/"renderer_release.json").write_text("{}")
    with pytest.raises(LiveAdmissionDenied, match="pilot_d13b_stopped_tree"):
        pilot_analysis._check_d13b_tree(tmp_path, summary)
