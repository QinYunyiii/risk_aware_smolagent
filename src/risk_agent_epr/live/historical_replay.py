"""Read-only D18 archive verifier. No current admission, enrollment or live callbacks."""
from __future__ import annotations

from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from risk_agent_epr.integration.identity_observation import checked_path
from .c6_offline import read
from .c6_remote_protocol import digest
from .contracts import D18, require, sha

BINDING = "docs/phase2/audits/p2_d19_d18_history_binding.json"
BINDING_HASH = "eef2e6d30bc23c1f49e4f25bb64b05ea6e4124509f0033e598c985c0ceaf650e"
AUDITS = "docs/phase2/audits/p2_d18_"


def checked(root: Path, name: str, expected: str) -> Path:
    path = checked_path(root, name)
    require(path.is_file() and sha(path) == expected, "historical_hash:" + name)
    return path


def git(root: Path, *args: str, data: bytes | None = None) -> bytes:
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=root, input=data)


def tree(root: Path, commit: str) -> dict[str, str]:
    entries = {}
    for entry in git(root, "ls-tree", "-rz", commit).split(b"\0")[:-1]:
        header, name = entry.decode().split("\t", 1)
        mode, kind, oid = header.split()
        require(kind == "blob" and mode in ("100644", "100755") and name not in entries,
                "historical_git_type")
        entries[name] = oid
    return entries


def snapshot(root: Path, target: Path, binding: dict, dependencies: dict) -> None:
    """Read the complete frozen tree, including files absent from the manifest."""
    freeze, execution, report = binding["private_commits"]
    public = binding["public_commits"]
    for chain in (binding["private_commits"], public):
        for older, newer in zip(chain, chain[1:]):
            git(root, "merge-base", "--is-ancestor", older, newer)
    frozen = tree(root, freeze)
    for commit in (execution, public[0], public[1]):
        other = tree(root, commit)
        require(all(frozen[p] == other[p] for p in dependencies), "historical_execution_blob")
        for area in ("src/", "tests/", "scripts/", "schemas/", "configs/"):
            require({p for p in frozen if p.startswith(area)} == {p for p in other if p.startswith(area)},
                    "historical_tree_membership")
    for path, expected in binding["public_files"].items():
        for commit in (report, public[2]):
            require(sha256(git(root, "show", commit + ":" + path)).hexdigest() == expected,
                    "historical_published_blob")
    stream = io.BytesIO(git(root, "cat-file", "--batch", data="".join(x+"\n" for x in frozen.values()).encode()))
    for name, expected_oid in frozen.items():
        oid, kind, length = stream.readline().decode().split()
        raw = stream.read(int(length))
        require(oid == expected_oid and kind == "blob" and stream.read(1) == b"\n", "historical_git_blob")
        if name in dependencies:
            require(sha256(raw).hexdigest() == dependencies[name], "historical_frozen_dependency")
        path = checked_path(target, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as file:
            file.write(raw)
        path.chmod(0o400)
    require(not stream.read(), "historical_git_trailing_bytes")


def archive(root: Path) -> tuple[dict, dict, dict]:
    binding = read(checked(root, BINDING, BINDING_HASH))
    for path, expected in binding["public_files"].items():
        checked(root, path, expected)
    registration = read(root / (AUDITS + "public_registration.json"))
    tests = read(root / (AUDITS + "test_results.json"))
    slots = read(root / (AUDITS + "comparable_slots_20261216.json"))
    evidence = read(root / (AUDITS + "evidence_20261216.json"))
    published = read(root / (AUDITS + "live_20261216_results.json"))
    manifest = read(checked(root, D18.manifest, registration["manifest_sha256"]))
    acceptance = read(checked(root, D18.acceptance, registration["acceptance_sha256"]))
    proof = acceptance["offline_evidence"]
    freeze = read(checked(root, proof["freeze"], registration["freeze_sha256"]))
    require(manifest["dependencies"] == freeze["code_hashes"] and len(manifest["dependencies"]) == 637
            and digest(manifest["dependencies"]) == registration["dependencies_sha256"]
            and proof["validation_hash"] == binding["validation_hash"]
            and manifest["code_freeze_commit"] == binding["private_commits"][0]
            and manifest["batch_id"] == binding["batch_id"] == registration["batch_id"], "historical_binding")
    for name, expected in manifest["private_evidence_dependencies"].items():
        checked(root, name, expected)
    for name, expected in tests["receipt_sha256"].items():
        checked(root, AUDITS + name + "_test_receipt.json", expected)
        checked(root, proof["directory"] + "/" + name + "/test_receipt.json", expected)
    require(len(tests["receipt_sha256"]) == 25 and tests["total_tests"] == 1707, "historical_suites")
    folder = checked_path(root, manifest["private_output"])
    scope = read(checked(folder, "scope.json", binding["scope_sha256"]))
    require(scope["head"] == binding["private_commits"][1] == published["execution_head"], "historical_head")
    checked(folder, "closed.json", evidence["closure_sha256"])
    checked(folder, "report.json", published["private_report_sha256"])
    audits = checked_path(root, "runs/phase2_p2_d18_audits/" + binding["batch_id"])
    for name, expected in {
        "official.json": slots["official_replay_sha256"], "verified.json": evidence["verified_sha256"],
        "sealed.json": evidence["slot_review_sha256"], "evidence_rows.json": sha(root / (AUDITS+"evidence_20261216.json")),
        "verify.py": slots["verification_script_sha256"], "slots.py": slots["slot_review_script_sha256"],
        "evidence_rows.py": evidence["independent_script_sha256"],
    }.items():
        checked(audits, name, expected)
    official = read(audits / "official.json")
    require(digest(official) == binding["original_review_digest"] and official["rows"] == published["rows"],
            "historical_original_review")
    return binding, manifest, official


def review_d18(root: Path) -> dict:
    root = root.resolve()
    require(root == Path(__file__).resolve().parents[3], "historical_original_root_required")
    binding, manifest, original = archive(root)
    with TemporaryDirectory(prefix="p2-d18-frozen-") as location:
        snapshot(root, Path(location), binding, manifest["dependencies"])
        env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "LC_ALL") if k in os.environ}
        env.update(GIT_NO_REPLACE_OBJECTS="1", GIT_OPTIONAL_LOCKS="0")
        raw = subprocess.check_output([sys.executable, "-I", "-B", str(Path(__file__).with_name("historical_source.py"))],
                                      env=env, cwd=location)
    result = json.loads(raw)
    require(result["validation_hash"] == binding["validation_hash"]
            and digest(result["result"]) == digest(original)
            and archive(root)[2] == original, "historical_replay_difference")
    return result["result"]
