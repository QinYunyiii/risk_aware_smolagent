"""Local dynamic renderer readiness. Reading a scope is never authorization."""
from __future__ import annotations

from importlib.metadata import version
import json
from pathlib import Path
import sys

from risk_agent_epr.integration.c4_replay import meter_from_profile
from risk_agent_epr.integration.identity_observation import checked_path, checked_json, OBSERVATION
from .contracts import require, sha

SCOPE_SCHEMA = 'p2_d10c6_local_renderer_scope_v1'
BINDING_SCHEMA = 'p2_d10c6_renderer_binding_v1'


def runtime_members(root,environment):
    result = set()
    for path in environment.rglob('*'):
        if path.is_symlink():
            require(path.parent == environment/'bin' and path.name in ('python','python3','python3.12')
                    or path == environment/'lib64','C6_unexpected_runtime_symlink')
        elif path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
            result.add(path.relative_to(root).as_posix())
    return result


def read_scope(root: Path, binding: dict) -> tuple[dict, Path]:
    require(type(binding) is dict and set(binding) == {'schema','scope_file','scope_sha256'}
        and binding['schema'] == BINDING_SCHEMA,'C6_renderer_binding_required')
    path = checked_path(root,binding['scope_file'])
    scope = checked_json(path,binding['scope_sha256'])
    require(scope['schema'] == SCOPE_SCHEMA and scope['evidence_role'] == 'LOCAL_RENDERER_NOT_AUTHORIZATION',
            'C6_renderer_scope_role')
    require(scope['source_observation'] == OBSERVATION,'C6_renderer_historical_anchor')
    return scope,path


def scope_files(root: Path, binding: dict) -> dict:
    scope,path = read_scope(root,binding)
    result = {path.relative_to(root).as_posix():binding['scope_sha256']}
    for key in ('profile','file_index','ready_receipt','export_inventory','preparation_receipt'):
        name = scope[key]
        checked_path(root,name)
        result[name] = scope[key+'_sha256']
    return result


def validate_local_scope(root: Path, binding: dict, *, full: bool = True) -> dict:
    root = root.resolve()
    scope,_ = read_scope(root,binding)
    for name,expected in scope_files(root,binding).items():
        require(sha(checked_path(root,name)) == expected,'C6_renderer_file_changed:'+name)
    profile = checked_json(checked_path(root,scope['profile']),scope['profile_sha256'])
    index = checked_json(checked_path(root,scope['file_index']),scope['file_index_sha256'])
    ready = checked_json(checked_path(root,scope['ready_receipt']),scope['ready_receipt_sha256'])
    preparation = checked_json(checked_path(root,scope['preparation_receipt']),scope['preparation_receipt_sha256'])
    require(preparation['status'] == 'LOCAL_DYNAMIC_RENDERER_CALIBRATED' and
        preparation['release']['released'] is True and preparation['primary_exception'] is None and
        preparation['secondary_errors'] == [] and preparation['ssh_attempts'] == 1 and
        preparation['HTTP_requests'] == preparation['Qwen_calls'] == preparation['production_nonce_claims'] == 0 and
        preparation['inventory_sha256'] == scope['export_inventory_sha256'] == ready['export_inventory_hash'],
        'C6_renderer_preparation_not_complete')
    require(ready['status'] == 'LOCAL_DYNAMIC_RENDERER_CALIBRATED'
        and ready['profile_sha256'] == scope['profile_sha256']
        and ready['file_index_sha256'] == scope['file_index_sha256']
        and ready['historical_requests'] == 12 and ready['all_counts_match'] is True
        and ready['new_wire_supported'] is True and ready['tokenizer_class'] == 'Qwen2Tokenizer',
        'C6_renderer_real_calibration_required')
    bundle = checked_path(root,scope['bundle'])
    require({p.name for p in bundle.iterdir()} == set(profile['files']),'C6_bundle_membership')
    for name,expected in profile['files'].items():
        require(sha(checked_path(root,(bundle/name).relative_to(root).as_posix())) == expected,
                'C6_tokenizer_asset_changed')
    if full:
        environment = checked_path(root,index['environment'])
        actual = runtime_members(root,environment)
        require(actual == set(index['files']),'C6_runtime_membership_changed')
        for name,spec in index['files'].items():
            path = checked_path(root,name)
            require(path.stat().st_size == spec['size_bytes'] and sha(path) == spec['sha256'],
                    'C6_renderer_runtime_changed:'+name)
    require(str(Path(sys.executable).absolute()) == str((root/scope['python']).absolute())
        and sha(Path(sys.executable).resolve()) == scope['interpreter_sha256'],
        'C6_use_prepared_python')
    require(version('openai') == '3.52.0' and version('smolagents') == '1.26.0','C6_SDK_stack_changed')
    require(all(version(k) == v for k,v in profile['versions'].items()),'C6_renderer_versions_changed')
    return dict(scope=scope,profile=profile,ready=ready)


def load_local_meter(root: Path, binding: dict):
    data = validate_local_scope(root,binding)
    scope = data['scope']
    meter = meter_from_profile(root,checked_path(root,scope['bundle']),checked_path(root,scope['profile']),
        scope['profile_sha256'],identity_observation=root/OBSERVATION)
    require(meter.count is not None and meter.historical_identity_verified and meter.calibration_verified
        and meter.measurement_evidence is None,'C6_dynamic_renderer_required_not_lookup')
    return meter


def context_from_scope(root: Path, path: Path) -> dict:
    root = root.resolve();path = path.absolute()
    require(path.is_relative_to(root),'C6_renderer_scope_outside_repository')
    binding = dict(schema=BINDING_SCHEMA,scope_file=path.relative_to(root).as_posix(),scope_sha256=sha(path))
    read_scope(root,binding)
    return binding


class RendererSeal:
    """Hash once at admission; reject runtime or asset metadata changes thereafter."""
    def __init__(self,root,binding):
        self.root,self.binding = root,binding
        data = validate_local_scope(root,binding)
        scope = data['scope']
        index = checked_json(checked_path(root,scope['file_index']),scope['file_index_sha256'])
        names = set(index['files']) | set(scope_files(root,binding))
        names.update((Path(scope['bundle'])/n).as_posix() for n in data['profile']['files'])
        self.names = sorted(names)
        self.environment = checked_path(root,index['environment'])
        self.runtime_names = set(index['files'])
        self.snapshot = self._snapshot()

    def _snapshot(self):
        result = {}
        for name in self.names:
            st = checked_path(self.root,name).stat()
            result[name] = (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_mode)
        return result

    def check(self):
        actual = runtime_members(self.root,self.environment)
        require(actual == self.runtime_names,'C6_runtime_membership_changed')
        require(self.snapshot == self._snapshot(),'C6_renderer_changed_since_admission')
        validate_local_scope(self.root,self.binding,full=False)
