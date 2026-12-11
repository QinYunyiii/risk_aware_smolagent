"""Freeze three test collections before running them into separate offline receipts."""
from __future__ import annotations

import argparse
import contextlib
import json
import os
from pathlib import Path
import sys

import pytest

from audit_p2_d10c5_offline import BASE, ROOT, SUITES, code_hashes, digest, read, sha

sys.path.insert(0, str(ROOT))


def offline_guard(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
        raise RuntimeError("C5_OFFLINE_NETWORK_FORBIDDEN")
    if event == "subprocess.Popen":
        command = args[1]
        first = Path(command[0]).name if isinstance(command,(list,tuple)) else str(command).split()[0]
        remote_git = first == "git" and isinstance(command,(list,tuple)) and any(
            arg in ("fetch","push","pull","clone","ls-remote") for arg in command[1:])
        if first in ("ssh","scp","sftp","curl","wget","docker","nvidia-smi") or remote_git:
            raise RuntimeError("C5_EXTERNAL_OPERATION_FORBIDDEN")


class Collection:
    def __init__(self, expected=None):
        self.expected = expected
        self.nodes = []

    def pytest_collection_finish(self, session):
        self.nodes = [item.nodeid for item in session.items]
        if self.expected is not None and self.nodes != self.expected:
            raise pytest.UsageError("frozen_nodeids_changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("freeze","run"))
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--baseline-collection",type=Path)
    parser.add_argument("--freeze",type=Path)
    parser.add_argument("--suite",choices=tuple(SUITES))
    args = parser.parse_args()
    sys.addaudithook(offline_guard)
    args.output.mkdir(parents=True,exist_ok=False)
    if args.mode == "freeze":
        if args.baseline_collection is None:
            parser.error("baseline collection is required")
        baseline = read(args.baseline_collection)
        if baseline["baseline"] != BASE:
            raise ValueError("baseline_collection_commit_mismatch")
        spec = dict(baseline=BASE,code_hashes=code_hashes(),
                    baseline_collection_sha256=sha(args.baseline_collection),suites={})
        for name, files in SUITES.items():
            collected = Collection()
            with (args.output/(name+"_collection.txt")).open("w") as log, contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
                code = pytest.main(["--collect-only","-q",*files],plugins=[collected])
            if code or not collected.nodes or len(set(collected.nodes)) != len(collected.nodes):
                raise ValueError("test_collection_failed:"+name)
            if name in ("main","provider") and collected.nodes != baseline[name]["nodeids"]:
                raise ValueError("baseline_nodeids_changed:"+name)
            spec["suites"][name] = dict(files=files,nodeids=collected.nodes,count=len(collected.nodes),
                                       nodeids_sha256=digest(collected.nodes))
        if spec["code_hashes"] != code_hashes():
            raise ValueError("source_changed_during_collection")
        path = args.output/"freeze.json"
        with path.open("x") as file:
            json.dump(spec,file,indent=2)
            file.write("\n")
        print(json.dumps(dict(freeze=str(path),sha256=sha(path),counts={k:v['count'] for k,v in spec['suites'].items()})))
        return
    if args.freeze is None or args.suite is None:
        parser.error("run requires freeze and suite")
    spec = read(args.freeze)
    if spec["baseline"] != BASE or spec["code_hashes"] != code_hashes():
        raise ValueError("test_source_changed_after_freeze")
    suite = spec["suites"][args.suite]
    main_input = None
    if args.suite == "new":
        main_input = args.output.parent/"main/test_receipt.json"
        if read(main_input)["exit_code"] != 0:
            raise ValueError("new_suite_requires_successful_main_receipt")
        os.environ["C5_MAIN_EVIDENCE"] = str(args.output.parent/"main/pytest")
    collected = Collection(suite["nodeids"])
    with (args.output/"console.txt").open("w") as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
        code = pytest.main(["-q", "--basetemp="+str(args.output/"pytest"),
                           "--junitxml="+str(args.output/"junit.xml"),*suite["files"]],plugins=[collected])
    unchanged = spec["code_hashes"] == code_hashes()
    paths = [p for p in sorted((args.output/"pytest").glob("*/c5_scenario.json")) if not p.parent.is_symlink()]
    receipt = dict(suite=args.suite,exit_code=int(code) if unchanged else 99,
        freeze_sha256=sha(args.freeze),code_hashes_sha256=digest(spec["code_hashes"]),
        nodeids_sha256=digest(collected.nodes),junit_sha256=sha(args.output/"junit.xml"),
        scenario_sha256={p.relative_to(args.output).as_posix():sha(p) for p in paths},
        real_network_operations=0,synthetic_fixture_only=True)
    if main_input is not None:
        receipt["main_receipt_sha256"] = sha(main_input)
    (args.output/"test_receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(json.dumps(dict(suite=args.suite,exit_code=receipt["exit_code"],tests=len(collected.nodes),receipt=str(args.output/"test_receipt.json"))))
    raise SystemExit(receipt["exit_code"])


if __name__ == "__main__":
    main()
