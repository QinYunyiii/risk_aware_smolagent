"""Frozen saved-case contracts and budgets for the separate exploratory cohort."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import yaml
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.collection.saved_expansion_cases import load_saved_cases, SavedExpansionCase
from risk_agent.collection.day5_gate import canonical_task_catalog_hash, split_manifest_hash

CONFIG = 'configs/exploratory_trajectory_sampling_v2.yaml'
MANIFEST = 'docs/phase2/audits/exploratory_trajectory_manifest_v2.json'


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_contract(root: Path) -> tuple[dict, dict, list[SavedExpansionCase]]:
    config = yaml.safe_load((root / CONFIG).read_text())
    manifest = json.loads((root / MANIFEST).read_text())
    for name, digest in manifest['files'].items():
        p = (root/name).resolve()
        if not p.is_relative_to(root.resolve()) or sha(p) != digest:
            raise ValueError('exploratory_frozen_dependency_changed:' + name)
    cases = load_saved_cases(root)
    if manifest['cases'] != case_rows(cases) or manifest['budget'] != budget(config, cases):
        raise ValueError('exploratory_saved_cases_or_budget_changed')
    return config, manifest, cases


def case_rows(cases: list[SavedExpansionCase]) -> list[dict]:
    return [{'slot': i+1, 'task_id': c.task.task_id, 'template_id': c.task.template_id,
             'domain': c.task.domain.value, 'worker_id': c.worker_id,
             'saved_path': c.source_path, 'saved_sha256': c.source_sha256,
             'hashes': c.hashes, 'fault_type': c.fault_case['fault_type']}
            for i, c in enumerate(cases)]


def budget(config: dict, cases: list[SavedExpansionCase]) -> dict:
    """Derive joint envelopes; prompt/completion caps are not additive credit."""
    l = config['limits']
    if (len(cases) != 48 or l != dict(max_agent_steps=10, max_model_calls=10,
            max_total_tokens=50000, max_prompt_tokens=50000, max_completion_tokens=10240,
            max_tool_calls=12, task_wall_clock_timeout_seconds=900, max_provider_wall_seconds=900,
            max_context_tokens=8192, completion_tokens_per_request=1024, request_timeout_seconds=120)):
        raise ValueError('original_source_budget_changed')
    per = dict(model_requests=l['max_model_calls'], prompt_tokens=l['max_prompt_tokens'],
               completion_tokens=l['max_completion_tokens'], joint_tokens=l['max_total_tokens'],
               tool_calls=l['max_tool_calls'], task_wall_seconds=l['task_wall_clock_timeout_seconds'],
               provider_wall_seconds=l['max_provider_wall_seconds'])
    total = {k: 48*v for k, v in per.items()}
    if config['batch'] != {**total, 'whole_batch_wall_seconds': 50700}:
        raise ValueError('derived_batch_budget_mismatch')
    return {'per_task': per, 'total': total,
            'workers': {w: {'tasks': sum(c.worker_id == w for c in cases),
                           **{k: sum(c.worker_id == w for c in cases)*v for k,v in per.items()}}
                        for w in ('worker-0', 'worker-1')},
            'maximum_checkpoints': 192, 'whole_batch_wall_seconds': 50700,
            'preflight_ssh': 50, 'preflight_get': 50, 'preflight_wall_seconds': 7500}


@dataclass(frozen=True)
class SourceCaseBinding:
    """A saved Source case, explicitly not a fabricated existing checkpoint."""
    case: SavedExpansionCase
    run_id: str
    cohort_manifest_sha256: str

    @property
    def checkpoint_ids(self) -> tuple[str, ...]:
        return tuple('cp_' + hashlib.sha256(
            f'{self.run_id}:{self.case.task.task_id}:exploratory-v2:{n}'.encode()).hexdigest()[:40]
            for n in range(4))

    @property
    def record(self) -> dict:
        return {'task_id': self.case.task.task_id, 'worker_id': self.case.worker_id,
                'pilot_candidate_id': self.case.task.task_id, 'run_id': self.run_id,
                'hashes': self.case.hashes, 'saved_sha256': self.case.source_sha256,
                'cohort_manifest_sha256': self.cohort_manifest_sha256}

    @property
    def commitment(self) -> str:
        return canonical_hash(self.record)

    def validate(self, root: Path) -> None:
        _, _, cases = load_contract(root)
        original = next(c for c in cases if c.task.task_id == self.case.task.task_id)
        if (original != self.case or sha(root/MANIFEST) != self.cohort_manifest_sha256):
            raise ValueError('source_case_binding_changed')


def catalog_identity(cases: list[SavedExpansionCase]) -> dict:
    tasks = tuple(c.task for c in cases)
    return dict(catalog_hash=canonical_task_catalog_hash(tasks), split_manifest_hash=split_manifest_hash(tasks))
