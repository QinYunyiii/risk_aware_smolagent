# P2-D9 engineering readiness — 2026-12-08

## Objectives and scope

Implement the approved second-business-attempt sampling, Worker-0-only execution,
and complete-pair-first admission for 48 new instances / 24 existing templates.
This receipt precedes real execution and makes no Qwen outcome claims.

## Changes

The versioned `src/risk_agent_d9/` adapters reuse the original production model
transport, CheckpointManager, independent Restore, intervention engine,
SafetyGuard, ReplayGuard and Verifier. Keeping adapters in a sibling package
preserves D8's frozen source dependency closure. No historical source module,
answer schema, task fixture, Verifier or raw Run was edited.

New durable parent/task/phase claims enforce the 630 request / 1,630,120 Joint
Token / 531 tool-attempt cohort caps, shared Source cost and independent equal
remaining branch budgets. A new task requires a complete pairing reservation.
Known temporary service errors are censored without resending the request;
unknown Usage keeps its conservative reservation. Severe failures stop the batch.

Sampling records public error/repetition/no-progress/fixed-two-tool reasons,
features and their prefix/time/code provenance. Source terminal detection precedes
local request-limit classification. Actual fault traces are recorded separately
from assigned faults. Exporting verifies original hashes and never rewrites Runs.

Logic tasks have empty external environments by design; their numeric inputs
are in the public goal. The manifest separately records environment Fixture Hash
and public-input Fixture Hash rather than adding artificial files. API F3 raw-tool
alternatives do not grant permission to bypass the existing controller's safety veto.

## Commands and tests

Private offline audit: `runs/phase2_p2_d9_engineering/p2_d9_engineering_20261208_001/`.
The audit harness blocks socket connections and real SSH/TLS/HTTP executables;
only local Python fixtures, bounded read-only Git and static SSH configuration
inspection are allowed. Fixture child processes inherit the socket guard where
their explicit isolated-interpreter tests do not already implement isolation.

- Full repository: `full_tests.py -q --basetemp=…/pytest_full_final`:
  **2,565 passed, 0 failed, 0 skipped**, 893.75 seconds.
- Final D9 specialist rerun: `full_tests.py -q tests/test_p2_d9_expansion.py
  --basetemp=…/pytest_d9_final`: **57 passed, 0 failed, 0 skipped**, 106.65 seconds.
  This is overlapping coverage, not 2,622 unique tests.
- `python -m compileall -q src scripts tests`: PASS.
- `git diff --check`: PASS.
- Original 759 tracked files: byte-identical to baseline.
- D8 raw Artifact Manifest: all members verified again; unchanged.
- Exact inherited secret-value scan of proposed Git files: no matches.
- Offline experiment network requests: **0**.

The earlier full-harness collection attempt lacked the repository root on
PYTHONPATH; that harness path was corrected before the successful full run.
The production code was not changed to accommodate that setup error.

## Acceptance and remaining live gates

`docs/phase2/audits/p2_d9_engineering_acceptance.json` binds the exact current
Manifest and dependency hashes. All offline critical gates PASS. The 48-task
Mock is explicitly fixture evidence, not real Qwen data.

Before any generation: verify clean frozen HEAD, existing owned connection,
read-only software metadata, full model identity and CA, process/GPU ownership,
then strict-TLS authenticated `/v1/models`. No service restart, new GPU allocation,
Worker failover, model training or network resend is authorized.

## Status: PASS

Offline engineering only. Real execution remains conditional on live preflight;
loaded vLLM identity is not yet established and research eligibility remains false.

## Git

Baseline: `1f8578ebc2e671d527fae772456f8af4f5b6d3a0`.
Code is frozen by the following local commit on `exp/p2-d9-expansion-48`.
The final experiment report will identify that full execution commit and the
separate delivery commit. Main is not modified or pushed.
