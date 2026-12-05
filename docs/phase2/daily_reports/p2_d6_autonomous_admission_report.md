# P2-D6 Standing Admission Report

Date: 2026-12-05 (Asia/Shanghai).

## Objectives

Implement the approved continuous experiment scope around the existing Part A
production batch entry. The user explicitly replaced per-Day approval pauses.

## Work completed

Inherited clean `8f3cf73` and verified all 12 Part A code/test hashes. Added the
standing scope and exact cumulative budgets, durable preflight quotas, scheduled
freshness checks, owned SSH resource release and a sealed engineering-only UNKNOWN
policy. The original strict mode remains the default. B2 uses the same 12 CP,
27 branches, original Worker bindings, production Adapter, Restore, safety,
replay guard, Verifier and original per-branch Source budgets.

The expansion design YAML is unchanged. Its 48 Source+CONTINUE envelopes are
480 model requests / 2,400,000 joint tokens / 576 tools / 43,200 seconds;
Source and CONTINUE share each task allowance. Its saved-case producer is still
pending separate local implementation and acceptance within this standing scope.

## Commands and tests

- `offline_tests.py tests/test_standing_authorization.py tests/test_frozen_batch_admission.py tests/test_frozen_batch_launch.py tests/test_live_experiment_launch.py tests/test_live_production_adapter.py tests/test_live_pilot_admission.py tests/test_user_confirmed_admission.py tests/test_live_preflight.py -q`: **214 passed**, 0 failed, 0 skipped; 17 standing tests.
- Python audit hook denied external sockets and non-allowlisted child commands.
- Default autonomous `plan` entry: successful, real requests 0.
- Scoped `compileall` and `git diff --check`: PASS.
- Full repository suite: not run for this scoped authorization change.

Earlier local development found and corrected an incomplete UNKNOWN test fixture,
exclusive evidence publication errors and repeated-stop publication. Earlier
failed development receipts remain private; the final 214-test run passed.

## Historical integrity

Of 1,132 protected baseline paths, exactly the 3 planned admission/orchestration
code files changed; 1,129 unchanged; no historical run or frozen experimental
configuration changed. Source Runner, Restore, safety, replay, Verifier and TLS
Adapter code remain unchanged. Raw test outputs and integrity hashes are private
under `runs/phase2_autonomous/autonomous_20261205_fce132c5/`.

## Remote work and remaining work

At this offline acceptance, SSH/HTTP/TLS/Qwen/GPU/Docker operations are all 0.
Next, automatically execute the already authorized two-Worker checks and B2 from
this clean committed implementation. No additional user confirmation is requested.
This report does not claim live B2 or the 48-task expansion has completed.

## Status: PASS (offline admission only)

Git delivery uses AGENTS.md §15; the actual commit and push receipts are saved
privately after creation. Overall end-to-end experiment status remains pending.
