"""D18 archive regression and failure modes without changing original files."""
from pathlib import Path
import os

import pytest

from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied
from risk_agent_epr.live import historical_replay as history
from risk_agent_epr.live.c6_offline import read
from risk_agent_epr.live.c6_remote_proposal import validate_remote_manifest
from risk_agent_epr.live.contracts import D18
from risk_agent_epr.live.historical_source import EvidenceRoot, read_only
from risk_agent_epr.live.pilot_analysis import review

ROOT = Path(__file__).resolve().parents[1]


def test_original_replay():
    binding, manifest, expected = history.archive(ROOT)
    result = review(ROOT, protocol=D18)
    assert result == expected and result["audited"] == 24
    assert result["execution_head"] == binding["private_commits"][1]
    assert len(manifest["dependencies"]) == 637
    assert sum(row["eligible"] for row in result["rows"]) == 20
    assert all(not row["labels"] or set(row["labels"]) == {"EPR", "CONTINUE", "REPLAN"} for row in result["rows"])


def test_current_live_still_rejects_historical_dependencies():
    with pytest.raises(LiveAdmissionDenied, match="remote_manifest_not_exact"):
        validate_remote_manifest(ROOT, read(ROOT / D18.manifest), protocol=D18)


def test_wrong_root(tmp_path):
    with pytest.raises(LiveAdmissionDenied, match="original_root"):
        history.review_d18(tmp_path)


@pytest.mark.parametrize("tail", [
    "manifest_v1.json", "acceptance_v1.json", "freeze.json", "scope.json", "report.json",
    "closed.json", "official.json", "verified.json", "sealed.json", "evidence_rows.json",
    "verify.py", "slots.py", "evidence_rows.py", "p2_d18_public_registration.json",
    "p2_d18_inputs_20261216.json", "p2_d18_evidence_20261216.json", "p2_d18_pilot.md",
    "p2_d18_live_20261216_results.json", "p2_d18_comparable_slots_20261216.json",
    "p2_d18_test_results.json", "p2_d18_main_test_receipt.json", "p2_d18_provider_test_receipt.json",
    "p2_d18_engineering_review.json", "p2_d19_d18_history_binding.json", "test_receipt.json",
])
def test_tamper_refused(monkeypatch, tail):
    original = history.sha
    monkeypatch.setattr(history, "sha", lambda p: "0"*64 if p.name == tail else original(p))
    with pytest.raises(LiveAdmissionDenied, match="historical_hash"):
        history.archive(ROOT)


@pytest.mark.parametrize("directory", ["src", "scripts", "tests", "configs", "schemas"])
def test_new_files_excluded_only_in_frozen_reader(tmp_path, directory):
    live, frozen = tmp_path/"live", tmp_path/"archive"
    for root, filename in ((live, "new.py"), (frozen, "old.py")):
        (root/directory).mkdir(parents=True)
        (root/directory/filename).write_text(filename)
    reader = EvidenceRoot(live, frozen)
    assert [str(p.relative_to(reader)) for p in reader.glob(directory+"/*.py")] == [directory+"/old.py"]
    assert (reader/directory/"old.py").read_text() == "old.py"
    assert reader/"runs" == live/"runs"


@pytest.mark.parametrize("event,args", [
    ("open", ("file", "w", os.O_WRONLY)), ("open", ("file", "a", os.O_APPEND)),
    ("sqlite3.connect", ("db",)), ("socket.connect", ()), ("os.system", ()),
    ("subprocess.Popen", ("ssh", ["ssh", "dummy"])),
    ("subprocess.Popen", ("git", ["git", "fetch"])), ("os.rename", ()), ("os.remove", ()),
])
def test_worker_guard(event, args):
    with pytest.raises(PermissionError):
        read_only(event, args)


def test_escape_and_links(tmp_path):
    (tmp_path/"link").symlink_to(tmp_path/"file")
    for p in ("link", "../file", "/file"):
        with pytest.raises(ValueError):
            history.checked(tmp_path, p, "0"*64)
