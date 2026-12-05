# Recovery-Bench autonomous execution contract

Date: 2026-12-05 (Asia/Shanghai). User reference:
`USER_STANDING_END_TO_END_20261205`.

The user approved continuous execution, including ordinary negative results,
within this finite scope. This is the existing trusted-local-user approval mode,
not an independent operator signature. Historical approvals and results remain
unchanged. No new approval is needed at each CP or action.

## Dependency order

1. Inherit `8f3cf73` Part A and verify code receipts; accept bounded orchestration
   offline, then commit a clean production entry.
2. Fresh, separately captured read-only SSH identity and one strict TLS models
   GET for each original Worker. Reuse existing key, CA and authenticated service.
3. Execute the original frozen 12 CP / 27 branch production batch in its fixed
   order. Scheduled checks may refresh stale proof before a CP starts. Each CP
   retains a single original Session and independent branch Restores.
4. Analyze observed CP pairs, retaining NA, veto and censoring; cluster by template.
5. Accept a saved-case producer for the existing 48 Day 3 task instances, then run
   Source plus one independent CONTINUE per eligible CP, sharing each task budget.
6. Fit four fixed models in template OOF folds, on old 95 and an explicitly
   separate old-plus-new exploratory track. Assess fixed policies using observed
   action results and OOF logistic risk only.
7. Publish figures, provenance, reproducibility documentation and evidence-based
   interview/resume materials. Do not claim held-out Test generalization.

This document specifies the approved scope, not completion of steps 2–7. Private
stage state and reports must distinguish implemented, attempted, completed and
blocked work. The expansion producer must pass local acceptance before execution;
the old design-only YAML is not silently reclassified as executable.

## Exact ceilings

| Stage | Model requests | Joint tokens | Completion tokens | Tool calls | Sequential wall seconds |
|---|---:|---:|---:|---:|---:|
| B2 | 243 | 1,299,770 | 248,832 | 297 | 24,255.12668404577 |
| 48 Source + CONTINUE | 480 | 2,400,000 | 491,520 | 576 | 43,200 |
| Combined | 723 | 3,699,770 | 740,352 | 873 | 67,455.12668404577 |

The completion cap is a component of the joint cap, never an additive allowance.
The 48-task ceiling comes from the unchanged expansion `frozen_runtime.limits`:
10 requests, 50,000 joint tokens, 12 tools, 900 seconds, 1,024 completion tokens
per request and context 8,192. Source and CONTINUE do not get separate full grants.
No replacement tasks or label-dependent inclusion. There may be fewer than 48 CPs.

At most 62 read-only SSH attempts and 62 models GETs were separately approved for
initial checks and CP/task boundaries. SSH: 120 seconds, ConnectTimeout 15;
GET: 30 seconds. At CP start identity age is at most 600 seconds; evidence must
remain valid for the reserved CP duration (validity at most 3,600 seconds).
Refresh only when required, never to retry a failed request. Full weight hashes
can read roughly 16 GB per identity audit; this is bounded read-only disk work on
the existing deployment, not GPU allocation or model loading.

## Identity and stop policy

UNKNOWN package metadata is permitted only by the new sealed batch policy.
All Worker/process/weight/endpoint/TLS checks still apply, and
`research_dataset_eligible=false` remains mandatory. The old strict default and
independently signed path are unchanged. New exploratory observations cannot
silently enter the historical formal eligibility release.

Stop the affected real experiment on identity, TLS, data-integrity, safety,
authorization, resource-release or cumulative-budget errors. Save evidence and
never replay a consumed nonce. An ordinary verifier/task/planning failure does
not terminate the fixed schedule. No remote writes, restarts, failover, new
services, GPU reassignment or automatic network retries are authorized.

## Statistical freeze

Old 95 template fold memberships remain those saved in Day 4 `fold_models.json`.
New template fold assignment is SHA-256 of
`p2d6-oof-v1|20261128|<template_id>` modulo three, frozen before new labels.
Use only the original 18 audited decision features. Majority, fixed logistic
(C=.1, L2, max_iter=2000), RF (300 trees, depth 4, leaf 5, balanced), gradient
boosting (100 trees, depth 2, leaf 5, learning_rate=.05); random seed 20261128.
All preprocessing fits training folds only. No model/threshold search, new
feature, Validation/Test labels or LightGBM training in this experiment.

Report failure-positive AUROC/AUPRC, Brier/log loss, five uniform calibration
bins, confusion matrices and template-cluster bootstrap (2,000 draws, seed
20261129). One-class/undefined resamples remain undefined, without redraws.
Risk policy uses logistic OOF risk and the fixed .5 threshold. Oracle uses only
actually observed admissible actions and is an upper bound. Costs remain a vector.
B2 contains 12 CP from 8 historical Train templates; 27 branches are not 27
independent observations. RETRY has only 3 CP from 2 templates.

## Entry and audit storage

`scripts/run_recovery_bench_autonomous.py` defaults to offline `plan` mode.
`live-b2` consumes the explicit standing reference once, then uses the original
production B0, batch admission, Adapter and Agent engine. It cannot run expansion
before that producer is accepted. Raw evidence stays under ignored private
`runs/phase2_autonomous/`; only small sanitized reports and code go to GitHub.
