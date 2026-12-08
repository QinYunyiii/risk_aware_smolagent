"""Offline-only proposal: no live flag, transport, grant claim, or Run creation."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'src')]
from risk_agent_d91.continuation import proposal, dependency_hashes, PROTOCOL
from risk_agent_d91.time_evidence import require
import yaml


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--code-freeze-commit', required=True)
    p.add_argument('--check', action='store_true')
    args = p.parse_args()
    require(len(args.code_freeze_commit)==40 and all(c in '0123456789abcdef' for c in args.code_freeze_commit),
            'COMPLETE_IMMUTABLE_CODE_COMMIT_REQUIRED')
    paths = dependency_hashes(ROOT)
    for name, digest in paths.items():
        saved = subprocess.run(['git','show',args.code_freeze_commit+':'+name], cwd=ROOT,
                               check=True,capture_output=True).stdout
        require(hashlib.sha256(saved).hexdigest()==digest, 'CODE_FREEZE_COMMIT_MISMATCH:'+name)
    target = ROOT/'docs/phase2/audits/p2_d9_continuation_manifest_v1.json'
    if args.check:
        nonce = json.loads(target.read_text())['proposed_authorization_nonce']
    else:
        require(not target.exists(), 'PROPOSAL_EXISTS_DO_NOT_OVERWRITE')
        nonce = secrets.token_hex(32)
    manifest,budget,history = proposal(ROOT,code_commit=args.code_freeze_commit,nonce=nonce)
    files = {
        target: (json.dumps(manifest,indent=2)+'\n').encode(),
        ROOT/'configs/p2_d9_continuation_budget_v1.yaml':yaml.safe_dump(budget,sort_keys=False).encode(),
        ROOT/'docs/phase2/audits/p2_d91_history_protection.json':(json.dumps(history,indent=2)+'\n').encode(),
    }
    for path,data in files.items():
        if args.check:
            require(path.read_bytes()==data, 'CONTINUATION_PROPOSAL_DRIFT:'+str(path))
        else:
            with path.open('xb') as f:f.write(data)
    print(json.dumps(dict(status='D9_CLOCK_EVIDENCE_BLOCKED', remaining=len(manifest['remaining_tasks']),
        manifest_sha256=hashlib.sha256(files[target]).hexdigest(),
        budget_reason='28 tasks need 33 SSH / 5 scans; remaining 31 SSH / 4 scans',
        actual_network_calls=0, actual_Run_created=False, nonce_claimed=False)))


if __name__=='__main__':main()
