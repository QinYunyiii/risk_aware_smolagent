# P2-D6 B2 retry authorization readiness

Date: 2026-12-05 (Asia/Shanghai).

## Scope

Explicit user reference `USER_CONFIRMED_B2_RETRY_20261205_01`, based on
`41b646335cb02b7e6de64fa2e85bbd7cb5de0899`. One new complete attempt only:
the original 12 CP / 27 branches / 9 RETRY NA, original Worker bindings and
per-CP budgets. CP 01 is executed anew. No 48-task Source collection is authorized.

## Minimal integration

The baseline entry recognized only the earlier, consumed standing reference and
its 62/62 preflight caps. Registered the new reference separately, with a new
persistent preflight claim, separate quota scope and 12 SSH / 12 GET ceilings.
The old grant and nonce claims are not reset. The new grant rejects changed
baseline/Manifest, expanded request/token caps and research/Source promotion.

Provider wall cap is exactly the user's `24255.126684` seconds, rather than
rounding back up to the original aggregate `24255.12668404577`. Original per-CP
Source limits and all other frozen ceilings remain unchanged. Completion cap
248,832 remains a component of the joint 1,299,770-token allowance.

Only authorization dispatch, quota selection and the new grant/config/tests
changed. The existing batch Session, Agent engine, Restore, original TaskSpecs,
SafetyGuard, ReplayGuard, Verifier and TLS Adapter are retained. UNKNOWN remains
an engineering-only exception with `research_dataset_eligible=false`.

## Offline acceptance

- **233 passed**, 0 failed, 0 skipped, including 12 new authorization cases.
- Complete Fake 12-CP/27-branch execution through the existing production entry,
  both Worker bindings, nine NA, all six hashes and client releases verified.
- Thirteenth SSH/GET reservation denied before any process/client operation.
- Old and new grants are independent and each stays durably single-use.
- Exact CP 02 duration remains supported; no CP/branch budget increased.
- New-reference offline plan passed; SSH/HTTP/Qwen operations 0 in acceptance.
- Scoped regression selected; full repository suite not repeated.
- `compileall`, staged diff and sensitive checks run before commit.

## Evidence and next step

Private root: `runs/phase2_b2_retry/b2_retry_20261205_9f2ee24c/`.
Baseline includes the original 77 live-run file hashes and a read-only logical
snapshot of the 11 existing nonce claims. Previous run stays BLOCKED_OR_PARTIAL.

After committing this authorization-only integration on the specified baseline,
automatically run the approved fresh identity checks and full B2. The actual
execution commit is recorded separately from the user-specified baseline.
No per-CP/action confirmation or additional experimental scope is requested.

## Status: PASS (offline readiness only)

Live result: not executed at the time of this readiness report. A separate final
report and Git delivery receipt will record the outcome without changing history.
