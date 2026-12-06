# Recovery-Bench reproducibility

Date: 2026-12-05. Local Python 3.12, existing project `.venv` and fixed SDKs.

Update, 2026-12-06: the newly authorized complete B2 is finished. Its separate
[report](daily_reports/p2_d6_b2_retry_20261205_01_report.md) records 12 CP / 27
branches / 9 NA, 98 model requests and engineering-only eligibility. The earlier
failed run below remains immutable. At that B2 delivery boundary, no 48-task Source collection had yet started; subsequent runs are recorded below.

## Offline evaluation

Optional plots: install `requirements-plotting.lock` inside the project venv.
This delivery preserved openai 3.52.0, smolagents 1.26.0, numpy 2.5.5,
scikit-learn 1.9.1 and joblib 1.6.0; no system or remote dependency changed.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  .venv/bin/python scripts/analyze_recovery_bench.py \
  --output runs/phase2_autonomous/new_unique_analysis \
  --batch <private-production-b2-directory>/batch_results.json --plots
```

This script never creates an API client. Without `--batch`, all action outcomes
are explicitly missing. Mock or earlier Pilot outcomes cannot substitute for a
new real batch. Outputs are exclusive. The evidence holder needs original Train
proof/manifests, Day 3 saved cases and Day 4 folds. The Git clone alone does not
reconstruct private observations; missing evidence fails closed.

## Fixed inputs and methods

- Dedicated Train proof:
  `runs/phase2_validation_stage_a/validation_stage_a_20261128_32d73e67/train_proof.json`,
  SHA `04c30487e661cd378c3375efd995ae71a6f6a9dc14f287944b1097eb0a350472`.
  Its historical directory name does not authorize reading Validation labels.
- Original 95 primary rows only. The existing qualified reader verifies source
  manifests, chains and decision-time provenance while loading data; it does not
  rerun the historical semantic 95/96-Checkpoint applicability/Restore audit.
- Old fold file SHA
  `50f77f15d6b5f924b1cec33a0e4655226dc4e2be7a8c9d6ab9055f2946a3d3b3`.
  New 24-template memberships are published before any expansion labels exist.
- Existing FormalPreprocessor: fit-fold constants, median imputation, scaling and
  fixed category encoding; exactly 18 original features.
- Fixed LR C=.1/L2/lbfgs/2000 iterations; RF 300/depth4/leaf5/balanced; GB
  100/depth2/leaf5/learning_rate=.05. Seed 20261128; numerical threads 1.
- Failure-positive metrics, .5 threshold, five uniform calibration bins;
  2,000 template bootstrap draws, seed 20261129, no refit or undefined redraw.
- Final LR all-Train artifact is separate from OOF performance and policy proof.

Outputs: summary, predictions, folds, fold_manifest, Train lineage, final LR
joblib, paired results, policy results, track-B state, nine SVG/PNG charts, CSVs
and Artifact Manifest. Raw data and model artifacts remain private.

## Production and saved expansion boundaries

Live B2 uses the original production B0, consumed batch, single-CP Session,
LiveProductionAdapter and existing Agent engine. No temporary loop bypasses
single-CP admission. Standing preflight enforces durable 62 SSH/62 GET caps;
UNKNOWN is a sealed engineering exception, not a global identity bypass.

The December 5 batch is failed/closed after CP 01. Repaired code is not a new
live success; its consumed authorization cannot be reused. This refers to
`live_b2_20261205_001`, not the separately approved, fully completed
`live_b2_20261205_002_9f2ee24c` at execution commit `a37f777`.

For paired analysis without refitting any historical model, use
`scripts/analyze_frozen_b2.py` with the immutable existing OOF manifest digest.
It verifies inputs and preserves NA/null outcomes, reuses template OOF risk,
and writes paired success/cost bootstrap, policy replay and provenance.
The exact command is in the new complete B2 report. It performs zero network
requests and numerical model fits; it cannot run Source collection.

`load_saved_cases` verifies the original 48 saved TaskSpecs and fault commitments.
It renders no replacement and supplies no Python reference plan to Qwen. This is
the saved input contract for the separately versioned exploratory producer.
Source + independent CONTINUE share 10 requests / 50,000 tokens / 12 tools /
900 seconds per task. The multi-point producer was accepted offline at
`b431a98b2df2224dd6cdba01f8c72f20f5ed96fd`, under Manifest
`76791b6d7467ea5a7a001656dde04ce5ebd8995cac460a6d6f5f18d1012ddc8f`.

The separately authorized live Run `exploratory_expansion48_20261206_001`
stopped before Source: one successful read-only Worker-0 SSH identity/weights
inspection, then one authenticated GET attempt to `https://localhost:8000/v1/models`
failed with TCP `ECONNREFUSED`. No TLS handshake, HTTP response, Qwen generation,
Source, CONTINUE or Checkpoint was observed. Worker-1 was not attempted.
All 48 tasks remain NOT_ATTEMPTED; success rates and Rescue/Harm are undefined.
The batch is failed, both quota journals are stopped, and its three consumed
parent/run/preflight claims cannot be reused. The HTTP pool, SSH process and its
owned Windows TCP proxy were released. There was no automatic retry or service change.

Private raw evidence is sealed beneath
`runs/phase2_exploratory_collection/exploratory_expansion48_20261206_001/`.
Derived local exception/integrity audit is separate under
`runs/phase2_exploratory_execution_audit/exploratory_expansion48_20261206_001/`.
The public report and machine-readable 48-task status inventory contain no raw
credentials or trajectories. Restoring the communication path and a new explicit
batch authorization are required for another live attempt; no resume is implied.

The analysis audit hook denies sockets and restricts child commands to local
read-only Git/font/platform inspection. Tests and integrity receipts are in the
latest daily report. Public charts summarize data; individual feature rows and
trajectories are not uploaded.

## Subsequent user-directed expansion attempt

After independently restoring the local forwarding path, the user instructed
continuation. A new approval reference ending `_20261206_02` and a new Run
`exploratory_expansion48_20261206_002` were consumed at `bbf05a7`; production
code/configuration matched the frozen b431a98 implementation and Manifest.
The previous Run and consent were not reused.

This batch stopped at task 26 under the UTC authorization gate. It saved 65 CPs
from 26 Source attempts, with 25 independently restored CONTINUE outcomes;
22 task slots remain unattempted. Usage is 169 model requests, 397,027 prompt +
8,033 completion = 405,060 joint tokens and 144 tool attempts. Outcome labels,
including the last censored null, remain unchanged. The pipeline CLI returned
normally with JSON status BLOCKED_OR_PARTIAL; shell exit 0 is not a PASS gate.

Offline evidence shows five negative UTC response intervals with positive
monotonic latency; task 26 stopped after only 1.95 monotonic seconds. Its capture
UTC precedes the just-received response UTC. Exact issue/check UTC was not logged,
so preserve that limitation when attributing the rejection to clock rollback.

The current SDK maps FinalAnswerTool's public `any` answer to wire `string`.
Reconstruction matches all 169 recorded wire Schema hashes, while all 48 TaskSpecs
require native object results. The 22 final-answer tool responses use strings;
three other CONTINUEs end at budget exhaustion. Therefore the raw 0/25 verifier
pass rate is not an unqualified semantic capability result. Do not JSON-decode
and relabel historical outcomes, merge them into Train95 or fit a new risk model.

See the new partial report, machine-readable task inventory and blocked,
unapproved intervention budget proposal. Any time-source or answer-codec fix
needs an offline review, versioned freeze and new experiment authorization.

## December 7: completed v3 exploratory collection

Run `exploratory_expansion48_20261207_001` used frozen commit
`53b078e8a5150c34014707cc9000f3a8d71eea2a`, Manifest
`53a16666fce7d19b5e34d0a185972061d6a1be36d7f12c6d2073e683bb75b12f`.
The user's new direction followed delivery of v3 and was recorded as a new
same-scope batch; no consumed v2 session or result was reused.

48 Source attempts, 48 primary CONTINUE starts, 113 CPs / 24 templates;
45 completed verifier failures and 3 unlabelled safety vetoes. Engineering PASS,
research eligibility false. Source+C shared the original task budget.
300 real SDK requests used 663,906 joint tokens and 252 tool attempts.
The two strict SSH inspections and authenticated GETs passed; all owned batch
clients/processes were released and the existing external tunnel was preserved.

All 300 actual wire schema hashes match the native-JSON profile; one final answer
was a native object, while 36 remained strings. Eight branches exhausted budget.
Do not decode/relabel these historical results or interpret zero strict successes
as a general model capability estimate. No risk model was trained.

The new grant is completed and closed. `--mode plan` remains offline; a generic
rerun of the command in the report cannot reuse its approval reference/nonce.
Future candidate intervention budgets are proposed only and require profile
compatibility review plus separate authorization. No RETRY/REPLAN was executed.

See the [full batch report](daily_reports/exploratory_expansion48_20261207_001_report.md),
[results](audits/exploratory_expansion48_20261207_001_results.json), and
[unapproved proposal](audits/exploratory_expansion48_20261207_001_intervention_proposal.json).
Eight additional read-only evidence tests passed; the frozen production code and
previous 392-test acceptance were not changed or rerun.
