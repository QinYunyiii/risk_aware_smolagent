"""Four independent test ledgers, all frozen before execution; never a merged JUnit."""
from __future__ import annotations

from collections import Counter
import importlib.util
import json
from pathlib import Path
from risk_agent.agent.agent_state_adapter import canonical_hash
from .contracts import require,sha
from .c6_proposal import C6,c6_dependencies


def legacy_audit(root):
    spec = importlib.util.spec_from_file_location('c6_legacy_test_auditor',root/'scripts/audit_p2_d10c5_offline.py')
    module = importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def suites(root):
    legacy = legacy_audit(root)
    return dict(main=legacy.SUITES['main'],provider=legacy.SUITES['provider'],
                c5_regression=legacy.SUITES['new'],c6_new=['tests/test_p2_d10c6.py'])


def read(path):
    from risk_agent.intervention.operator_trust_store import unique_object
    raw = path.read_bytes()
    require(len(raw) <= 8*1024*1024,'C6_evidence_document_too_large')
    def invalid(value):
        raise ValueError('C6_nonfinite_evidence')
    value = json.loads(raw,object_pairs_hook=unique_object,parse_constant=invalid)
    require(type(value) is dict,'C6_evidence_object_required')
    return value


def validate_test_evidence(root: Path,directory: Path,freeze: Path):
    audit = legacy_audit(root)
    spec = read(freeze)
    require(spec['stage'] == C6.stage and spec['code_hashes'] == c6_dependencies(root),'C6_test_source_binding')
    require(set(spec['suites']) == set(suites(root)),'C6_four_suites_required')
    historical = read(root/'docs/phase2/audits/p2_d10c5_final_20261211_test_freeze.json')
    result = {}
    for name,files in suites(root).items():
        frozen = spec['suites'][name]
        require(frozen['files'] == files and frozen['count'] == len(frozen['nodeids'])
                and frozen['nodeids_sha256'] == canonical_hash(frozen['nodeids']),'C6_frozen_collection_binding')
        if name != 'c6_new':
            old = 'new' if name == 'c5_regression' else name
            require(frozen['nodeids'] == historical['suites'][old]['nodeids'],'C6_historical_test_set_changed')
        receipt = read(directory/name/'test_receipt.json')
        require(receipt['suite'] == name and receipt['exit_code'] == 0
            and receipt['freeze_sha256'] == sha(freeze)
            and receipt['code_hashes_sha256'] == canonical_hash(spec['code_hashes'])
            and receipt['nodeids_sha256'] == frozen['nodeids_sha256'],'C6_test_receipt_binding')
        result[name] = audit.validate_junit((directory/name/'junit.xml').read_bytes(),
                                           frozen['nodeids'],receipt['junit_sha256'])
    summaries = [p for p in sorted((directory/'main/pytest').glob('*/c5_scenario.json')) if not p.parent.is_symlink()]
    require(read(directory/'main/test_receipt.json')['scenario_sha256'] ==
        {p.relative_to(directory/'main').as_posix():sha(p) for p in summaries},'C6_seven_scenario_receipts_changed')
    rows = [audit.verify_scenario(p) for p in summaries]
    require(Counter(r['scenario'] for r in rows) == Counter(audit.SCENARIOS.keys()),'C6_seven_scenarios_required')
    main_hash = sha(directory/'main/test_receipt.json')
    require(read(directory/'c5_regression/test_receipt.json')['main_receipt_sha256'] == main_hash,
            'C6_regression_input_receipt_changed')
    return dict(suites=result,scenarios={r['scenario']:{k:r[k] for k in
        ('branch_status','candidate_requests','final_requests','tool_attempts','native_steps','parent_steps','replan_executed')}
        for r in rows},freeze_sha256=sha(freeze),code_hashes_sha256=canonical_hash(spec['code_hashes']),
        engineering_checks='PASS',real_network_operations=0,production_nonce_claims=0)
