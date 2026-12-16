"""Separate offline ledgers, preserving all previously frozen collections."""
from __future__ import annotations
from collections import Counter
from .c6_offline import suites,read,legacy_audit
from .c6_remote_proposal import remote_dependencies
from .contracts import (C6_REMOTE, C7, C8, C9, C10, D11, D11B, D12, D12R1, D13, D13B, D13C, D13CR1, D13CR2, D14, D15, D17, D18, D19, d13_protocol, timed_pilot, stress_protocol, pilot_protocol, chain_protocol, scoped_inference_protocol,
                        audited_planner_protocol, remote_protocol, require, sha)
from .c6_remote_protocol import digest


class D16Offline:
    """Test collection only. No live protocol, grant, manifest or delegation."""
    stage = "P2-D16-OFFLINE"


def remote_suites(root,protocol=C6_REMOTE):
    if protocol is D19:
        groups = remote_suites(root,D18)
        for name in ("history","deterministic","tasks","provenance","protocol","statistics","live"):
            groups["d19_"+name] = ["tests/test_p2_d19_"+name+".py"]
        return groups
    if protocol is D18:
        return {**remote_suites(root, D17), "d18_new": ["tests/test_p2_d18.py"]}
    if protocol is D17:
        return {**remote_suites(root, D16Offline), "d17_new": ["tests/test_p2_d17.py"]}
    if protocol is D16Offline:
        return {**remote_suites(root, D15), "d16_new": ["tests/test_p2_d16.py"]}
    require(remote_protocol(protocol), 'remote_protocol_required')
    groups = {**suites(root),'remote_new':['tests/test_p2_d10c6_remote_r1.py']}
    if audited_planner_protocol(protocol):
        groups['c7_new'] = ['tests/test_p2_d10c7.py']
    if scoped_inference_protocol(protocol):
        groups['c8_new'] = ['tests/test_p2_d10c8.py']
    if chain_protocol(protocol):
        groups['c9_new'] = ['tests/test_p2_d10c9.py']
    if protocol is C10 or pilot_protocol(protocol):
        groups['c10_new'] = ['tests/test_p2_d10c10.py']
    if pilot_protocol(protocol):
        groups['d11_new'] = ['tests/test_p2_d11.py']
    if protocol is D11B or stress_protocol(protocol):
        groups['d11b_new'] = ['tests/test_p2_d11b.py']
    if stress_protocol(protocol):
        groups['d12_new'] = ['tests/test_p2_d12.py']
    if timed_pilot(protocol):
        groups['d12r1_new'] = ['tests/test_p2_d12r1.py']
    if d13_protocol(protocol) or protocol in (D14, D15):
        groups['d13_new'] = ['tests/test_p2_d13.py']
    if protocol in (D13B, D13C, D13CR1, D13CR2, D14, D15):
        groups['d13b_new'] = ['tests/test_p2_d13b.py']
        groups['d13b_repair'] = ['tests/test_p2_d13b_repair.py']
    if protocol in (D13C, D13CR1, D13CR2, D14, D15):
        groups['d13c_new'] = ['tests/test_p2_d13c.py']
        groups['pilot_delegation'] = ['tests/test_p2_pilot_delegation.py']
    if protocol in (D13CR1, D13CR2, D14, D15):
        groups['d13cr1_new'] = ['tests/test_p2_d13cr1.py']
    if protocol in (D13CR2, D14, D15):
        groups['d13cr2_new'] = ['tests/test_p2_d13cr2.py']
    if protocol in (D14, D15):
        groups['d14_new'] = ['tests/test_p2_d14.py']
    if protocol is D15:
        groups['d15_new'] = ['tests/test_p2_d15.py']
    return groups


def previous_suites(root, protocol):
    if protocol is D19:
        from .d19_roster import FREEZE, FREEZE_SHA
        require(sha(root/FREEZE)==FREEZE_SHA,"d19_a_freeze_changed")
        return read(root/FREEZE)["suites"]
    if protocol is D18:
        path = root/'runs/phase2_p2_d17_offline/20261215_01/freeze/freeze.json'
        require(sha(path) == 'b24237fe34307994ff34edac00944d88811914e2d1a5550e609d65e3b3bc67fe', 'D18_previous_freeze_changed')
    elif protocol is D17:
        path = root/'runs/phase2_p2_d16_offline/20261215_01/freeze/freeze.json'
        require(sha(path) == '0fb76788ced8927db71f065373b2eae2f0c6b15abcad836e3cb024f26d8a6f58', 'D17_previous_freeze_changed')
    elif protocol is D16Offline:
        path = root/'runs/phase2_p2_d15_offline/20261215_02/freeze/freeze.json'
        require(sha(path) == '91b764b4a7ee99209fdbf03e1c375edeacb3e30b27010d44aa710582378a5c6a',
                'D16_previous_freeze_changed')
    elif protocol is D15:
        path = root/'runs/phase2_p2_d14_offline/20261215_02/freeze/freeze.json'
        require(sha(path) == '19b37b5734310a6375e346ceb7de03877c56b2b856504c0dc81d7c33cf5b68cc',
                'D15_previous_freeze_changed')
    elif protocol is D14:
        path = root/'runs/phase2_p2_d13cr2_offline/20261215_01/freeze/freeze.json'
        require(sha(path) == '5bd5c1bb30e0bd5eb765fec202b52a29073de0972e74edf4cadf79b97b300fe8',
                'D14_previous_freeze_changed')
    elif protocol is D13CR2:
        path = root/'runs/phase2_p2_d13cr1_offline/20261215_01/freeze/freeze.json'
        require(sha(path) == '3ddf3de11cc367c0922b08d34282a7f574c65199ae73246c8a2483f2fe918fcd',
                'D13CR2_previous_freeze_changed')
    elif protocol is D13CR1:
        path = root/'runs/phase2_p2_d13c_offline/delegation_20261215_01/freeze/freeze.json'
        require(sha(path) == '996cd24b689233e0823f829c5eb9302bf21496a0a57957aaff5fceed956f832a',
                'D13CR1_previous_freeze_changed')
    elif protocol is D13C:
        # Only the frozen node IDs are inherited. No test receipt is reused.
        path = root/'runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json'
        require(sha(path) == '515e37d433504ffed31a109e7f7d1da340411d2268bc6a7e45436ae80b26fd15',
                'D13C_previous_freeze_changed')
    elif protocol is D13B:
        path = root/'runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json'
        require(sha(path) == '6b23c12552a1c410a3d117c79af7f63e9b696ea1ad34bb27c33be56355a5391e',
                'D13B_previous_freeze_changed')
    elif protocol is D13:
        path = root/'runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json'
        require(sha(path) == '49d79c6fbb8fa3052b489f52195068c0deb7a58fe8e8395bbfa5ed99b71f620a',
                'D13_previous_freeze_changed')
    elif protocol is D12R1:
        path = root/'runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json'
        require(sha(path) == '333a4306c9c421d520b836e2c842832dea454432262386f5b2f1058a7574e487',
                'D12R1_previous_freeze_changed')
    elif protocol is D12:
        path = root/'runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json'
        require(sha(path) == 'dbdeabcd728eadae25faa604221d3440332717ad5982e76dab758ff3cda17e5a',
                'D12_previous_freeze_changed')
    elif protocol is D11B:
        path = root/'docs/phase2/audits/p2_d11_test_freeze.json'
        require(sha(path) == '0bea01e06d5aeacf05dba892a532000a93dd5a60d6d97f37d03e9171cbfe1afc',
                'D11B_previous_freeze_changed')
    elif protocol is D11:
        path = root/'docs/phase2/audits/p2_d10c10_test_freeze.json'
        require(sha(path) == '3d73d7835ea46d18fbbfb3721f0109ec0a42e46f0f18595e599560e173563850',
                'D11_previous_freeze_changed')
    elif protocol is C10:
        path = root/'docs/phase2/audits/p2_d10c9_test_freeze.json'
        require(sha(path) == 'bb09b78fa9fddce8c1c7fc70998f9fde16d83a55887dc01d3c018f8182d48f78',
                'C10_previous_freeze_changed')
    elif protocol is C9:
        path = root/'docs/phase2/audits/p2_d10c8_test_freeze.json'
        require(sha(path) == '07e1dc3e5fce5d09ba1504749ce818c4aedf4a9be5b8467de61c38710b939e83',
                'C9_previous_freeze_changed')
    elif protocol is C8:
        path = root/'docs/phase2/audits/p2_d10c7_test_freeze.json'
        require(sha(path) == '8d0fcc2c20339da6dbbb7eab467eee5740d0ffd92a44792d2d80ec73de4b8034',
                'C8_previous_freeze_changed')
    elif protocol is C7:
        path = root/'docs/phase2/audits/p2_d10c6_remote_r1_tty_test_freeze.json'
        require(sha(path) == '5d3e909a6682316fe7d1572c15ae0213412f5ee032ef97f1a1ec81c2cb364f6d',
                'C7_previous_freeze_changed')
    else:
        path = root/'docs/phase2/audits/p2_d10c6_offline_test_freeze.json'
    return read(path)['suites']


def validate_remote_tests(root,directory,freeze,*,protocol=C6_REMOTE):
    frozen = read(freeze)
    require(frozen['stage'] == protocol.stage and frozen['code_hashes'] == remote_dependencies(root),'remote_frozen_source_changed')
    require(set(frozen['suites']) == set(remote_suites(root,protocol)),'remote_all_suites_required')
    baseline = previous_suites(root,protocol)
    auditor = legacy_audit(root);result = {}
    for name,files in remote_suites(root,protocol).items():
        spec = frozen['suites'][name];receipt = read(directory/name/'test_receipt.json')
        require(spec['files'] == files and spec['count'] == len(spec['nodeids']) > 0 and
            digest(spec['nodeids']) == spec['nodeids_sha256'],'remote_collection_binding')
        if name in baseline:require(spec['nodeids'] == baseline[name]['nodeids'],'remote_old_nodeids_changed')
        require(receipt['suite'] == name and receipt['exit_code'] == 0 and receipt['freeze_sha256'] == sha(freeze)
            and receipt['nodeids_sha256'] == spec['nodeids_sha256'] and
            receipt['code_hashes_sha256'] == digest(frozen['code_hashes']),'remote_test_receipt_binding')
        if protocol is D16Offline or audited_planner_protocol(protocol):
            require(receipt['real_network_operations'] == receipt['production_nonce_claims'] == 0
                    and receipt['synthetic_fixture_only'] is (not (protocol is D19 and name in ('d19_history','d19_deterministic')))
                    and (protocol is not D19 or receipt.get('archived_d18_read_only',False) is (name in ('d19_history','d19_deterministic')))
                    and len(set(spec['nodeids'])) == spec['count'], 'C7_offline_receipt_scope')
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
