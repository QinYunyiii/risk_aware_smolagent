"""D18-only two-root reader. Invoked in an isolated interpreter by historical_replay."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

STATIC = {"src", "scripts", "tests", "configs", "schemas"}


class SnapshotPath(Path):
    """Express Git paths relative to the snapshot for the original dependency enumerators."""

    def relative_to(self, other, *args, **kwargs):
        if isinstance(other, EvidenceRoot):
            other = other.snapshot
        return super().relative_to(other, *args, **kwargs)


class EvidenceRoot(Path):
    """Keep absolute run, claims, historical docs and Git paths at their original locations."""

    def __init__(self, root: Path, snapshot: Path):
        super().__init__(root)
        self.snapshot = SnapshotPath(snapshot)

    def __truediv__(self, key):
        path = Path(key)
        if path.parts and path.parts[0] in STATIC:
            return self.snapshot / path
        return Path(self) / path

    def glob(self, pattern, **kwargs):
        if Path(pattern).parts[0] not in STATIC:
            raise ValueError("unexpected historical enumeration")
        return self.snapshot.glob(pattern, **kwargs)

    def resolve(self, strict=False):
        return Path(self).resolve(strict=strict)


def read_only(event: str, args: tuple) -> None:
    if event == "open":
        _, _, flags = args
        if flags & (os.O_CREAT | os.O_TRUNC | os.O_RDWR | os.O_WRONLY | os.O_APPEND):
            raise PermissionError("historical write")
    if event == "sqlite3.connect" and not str(args[0]).endswith("?mode=ro"):
        raise PermissionError("historical database must be read-only")
    if event == "subprocess.Popen":
        argv = args[1]
        if not (isinstance(argv, (list, tuple)) and argv[0] == "git"
                and argv[1] in {"show", "rev-parse", "merge-base"}):
            raise PermissionError("historical subprocess")
    if event.startswith("socket.") or event in {"os.remove", "os.rmdir", "os.mkdir", "os.rename",
                                                "os.chmod", "os.link", "os.symlink", "os.system"}:
        raise PermissionError("historical side effect")


def replay() -> None:
    if not sys.flags.isolated or not sys.dont_write_bytecode or not __debug__:
        raise RuntimeError("isolated read-only Python required")
    source = Path.cwd().resolve()
    root = EvidenceRoot(Path(__file__).resolve().parents[3], source)
    sys.path[:] = [str(source / "src"), str(source), *[
        entry for entry in sys.path if not Path(entry).is_relative_to(root) or "site-packages" in Path(entry).parts]]
    sys.addaudithook(read_only)
    from risk_agent_epr.live.c6_offline import read
    from risk_agent_epr.live.c6_remote_proposal import remote_dependencies, validate_remote_evidence
    from risk_agent_epr.live.c6_remote_protocol import digest
    from risk_agent_epr.live.contracts import D18, require
    from risk_agent_epr.live.pilot_analysis import review

    manifest = read(root / D18.manifest)
    require(remote_dependencies(source) == manifest["dependencies"], "historical_dependency_membership")
    tests = validate_remote_evidence(root, manifest, read(root / D18.acceptance), protocol=D18)
    result = review(root, protocol=D18)
    for name, module in sys.modules.items():
        if name.startswith("risk_agent") and getattr(module, "__file__", None):
            require(Path(module.__file__).resolve().is_relative_to(source / "src"), "non_frozen_module")
    print(json.dumps(dict(validation_hash=digest(tests), result=result), allow_nan=False))


if __name__ == "__main__":
    replay()
