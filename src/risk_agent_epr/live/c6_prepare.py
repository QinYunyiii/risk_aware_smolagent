"""Bounded asset transfer and isolated local installation, never model execution."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path,PurePosixPath
import shutil
import sys
import tarfile
import venv

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent_epr.integration.identity_observation import OBSERVATION,checked_path
from .contracts import require,sha


def write_new_json(path,value):
    with path.open('x') as file:
        json.dump(value,file,indent=2,ensure_ascii=False,allow_nan=False)
        file.write('\n')


def validate_inventory(inventory):
    require(inventory['schema'] == 'p2_d10c6_renderer_export_v1' and
        inventory['tokenizer_class'] == 'Qwen2Tokenizer' and inventory['CUDA_initialized'] is False and
        inventory['http_requests'] == inventory['production_nonce_claims'] == inventory['model_weights_read'] == 0,
        'C6_export_scope')
    require(inventory['python_version'][:2] == list(sys.version_info[:2]),'C6_export_Python_ABI')
    require(all(inventory['packages'].get(k) == v for k,v in dict(transformers='5.22.2',tokenizers='0.23.3',jinja2='3.1.6').items()),
            'C6_export_renderer_versions')
    require(inventory['files'] and inventory['total_bytes'] == sum(v['size_bytes'] for v in inventory['files'].values()),'C6_export_total')
    for name,spec in inventory['files'].items():
        path = PurePosixPath(name)
        require(path.as_posix() == name and not path.is_absolute() and '..' not in path.parts and
            len(path.parts) > 1 and path.parts[0] in ('bundle','site-packages') and '\\' not in name and
            not name.endswith(('.pth','.pyc','.safetensors')) and 'vllm' not in path.parts,
            'C6_unsafe_export_member')
        require(type(spec['size_bytes']) is int and spec['size_bytes'] >= 0 and len(spec['sha256']) == 64,'C6_export_member_spec')
    require({n for n in inventory['files'] if n.startswith('bundle/')} ==
        {'bundle/'+n for n in ('merges.txt','tokenizer.json','tokenizer_config.json','vocab.json')},'C6_export_bundle_members')


def extract_export(stream,inventory,destination: Path):
    validate_inventory(inventory)
    destination.mkdir(mode=0o700,exist_ok=False)
    seen = set();total = 0
    with tarfile.open(fileobj=stream,mode='r|') as archive:
        for member in archive:
            require(member.name in inventory['files'] and member.name not in seen and member.isfile()
                and not member.issym() and not member.islnk(),'C6_tar_member_not_in_inventory')
            spec = inventory['files'][member.name]
            require(member.size == spec['size_bytes'],'C6_tar_size_mismatch')
            path = checked_path(destination,member.name);path.parent.mkdir(parents=True,exist_ok=True)
            digest = hashlib.sha256();count = 0
            source = archive.extractfile(member)
            with path.open('xb') as target:
                while block := source.read(min(1024*1024,member.size-count+1)):
                    count += len(block);require(count <= member.size,'C6_tar_overflow')
                    digest.update(block);target.write(block)
            require(count == member.size and digest.hexdigest() == spec['sha256'],'C6_tar_hash_mismatch')
            seen.add(member.name);total += count
    require(seen == set(inventory['files']) and total == inventory['total_bytes'],'C6_tar_incomplete')
    return dict(files=len(seen),total_bytes=total)


def create_environment(root: Path,directory: Path,export: Path,inventory: dict):
    """Copy the existing local stack; reject dependency conflicts, never invoke pip."""
    import importlib.metadata as md
    from packaging.utils import canonicalize_name
    local = {canonicalize_name(d.metadata['Name']):d.version for d in md.distributions()}
    for name,version in inventory['packages'].items():
        require(name not in local or local[name] == version,'C6_project_dependency_conflict:'+name)
    require(local.get('openai') == '3.52.0' and local.get('smolagents') == '1.26.0','C6_local_SDK_baseline')
    target = directory/'environment'
    venv.EnvBuilder(with_pip=False,symlinks=True).create(target)
    relative = Path('lib')/('python'+str(sys.version_info.major)+'.'+str(sys.version_info.minor))/'site-packages'
    baseline = Path(sys.prefix)/relative
    shutil.copytree(baseline,target/relative,dirs_exist_ok=True,symlinks=False,
                    ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copytree(export/'site-packages',target/relative,dirs_exist_ok=True)
    # The renderer imports project source from this checkout, not a copied editable path.
    (target/relative/'risk_agent_c6_project.pth').write_text(str(root/'src')+'\n')
    return target/'bin/python'


def finish_preparation(root: Path,directory: Path,inventory: dict):
    """Run ONLY in the prepared interpreter; all imports and probes stay CPU/local."""
    from importlib.metadata import version
    from risk_agent_epr.integration.c4_replay import historical_tokenizer_identity,meter_from_profile,historical_inputs
    from .c6_renderer import SCOPE_SCHEMA
    profile = historical_tokenizer_identity(root,identity_observation=root/OBSERVATION)
    bundle = directory/'export/bundle';profile_path = directory/'profile.json'
    require(all(sha(bundle/name) == expected for name,expected in profile['files'].items()),'C6_export_not_historical_assets')
    write_new_json(profile_path,profile)
    meter = meter_from_profile(root,bundle,profile_path,sha(profile_path),identity_observation=root/OBSERVATION)
    from transformers import AutoTokenizer
    actual = AutoTokenizer.from_pretrained(str(bundle),local_files_only=True,trust_remote_code=False)
    require(type(actual).__name__ == 'Qwen2Tokenizer','C6_actual_tokenizer_class')
    probe = dict(historical_inputs(root).option_b)
    import copy
    probe = copy.deepcopy(probe);probe['messages'].append({'role':'user','content':'C6 NEW WIRE '+directory.name})
    require(meter.count(probe) > 0,'C6_new_wire_rendering_required')
    import torch
    require(not torch.cuda.is_initialized(),'C6_renderer_CUDA_initialized')
    relative = lambda path:path.relative_to(root).as_posix()
    paths = {p for p in (directory/'environment').rglob('*') if p.is_file() and not p.is_symlink() and
             '__pycache__' not in p.parts and p.suffix != '.pyc'}
    index = dict(schema='p2_d10c6_renderer_file_index_v1',environment=relative(directory/'environment'),
        files={relative(p):dict(sha256=sha(p),size_bytes=p.stat().st_size) for p in sorted(paths)})
    index_path = directory/'runtime_index.json';write_new_json(index_path,index)
    ready = dict(schema='p2_d10c6_renderer_ready_v1',status='LOCAL_DYNAMIC_RENDERER_CALIBRATED',
        profile_sha256=sha(profile_path),file_index_sha256=sha(index_path),historical_requests=12,
        all_counts_match=True,new_wire_supported=True,tokenizer_class=type(actual).__name__,
        calibration=[dict(wire_hash=h,expected=e,actual=a) for h,e,a in meter.calibration_records],
        probe_wire_hash=__import__('risk_agent_epr.integration.context_budget',fromlist=['render_hash']).render_hash(probe),
        probe_prompt_tokens=meter.count(probe),export_inventory_hash=sha(directory/'export_inventory.json'),
        independent_server_attestation=False,future_current_worker_preflight_required=True)
    ready_path = directory/'ready.json';write_new_json(ready_path,ready)
    scope = dict(schema=SCOPE_SCHEMA,evidence_role='LOCAL_RENDERER_NOT_AUTHORIZATION',source_observation=OBSERVATION,
        profile=relative(profile_path),profile_sha256=sha(profile_path),bundle=relative(bundle),
        file_index=relative(index_path),file_index_sha256=sha(index_path),ready_receipt=relative(ready_path),
        ready_receipt_sha256=sha(ready_path),python=relative(Path(sys.executable).absolute()),
        interpreter_sha256=sha(Path(sys.executable).resolve()),export_inventory=relative(directory/'export_inventory.json'),
        export_inventory_sha256=sha(directory/'export_inventory.json'),
        preparation_receipt=relative(directory/'preparation_receipt.json'))
    write_new_json(directory/'scope.proposed.json',scope)
    return dict(status=ready['status'],scope_file=relative(directory/'scope.json'))
