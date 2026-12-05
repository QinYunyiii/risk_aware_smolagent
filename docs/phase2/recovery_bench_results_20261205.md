# Recovery-Bench execution and results — 2026-12-05

Overall status: **BLOCKED (real batch); offline analysis completed**.
This is a partial delivery of the approved end-to-end plan, not a completed B2
experiment or a claim of reliable risk-driven intervention.

## Execution identity and stop

- Source commit: `3cf84a4` (standing admission; already pushed).
- Standing reference: `USER_STANDING_END_TO_END_20261205`.
- Private root: `runs/phase2_autonomous/autonomous_20261205_fce132c5/`.
- Real run: `live_b2_20261205_001`; never overwritten or replayed.
- Worker 0 and Worker 1 each passed strict dedicated-key SSH identity, process
  ownership, original model-weight hashes, endpoint identity and one authenticated
  TLS `/v1/models` GET (HTTP 200).
- Current audited deployment: Worker 0 on physical GPU 0; Worker 1 on physical
  GPU 2. No service restart or resource reassignment occurred.
- Both runtime vLLM versions remain UNKNOWN. All new observations are engineering
  only, `research_dataset_eligible=false`; no formal identity PASS is claimed.
- Experiment operations: 2 SSH attempts, 2 models GETs, 11 completion requests;
  automatic retries 0, failover 0, new tunnels 0, remote writes/GPU modifications/
  vLLM modifications/Docker operations 0.

The first CP completed all three branches. Before CP 02 started, the new
preflight scheduler incorrectly rejected its exact wall reservation
`2695.734703824157` against a hardcoded `2695` limit. CP 01's actual frozen
reservation was `2694.978064827039`; rounding that candidate's duration into a
global cap was an implementation error. This was not a Qwen, TLS or task failure.
CP 02 made **zero** model requests. The original batch remains
`BLOCKED_OR_PARTIAL`; parent failed/closed, completed CP count 1, reserved usage 0.

The repair compares the required duration with the existing 3,600-second
identity lifetime and checks proof age plus the full CP duration. It does not
change any frozen CP, batch, provider or task budget. Tests cover all 12 exact
contract durations and an end-to-end Fake batch using the scheduled production
entry. This repair has **not** been rerun on the real services.

## Observed three-action result

Candidate `pilot_day4_01`, checkpoint
`cp_138eade3c4a7e5f7cd8663ecc35990b419e13b91`, Worker 1.
Each branch used its own original Restore; six hashes matched, original CP was
unchanged, first-input contract passed, Usage was complete and client pools closed.

| Action | Verifier y | Model requests | Joint tokens | Tools | Branch wall seconds |
|---|---:|---:|---:|---:|---:|
| CONTINUE | 1 | 4 | 8,255 | 3 | 15.3241 |
| REPLAN | 1 | 4 | 8,590 | 3 | 5.4047 |
| RETRY | 1 | 3 | 6,395 | 3 | 4.4169 |
| Total | — | 11 | 23,240 | 9 | 25.1457 |

Provider charges: prompt 22,811; completion 429; joint 23,240; provider wall
23.7278 seconds. CP Session wall 25.2326 seconds includes small inter-branch
overhead, so it is not identical to the sum of branch timers.

REPLAN vs CONTINUE: Rescue 0, Harm 0, Both Success 1, Both Failure 0.
RETRY vs CONTINUE: the same counts. Additional tokens: REPLAN +335; RETRY -1,860.
Under the frozen conditional-rate definitions, Rescue rate is undefined (zero
CONTINUE-failure denominator); Harm rate is 0/1. These are distinct from the
zero Rescue/Harm counts or joint rates of 0/1.
Different observed latency is not evidence of an intervention speedup from one CP.
Only **one** independent checkpoint/template is observed; paired confidence
intervals are undefined because there are insufficient template clusters.

The remaining 11 CP / 24 applicable branches are NOT_EXECUTED, not y=0 or
provider censoring. Nine RETRY NA are known from the frozen applicability plan;
this partial run did not emit nine executed NA receipts. No historical Pilot
result was reused. The older engineering Pilot's 23,225 tokens remain separate.

![Actual action costs](figures/recovery_bench_20261205/action_costs.svg)

## Historical Train model comparison (track A)

95 qualified primary CP, 48 templates, 85 success / 10 failure. Existing 18
audited decision features only; no new feature or v2 bit. Reused Day 4's exact
three-fold template memberships. Preprocessing fits each training fold only;
all predictions below are OOF. No Validation/Test labels, hidden fault metadata,
future tool calls, final answer or verifier outcome entered model features.

| Fixed model | Failure AUROC | Failure AUPRC | Brier | Log loss | TN / FP / FN / TP at .5 |
|---|---:|---:|---:|---:|---|
| Fold-train majority prior | .4629 | .0988 | .0944 | .3379 | 85 / 0 / 10 / 0 |
| Logistic, C=.1 | .6659 | .5367 | .0804 | .3048 | 85 / 0 / 10 / 0 |
| Random Forest | .8400 | .5502 | .1299 | .4144 | 71 / 14 / 2 / 8 |
| Gradient Boosting | .9276 | .7355 | .0572 | .1954 | 82 / 3 / 3 / 7 |

The majority model uses each fit fold's failure prevalence as its probability;
these differ across folds, so pooled OOF AUROC need not equal .5. No parameters,
folds, seeds or decision thresholds were searched.

Template-cluster bootstrap: 2,000 draws, seed 20261129, fixed OOF predictions,
no refit or redraw. AUROC 95% intervals: majority [.2092, .7517], LR [.3074,
.9785], RF [.5806, .9716], GB [.8008, .9923]. AUROC/AUPRC have 1,997 defined
draws and 3 one-class undefined draws each. These intervals are conditional on
the fixed folds and predictions; they do not include all model-training uncertainty.
Per-domain metrics, five calibration bins and all confusion matrices are saved.

**Interpretation:** GB ranks better in this historical exploratory comparison.
This does not remove the previously identified feature shortcuts or establish
generalization. There are only 10 failures. LR detects zero failures at the
predeclared .5 threshold; its ranking score alone does not validate a useful
intervention policy. RF's higher recall comes with 14 false alarms and worse
Brier/log loss. Do not cite the old AUROC=1.0 as valid evidence.

![OOF ROC and PR](figures/recovery_bench_20261205/roc_pr.svg)

![OOF calibration](figures/recovery_bench_20261205/calibration.svg)

Track B (old 95 + new qualified exploratory observations) is NOT_EXECUTED.
It is not a duplicate of track A. B2 CONTINUE labels were not added to old 95 or
used to replace historical labels. No exploratory record was promoted into the
formal Train release, and the 19 historical repeats are not independent rows.

## Fixed policies on observed support

Always CONTINUE, Always REPLAN, Static Rule, fixed LR risk policy (.5), and
observed-action Oracle were implemented. Risk uses the CP's OOF prediction from
a fit that excludes its entire template. For this CP LR risk is .2793; the risk
policy selects CONTINUE, Static Rule selects RETRY. All five policies have y=1
on their common observed support of **1/12 CP**. The other 11 are null/missing.
Oracle is an observed-action upper bound only. No unobserved counterfactual,
action utility model or tuned cost weight was invented.

This cannot establish risk-policy benefit, Rescue/Harm rates or cross-template
generalization. A completed approved frozen 12-CP batch is the next bounded
engineering dataset; a subsequent larger independent intervention cohort would
need its own design and power assessment. This report does not authorize it.

## Expansion preparation and outstanding work

The saved-case reader verifies the original Day 3 manifest, all 48 saved
TaskSpecs and all six task/prompt/fixture/expected/reference/fault hashes.
It rehydrates saved instances, never calls the template renderer. F4's exact
stale observation comes from its hash-verified original fixture, F5 remains
visible first-call no-progress, and the three internal F6 statuses remain private.
Distribution is unchanged: F0 15, F1 7, F2 7, F3 7, F4 1, F5 8, F6 3.

Old 48 template fold memberships and 24 new template assignments are frozen in
`audits/recovery_bench_oof_fold_manifest_v1.json` before new labels. New template
fold counts are 5 / 8 / 11; no seed/fold retries were performed to rebalance them.

**0/48 new Source attempts executed; no new CP/label exists.** The saved-case
reader and budget derivation are complete; the source-to-CONTINUE production
producer/session integration remains pending. No execution entry pretends that
the original design-only YAML is now a complete collector.

## Integrity, resources and approval boundary

All 167 nested Manifest member checks for the partial live run matched. A separate
77-file SHA-256 snapshot protects it against post-run changes. Raw stdout/stderr,
SSH logs, GET receipts, provider audits, branch results and quota/nonce evidence
remain private. Both owned SSH clients were reaped; owned proxy release was
verified. All three model clients closed. No remote process was stopped or changed.

The failed parent and standing-preflight nonces remain spent. The user's
end-to-end authorization §9 requires stopping when a real authorization cannot
safely continue within its batch. A fresh same-scope real batch therefore needs
a **new explicit attempt reference and finite budget**, a new Run, and the repaired
clean commit; this report grants none. It must not reuse or override the original
spent parent, alter historical results or automatically run the 48-task collection.

Historical Day 1 accidental Validation-summary exposure remains disclosed. This
analysis did not read Validation/Test labels; we do not claim the project has
never accessed Validation information.

## Artifacts and verification

Private analysis: `historical95_oof_20261205_003/` under the private root, containing
OOF predictions, preprocessing/model/fold audits, fixed final LR artifact,
Train lineage, paired/policy results, SVG/PNG figures, CSVs and Manifest. The first
offline analysis attempt was retained after a domain-name compatibility error;
the second run includes both historical catalog naming generations.

Test and final commit receipts are recorded in
`audits/recovery_bench_execution_state_v1.json` and the final daily report.
The final expanded paired-rate/action-metric output is separately published
locally under `paired_final_20261205_001/`; the earlier analysis files are intact.
No new real connection was made after the batch stopped.

The final offline run 003 records code hashes, package versions, Git state and
thread settings before fitting. Its fixed-model metrics/predictions exactly
match run 002; it was repeated for provenance, without parameter/fold changes
or selection. Run 002 and all prior evidence remain intact.
