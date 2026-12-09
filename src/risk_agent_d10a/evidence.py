"""Hash-pinned JSON readers and references. Never restores checkpoint state."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any
from collections import Counter

RUNS = {
    'runs/phase2_p2_d9_expansion/p2_d9_expansion48_20261208_001':
        'd1eb378926ed7719afff098fc3f3277d2ddc91ad7de0b13453a98987b3f5bc48',
    'runs/phase2_p2_d9_continuation/p2_d9_continuation28_v2_20261208_001':
        'bef97df904544c6798095e46c343deb9ec30a4cb948db9e3373e4d6f73445633',
}


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class MissingEvidence(FileNotFoundError):
    pass


class IntegrityError(ValueError):
    pass


@dataclass
class Reference:
    ref_id: str
    path: str
    sha256: str
    selector: str
    fragment_sha256: str
    event_id: str | None
    step: int | None
    phase: str

    def to_dict(self) -> dict:
        return vars(self).copy()


class EvidenceStore:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.members: dict[str, dict] = {}
        self.run_manifests: list[dict] = []
        self.references: dict[str, dict] = {}
        self._cache: dict[Path, Any] = {}
        for relative, expected in RUNS.items():
            directory = self.root / relative
            manifest = directory / 'artifact_manifest.json'
            if not manifest.is_file():
                raise MissingEvidence(relative + '/artifact_manifest.json')
            if file_hash(manifest) != expected:
                raise IntegrityError('Historical manifest changed: ' + relative)
            entries = json.loads(manifest.read_text())
            for name, metadata in entries.items():
                path = (directory / name).resolve()
                if not path.is_relative_to(directory.resolve()):
                    raise IntegrityError('Unsafe historical artifact path')
                self.members[path.relative_to(self.root).as_posix()] = metadata
            self.run_manifests.append(dict(path=relative, manifest_sha256=expected, members=len(entries)))

    def path(self, path: str | Path) -> Path:
        candidate = Path(path)
        candidate = (candidate if candidate.is_absolute() else self.root / candidate).resolve()
        if not candidate.is_relative_to(self.root):
            raise IntegrityError('Artifact outside repository')
        if candidate.relative_to(self.root).as_posix() not in self.members:
            raise MissingEvidence('Not in protected manifest: ' + candidate.relative_to(self.root).as_posix())
        return candidate

    def verify(self, path: str | Path) -> Path:
        candidate = self.path(path)
        metadata = self.members[candidate.relative_to(self.root).as_posix()]
        if not candidate.is_file():
            raise MissingEvidence(str(candidate.relative_to(self.root)))
        if candidate.stat().st_size != metadata['size_bytes'] or file_hash(candidate) != metadata['sha256']:
            raise IntegrityError('Artifact changed: ' + str(candidate.relative_to(self.root)))
        return candidate

    def verify_all(self) -> dict:
        for relative in self.members:
            self.verify(relative)
        for run in self.run_manifests:
            if file_hash(self.root/run['path']/'artifact_manifest.json') != run['manifest_sha256']:
                raise IntegrityError('Historical manifest changed during analysis')
        return dict(all_match=True, members=len(self.members), runs=self.run_manifests)

    def read(self, path: str | Path) -> Any:
        candidate = self.verify(path)
        if candidate not in self._cache:
            if candidate.suffix == '.jsonl':
                self._cache[candidate] = [json.loads(line) for line in candidate.read_text().splitlines() if line.strip()]
            else:
                self._cache[candidate] = json.loads(candidate.read_text())
        return self._cache[candidate]

    def reference(self, path: str | Path, selector: str = '', *, event_id: str | None = None,
                  step: int | None = None, phase: str = 'POSTHOC') -> str:
        candidate = self.verify(path)
        value = self.read(candidate)
        if selector:
            if not selector.startswith('/'):
                raise ValueError('Use JSON Pointer; JSONL is a logical array of lines')
            for component in selector[1:].split('/'):
                component = component.replace('~1', '/').replace('~0', '~')
                value = value[int(component)] if isinstance(value, list) else value[component]
        relative = candidate.relative_to(self.root).as_posix()
        ref_id = 'R_' + digest([relative, selector, event_id, phase])[:24]
        self.references[ref_id] = Reference(ref_id, relative, file_hash(candidate), selector,
            digest(value), event_id, step, phase).to_dict()
        return ref_id


def contains_value(container: Any, target: Any) -> bool:
    """Structural occurrence; never equates visibility with actual use."""
    if container == target:
        return True
    values = container.values() if isinstance(container, dict) else container if isinstance(container, list) else []
    return any(contains_value(value, target) for value in values)


def pair_outcome(baseline: Any, intervention: Any) -> str:
    if baseline not in (0, 1) or intervention not in (0, 1):
        return 'EXCLUDED'
    return ('BOTH_FAILURE', 'RESCUE', 'HARM', 'BOTH_SUCCESS')[baseline * 2 + intervention]


def messages_preserved(before: list[dict], after: list[dict]) -> bool:
    """Message content survives metadata changes/reordering; multiplicity matters."""
    def counts(messages):
        return Counter(digest({k:m.get(k) for k in ('role','content','tool_calls')}) for m in messages)
    original,actual=counts(before),counts(after)
    return all(actual[key]>=n for key,n in original.items())
