import json
from pathlib import Path

import pytest

from risk_agent.benchmark import TaskEnvironment
from risk_agent.checkpoint import CheckpointManager
from risk_agent.intervention.model_backed_runner import ModelBackedInterventionRunner
from risk_agent.intervention.model_backed_schema import Action, OfflineExecutionConfig
from risk_agent.intervention.offline_provider import OfflineScriptedModel
from model_backed_helpers import ROOT, source, finish, doc


def test_three_independent_restores_and_source_immutability(tmp_path):
    cp, case = source(tmp_path)
    runner = ModelBackedInterventionRunner(root=ROOT, output_directory=tmp_path/"runner")
    def mutate_only_live_branch(messages, **kwargs):
        import sqlite3
        databases = list(runner.directory.glob("*/workspace/*/state/api.sqlite3"))
        assert len(databases) == 1
        with sqlite3.connect(databases[0]) as db:
            db.execute("INSERT INTO orders VALUES ('branch-only', 'pending', 1)")
        return finish(case)
    first = runner.run_checkpoint(cp, Action.CONTINUE, OfflineScriptedModel([mutate_only_live_branch]), OfflineExecutionConfig())
    assert first["y"] == 0  # Verifier detects this branch's unauthorized mutation.
    results = [first] + [runner.run_checkpoint(cp, action, OfflineScriptedModel([finish(case)]), OfflineExecutionConfig())
                        for action in (Action.RETRY, Action.REPLAN)]
    assert len({r["sqlite_inode"] for r in results}) == 3
    assert len({r["workspace"] for r in results}) == 3
    assert all(r["six_hashes_match"] and r["source_unchanged"] for r in results)
    assert results[0]["initial_hashes"] == results[1]["initial_hashes"] == results[2]["initial_hashes"]
    assert results[0]["initial_budget"] == results[1]["initial_budget"] == results[2]["initial_budget"]
    assert len({id(v) for v in runner.retained}) == len(runner.retained)
    assert len({id(c.client) for c in runner.clients}) == 3
    assert all(c.client.closed for c in runner.clients)
    # The live mutation above affected neither Source nor the next independent restore.
    next_result = runner.run_checkpoint(cp, Action.CONTINUE, OfflineScriptedModel([finish(case)]), OfflineExecutionConfig())
    assert next_result["y"] == 1 and next_result["initial_hashes"] == results[0]["initial_hashes"]
    for result in results:
        directory = Path(result["directory"])
        manifest = json.loads((directory/"artifact_manifest.json").read_text())
        from risk_agent.collection.day5_gate import sha256_file
        assert all(sha256_file(directory/name) == record["sha256"] for name,record in manifest.items())


def test_model_client_reuse_rejected(tmp_path):
    cp, case = source(tmp_path)
    runner = ModelBackedInterventionRunner(root=ROOT, output_directory=tmp_path/"runner")
    client = OfflineScriptedModel([finish(case)])
    runner.run_checkpoint(cp, Action.CONTINUE, client, OfflineExecutionConfig())
    with pytest.raises(ValueError, match="shared_or_already_closed"):
        runner.run_checkpoint(cp, Action.REPLAN, client, OfflineExecutionConfig())


def test_injected_shared_runtime_is_rejected_before_model(tmp_path, monkeypatch):
    cp, case = source(tmp_path)
    runner = ModelBackedInterventionRunner(root=ROOT, output_directory=tmp_path/"runner")
    first = runner.run_checkpoint(cp, Action.CONTINUE, OfflineScriptedModel([finish(case)]), OfflineExecutionConfig())
    original = CheckpointManager.restore_v2
    from dataclasses import replace
    def shared(self, **kwargs):
        restored = original(self, **kwargs)
        return replace(restored, runtime_state=runner.retained[0])
    monkeypatch.setattr(CheckpointManager, "restore_v2", shared)
    client = OfflineScriptedModel([finish(case)])
    result = runner.run_checkpoint(cp, Action.REPLAN, client, OfflineExecutionConfig())
    assert result["status"] == "INFRASTRUCTURE_CENSORING" and result["y"] is None, result
    assert "shared_mutable_runtime" in result["reason"] and not client.received
