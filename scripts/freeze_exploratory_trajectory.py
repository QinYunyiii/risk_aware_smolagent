"""Offline-only reproducible manifest construction; never authorizes a run."""
from pathlib import Path
import json
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from risk_agent.collection.exploratory_contract import CONFIG, MANIFEST, sha, case_rows, budget
from risk_agent.collection.saved_expansion_cases import load_saved_cases, DESIGN, RECEIPT


def build(root: Path) -> dict:
    cases = load_saved_cases(root)
    config = yaml.safe_load((root/CONFIG).read_text())
    files = [CONFIG,DESIGN,RECEIPT,'docs/phase2/exploratory_trajectory_compatibility_v3.md','configs/remote_model_continue_v2_2.yaml',
        'src/risk_agent/benchmark/intervention_expansion_verifier.py',
        'src/risk_agent/intervention/live_gate_authorization.py',
        'src/risk_agent/intervention/live_production_adapter.py',
        'src/risk_agent/intervention/standing_authorization.py',
        'src/risk_agent/intervention/standing_preflight.py',
        'src/risk_agent/intervention/user_confirmed_admission.py','scripts/collect_worker1_identity.py',
        'src/risk_agent/collection/formal_continue.py','src/risk_agent/collection/decision_checkpoint.py',
        'src/risk_agent/collection/formal_features.py','src/risk_agent/collection/formal_faults.py',
        'src/risk_agent/collection/budget_boundary_audit.py',
        'src/risk_agent/intervention/model_backed_runner.py',
        'src/risk_agent/intervention/model_backed_safety.py',
        'src/risk_agent/agent/recording_model.py','src/risk_agent/checkpoint/v2_manager.py',
        'scripts/run_exploratory_trajectory_collection.py','scripts/freeze_exploratory_trajectory.py']
    files += [p.relative_to(root).as_posix() for p in sorted((root/'src/risk_agent/collection').glob('exploratory_*.py'))]
    files += [p.relative_to(root).as_posix() for p in sorted((root/'tests').glob('test_exploratory_*.py'))]
    original = yaml.safe_load((root/DESIGN).read_text())['frozen_runtime']['limits']
    expected = {'max_agent_steps':10,'max_model_calls':10,'max_tool_calls':12,'max_total_tokens':50000,
        'max_completion_tokens_per_call':1024,'max_context_tokens':8192,
        'model_request_timeout_seconds':120,'task_wall_clock_timeout_seconds':900}
    if original != expected:raise ValueError('original_source_limits_changed')
    return dict(schema_version=3,status='OFFLINE_IMPLEMENTED_NOT_LIVE_AUTHORIZED',
        predecessor_manifest_sha256='76791b6d7467ea5a7a001656dde04ce5ebd8995cac460a6d6f5f18d1012ddc8f',
        compatibility={'clock':'utc-monotonic-high-water-v1','final_answer':'final-answer-native-json-v1'},
        cohort_id=config['cohort_id'],research_dataset_eligible=False,
        cases=case_rows(cases),budget=budget(config,cases),
        files={name:sha(root/name) for name in sorted(set(files))},
        original_source_limits=original,shared_suffix_labels_are_independent=False)


if __name__ == '__main__':
    (ROOT/MANIFEST).write_text(json.dumps(build(ROOT),indent=2,ensure_ascii=False,sort_keys=True)+'\n')
