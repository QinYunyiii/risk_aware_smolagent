"""Offline freeze of a NEW proposal; never authorizes preparation or a Gate."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))


def prepare(root,commit):
    from risk_agent.collection.separated_identity import LIMITS,MANIFEST,ACCEPTANCE
    from risk_agent.collection.separated_identity_remote import PROFILE,FILE_SIZES
    from risk_agent.collection.d7_admission import dependency_hashes,PRIMARY,settings_for_gate
    from risk_agent.collection.d7_budget import TOTAL,SOURCE_CAPS,CONTINUE_RESERVE
    from risk_agent.collection.final_answer_contract import wire_for_domain,prompt_templates
    from risk_agent.collection.answer_contracts import AnswerContracts,PublicAnswerTask
    from risk_agent.collection.saved_expansion_cases import load_saved_cases
    from risk_agent.agent.agent_state_adapter import canonical_hash
    deps=dependency_hashes(root)
    if subprocess.check_output(['git','rev-parse','--verify',commit+'^{commit}'],cwd=root,text=True).strip()!=commit:
        raise ValueError('full_frozen_code_commit_required')
    if subprocess.run(['git','diff','--quiet',commit,'--',*deps],cwd=root).returncode:
        raise ValueError('frozen_code_changed')
    a=json.loads((root/ACCEPTANCE).read_text())
    if a['status']!='PASS' or a['dependency_hash']!=canonical_hash(deps):
        raise ValueError('current_separated_offline_PASS_required')
    case=next(c for c in load_saved_cases(root) if c.task.task_id==PRIMARY)
    contract=AnswerContracts(root).bind(PublicAnswerTask.from_document(json.loads((root/case.source_path).read_text())))
    old=json.loads((root/'docs/phase2/audits/p2_d7_single_positive_manifest.json').read_text())
    return dict(status='AWAITING_SEPARATED_STAGE3_APPROVAL',execution_authorized=False,
        profile=PROFILE,frozen_code_commit=commit,dependencies=deps,limits=LIMITS,
        file_sizes=FILE_SIZES,task_id=PRIMARY,worker_id='worker-0',source_attempts=1,
        maximum_checkpoints=1,independent_continues=1,shared_task_budget=TOTAL,
        source_caps=SOURCE_CAPS,continue_minimum_reserve=CONTINUE_RESERVE,
        answer_contract_hash=contract.digest,expected_wire_hash=canonical_hash(wire_for_domain(case.task.domain,contract)),
        prompt_template_hash=canonical_hash(prompt_templates(contract)),
        original_task_prompt_sha256=hashlib.sha256(case.task.prompt.encode()).hexdigest(),
        model_id=settings_for_gate(root).model_id,generation=settings_for_gate(root).inference,
        existing_connection_record=old['existing_connection_record'],
        ssh_proxy_cleanup=old['ssh_preflight_cleanup'],research_dataset_eligible=False,
        full_scan_freshness_seconds=600,identity_lifetime_seconds=3600,
        proof_role='PRIOR_FULL_HASH_PLUS_CURRENT_METADATA_NOT_A_FRESH_FULL_SCAN',
        preparation_receipt=None,refresh_receipt=None,actual_TLS=None,checkpoint_hashes=None,
        nonce=None,automatic_retry=False,worker_failover=False,actual_network_requests=0)


def main():
    from risk_agent.collection.separated_identity import MANIFEST
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frozen-code-commit',required=True);args=parser.parse_args()
    if len(args.frozen_code_commit)!=40 or any(c not in '0123456789abcdef' for c in args.frozen_code_commit):
        parser.error('full SHA required')
    value=prepare(ROOT,args.frozen_code_commit);path=ROOT/MANIFEST
    with path.open('x') as f:json.dump(value,f,indent=2,ensure_ascii=False);f.write('\n')
    print(json.dumps(dict(status=value['status'],manifest_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),network_requests=0)))


if __name__=='__main__':main()
