"""Five frozen offline ledgers, preserving all four previous collections."""
from __future__ import annotations
from collections import Counter
from .c6_offline import suites,read,legacy_audit
from .c6_remote_proposal import remote_dependencies
from .contracts import C6_REMOTE,require,sha
from .c6_remote_protocol import digest


def remote_suites(root):
    return {**suites(root),'remote_new':['tests/test_p2_d10c6_remote_r1.py']}


def validate_remote_tests(root,directory,freeze):
    frozen = read(freeze)
    require(frozen['stage'] == C6_REMOTE.stage and frozen['code_hashes'] == remote_dependencies(root),'remote_frozen_source_changed')
    require(set(frozen['suites']) == set(remote_suites(root)),'remote_five_suites_required')
    baseline = read(root/'docs/phase2/audits/p2_d10c6_offline_test_freeze.json')
    auditor = legacy_audit(root);result = {}
    for name,files in remote_suites(root).items():
        spec = frozen['suites'][name];receipt = read(directory/name/'test_receipt.json')
        require(spec['files'] == files and spec['count'] == len(spec['nodeids']) > 0 and
            digest(spec['nodeids']) == spec['nodeids_sha256'],'remote_collection_binding')
        if name != 'remote_new':require(spec['nodeids'] == baseline['suites'][name]['nodeids'],'remote_old_nodeids_changed')
        require(receipt['suite'] == name and receipt['exit_code'] == 0 and receipt['freeze_sha256'] == sha(freeze)
            and receipt['nodeids_sha256'] == spec['nodeids_sha256'] and
            receipt['code_hashes_sha256'] == digest(frozen['code_hashes']),'remote_test_receipt_binding')
        result[name] = auditor.validate_junit((directory/name/'junit.xml').read_bytes(),spec['nodeids'],receipt['junit_sha256'])
    summaries = [p for p in sorted((directory/'main/pytest').glob('*/c5_scenario.json')) if not p.parent.is_symlink()]
    require(read(directory/'main/test_receipt.json')['scenario_sha256'] ==
        {p.relative_to(directory/'main').as_posix():sha(p) for p in summaries},'remote_scenario_summary_binding')
    rows = [auditor.verify_scenario(p) for p in summaries]
    require(Counter(r['scenario'] for r in rows) == Counter(auditor.SCENARIOS.keys()),'remote_seven_scenarios_required')
    require(read(directory/'c5_regression/test_receipt.json')['main_receipt_sha256'] == sha(directory/'main/test_receipt.json'),
            'remote_C5_regression_input_changed')
    return dict(engineering_checks='PASS',suites=result,scenarios={r['scenario']:r['branch_status'] for r in rows},
        freeze_sha256=sha(freeze),code_hashes_sha256=digest(frozen['code_hashes']),real_network_operations=0,
        production_nonce_claims=0,merged_junit=False)
