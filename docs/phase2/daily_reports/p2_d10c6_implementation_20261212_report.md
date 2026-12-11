# P2-D10-C6 implementation — 2026-12-12 (Asia/Shanghai)

## Objectives

Implement the reviewed C6 compatibility changes and offline tools on the C5
baseline. Prepare an auditable entry for one future Source → CONTINUE → EPR →
REPLAN gate. This delivery does not authorize renderer transfer or a real gate.

## Local Environment Work

Repository: `/home/three/projects/risk-aware-smolagents`. Development branch:
`exp/p2-d10c6-single-task`. Baseline:
`14247836f17d46bdaf0fe6b4f38c84d90ce1ddc4`. The initial worktree was clean.
No reset, stash, clean, rebase, history replacement, Docker change or dependency
download was performed. Offline tests use the existing project `.venv`.

## Remote Environment Work

None. No SSH, HTTP GET/POST, Qwen request, GPU operation, vLLM mutation, production
Nonce, real Parent or real Run was created. Test parents, checkpoints and clients
are explicitly synthetic and use fixture ledgers and MockTransport.

## Work Completed

### A. C5 provenance

C5 final manifest SHA-256:
`051c937df0e0b15ed8d3d772461c1032dea2d0c39bedb1e48f76aec771ead570`.
The verifier checks all 46 member blobs against the immutable C5 commit, all 16
protected working files, and the C4 inventory (125 files, seven manifests, root
`ffd81a394ba2622d5cc49765434b3857144909aff964121a152e65fe7e01c51b`).
C6 source edits are compared with their C5 Git blobs rather than pretending the
working files still equal the historical source hashes. C4/C5 original reports,
checkpoints, manifests and C4 EPR `y=null` remain unchanged.

### B. Entry and confirmation

`GateProtocol` registers separate C4 and C6 paths; the C4 defaults remain intact.
The C6 terminal host validates local readiness before requesting the exact
confirmation line from `/dev/tty`. The host issues a new event identifier and
retains the actual in-memory witness through grant creation and `execute_live`.
The CLI accepts no grant JSON, approval flag, witness JSON or scope override.
Negative-event tests never issue a positive production witness. The positive
host-chain test substitutes both grant and execution factories with mocks.

The live chain is:

`run_from_terminal → validate_readiness → actual terminal event →
c6_grant_from_trusted_user_event → open_c6_parent → SinglePreflight →
accept_preflight → SingleTaskRunner.run`.

Parent construction consumes approval, nonce and run claims before remote
preflight. A partial claim failure is non-reusable and gets a sibling failure
receipt with claim progress. Primary and available secondary exceptions survive
combined claim/audit failures. A later preflight failure requires new review and
new authorization. Local readiness checks grant no remote permission.

### C. Dynamic context measurement

The C5 CPU lookup remains historical-only and is not selected by C6. Live C6
requires a prepared isolated Python environment, exact tokenizer bundle,
runtime file inventory, interpreter digest, pinned profile, preparation receipt,
12 exact historical calibrations and a newly generated wire probe.

Every Source, CONTINUE, EPR Candidate, EPR Final Answer and REPLAN request is
measured from actual messages, typed original/dynamic tools, tool choice, model,
template kwargs and output reserve. The Provider consumes one admission per
actual send and compares the final wire hash. Generation parameters and ordinary
stop sequences have separate exact checks. Unknown usage retains conservative
reservations; prompt usage disagreement stops the parent. New wires do not reuse
4199 as a constant. Admission remains `prompt + 1024 + 512 <= 8192`.

Runtime hashes are checked at admission. Subsequent sends check file identities,
membership, profile/bundle hashes, versions and interpreter identity, without
rehashing many gigabytes of unchanged libraries for every tool step. Added or
changed files and unexpected package symlinks are rejected. This is local account
integrity, not a tamper-proof runtime or independent server attestation.

### D. Fresh worker preflight

C6 inserts a read-only context collector in each of the existing two
challenge-bound remote programs, before their time stamp and stdout emission.
The original full weight scan, refresh, strict host key checks, time checks,
strict TLS GET and worker ownership checks remain authoritative. The collector
checks four tokenizer assets, embedded effective template, declared class,
active PID's content-format log, context window and package metadata/init files.
Resolved aliases are deduplicated, addressing the historical vLLM `UNKNOWN`
metadata alias issue. Files must predate the active process and stay stable while
read; atime is excluded from identity comparisons.

Expected current identity: worker-0; Qwen/Qwen3-8B; vLLM 0.34.0; Transformers
5.22.2; Tokenizers 0.23.3; Jinja2 3.1.6; Qwen2Tokenizer; string content; window
8192. The current proof must agree with the local historical profile and remain
unchanged between prepare and refresh. C5 SSH observations are historical
continuity evidence, never independent signed Server Attestation.

Formal preflight remains SSH ≤ 2 and GET ≤ 1, with no retry or failover. The four
tokenizer files total 15,881,072 bytes per phase, 31,762,144 for both phases.
No model generation is part of preflight. Evidence lifetime checks are not
relaxed to accommodate a slow full weight scan.

### E. Frozen experiment

| Binding | Value |
|---|---|
| Task | d10c_data_twostage_threshold_total_001 |
| Task spec | 3f9c7034a1a2b6a569db16a99f79aca6632c62244d0f278a2c9e8cd0e5e877ba |
| Fixture | 64e3766c0d1d8f30b24d42eca679f74e751af9b1ddffeee1d671df5d85a410ad |
| Fault | 2637550be4f6bd87ef055e954124894fc66872255335cd44b7ab1ca5700703c7 |
| Answer contract | 8919b2c944915ae511cd139f350e64d511abde673c4c928ee2e7560f04cf0743 |
| Public view | 14bca2510a043e9798e7c01f32a26c118fcd5268872cce6eb1824598da1e9256 |
| Original tools | de1ce8e6d584441c1bc4f7a27e4a32b315ee4feeb5efd0c7498b86b791e68b3f |
| Candidate base | 53f73b3335f04cfa8e7dcbfd47b5e83f4c12918a386833f489b2b47ce48a8309 |
| Verifier | d8dea47734f0fc5bc80ce09154a47da859e3b891969022fe05e35253d2bd3cea |
| Generation | 355df2b53c6d53dc947fa5132a01a85dacb09b60d25e2104634b81ff774992bf |
| Seeds | task 20261209; fault 20261210; generation 20261118 |

Task parameters, F2_API_503 at the first eligible `read_csv`, temperature 0,
output 1024, no thinking, Candidate Schema, Validator and ExpansionVerifier are
unchanged. The C5 planning prompt is retained. The proposal derives bindings
from actual code/history; this table is descriptive, not an authorization input.

### F. Source and branches

The public unfinished-boundary sampler is unchanged. After Source, a separate
parent receipt requires the actual first `read_csv` F2 event, a visible 503 and
the captured prefix hash matching the sealed checkpoint. If ineligible, stop
with `NO_ELIGIBLE_CHECKPOINT`; never force a tool, replace a task or resample.

CONTINUE → EPR → REPLAN each restore the same new checkpoint using separate
agent, recorder, runtime, SDK client, session, workspace and SQLite inode. Source
cost is inherited as a floor and counted once. EPR admits at most one Candidate
and one Final Answer request, five controlled business tool attempts and seven
incremental steps. A known context/truncation/candidate rejection abstention can
settle before the independent REPLAN; an integrity, cleanup, identity, accounting
or unknown-usage failure aborts the parent.

Parent limits: 19 requests, 118432 joint tokens, 20 tool attempts, 26 steps and
900 task seconds. Source: 3/27648/3/3/90. Source plus each branch outer bounds:
9/50000/8/10/300. Native request reservation remains 8192+1024=9216; exact usage
settles only when known. Full preflight plus task native wall cap stays 15450.

### G. Artifact and authorization binding

The source freeze commit F binds all current code, tests, fixtures, schemas and
configuration. A later artifact commit H contains the C6 manifest, acceptance
and report. Admission requires F to be an ancestor of H and checks each frozen
Git blob, current dependency digest, separate JUnit receipts and node ID freeze.
The future grant binds final HEAD H, manifest SHA, F, task/fault/worker/model,
actions/order/budgets, dynamic renderer scope and a unique run. No self-hash cycle
or historical authorization reuse is permitted.

Run name rule: `p2_d10c6_single_YYYYMMDDTHHMMSSZ_<8 hex>`. A proposed identifier
does not create a real Run directory. Actual approval reference and production
nonce are created only after a future exact terminal event and ready admission.

### H. Executable runbook and dependencies

Current safe commands, in the repository root:

```bash
.venv/bin/python scripts/run_p2_d10c6_single_task.py
.venv/bin/python scripts/prepare_p2_d10c6_renderer.py
.venv/bin/python scripts/prepare_p2_d10c6_admission.py validate --freeze runs/phase2_p2_d10c6_offline/final_v2_20261212/freeze/freeze.json --tests runs/phase2_p2_d10c6_offline/final_v2_20261212
```

After separate renderer preparation review only, the user may run from an actual
WSL terminal:

```bash
.venv/bin/python scripts/prepare_p2_d10c6_renderer.py --mode prepare
```

That tool opens one separately authorized SSH session, inventories the imported
renderer distributions/dependency closure and four tokenizer assets, then waits
for an exact second confirmation of the inventory hash and actual byte count.
It exports regular package/asset files, never model weights, vLLM, drivers,
secrets or arbitrary remote directories. Torch's CPU import can require native
libraries; the actual inventory may be large and must be reviewed. Extraction
rejects traversal, links, duplicates, unexpected files, size/hash disagreement
and incomplete transfer. It clones the local environment into an isolated
preparation directory, rejects version conflicts, invokes no pip/network, then
performs real local calibration. Only its own helper/temp/process resources may
be cleaned up; there is no reconnect or retry.

Prepare output: `runs/phase2_p2_d10c6_prepare/renderer_<UTC>_<suffix>/`.
The scope is published only after successful calibration and transport cleanup.
Python/ABI/version conflicts or missing dependency metadata remain BLOCKED and
require a separately reviewed remedy; the tool does not silently install or
change versions.

After a real renderer is ready, generate and review a new C6 proposal and its
offline acceptance with `prepare_p2_d10c6_admission.py build`, using the prepared
interpreter, existing frozen test evidence, a source freeze commit and
`--renderer-scope <scope.json>`. This delivery writes `.pending.json` proposal and
acceptance files, leaving the canonical ready paths vacant. A future approved
renderer can therefore produce ready artifacts without overwriting the pending
record. All artifact writes are exclusive; subsequent revisions must use new
versioned paths. Do not delete evidence to rerun a build. The pending record is
not a live application.

Only after that separate live review, with `RISK_AGENT_API_KEY` and
`RISK_AGENT_CA_BUNDLE` already set securely, the reviewed prepared interpreter
may run `scripts/run_p2_d10c6_single_task.py --mode live`. It prints the full
scope/HEAD/manifest/reference and the one-time consumption warning, then reads
the actual confirmation. No secret values are printed. TLS/hostname validation
stays enabled. The formal preflight is still mandatory after asset preparation.

Run output: `runs/phase2_p2_d10c6_prospective/<proposed_run_id>/`. Read-only audit:
`<prepared-python> scripts/audit_p2_d10c6_run.py <run-directory>`.
Audit failure returns nonzero; it never rewrites outcomes. Resource failures
stop the parent and retain primary/secondary failure evidence.

Dependency order: C5 immutable provenance → C6 code/tests freeze → four separate
offline suites → isolated renderer export/calibration → ready proposal/acceptance
review → actual terminal event → one-shot claims → current two-SSH/one-GET proof
→ Source eligibility → three independent branches → strict gate audit.

### I/J. Acceptance and limits

Offline compatibility success does not mean live readiness. Missing renderer,
identity mismatch, window/render/hash failure, nonzero/missing JUnit evidence,
dirty or changed code, stale proof, unavailable secrets/CA, or reused run/grant
blocks live admission. No new real Gate is requested in this delivery.

C6 PASS requires EPR `VERIFIED`, y=1, exact nine original Verifier checks all
true, successful Final Answer dispatch and native step integrity, three original
valid labels, actual Source eligibility, isolated restores, unchanged checkpoint,
matching native/provider/parent totals and complete cleanup. A raw paired-run
completion or even semantic y=1 with a Final Answer contract failure is
insufficient. Context block, truncation, parse/Validator failure and integrity
censoring keep their original null semantics. The auditor never changes labels.
All results remain `research_dataset_eligible=false`; a single task establishes
engineering behavior only. A synthetic audit PASS is explicitly not a real gate
PASS.

Actual SSH export, prepared environment compatibility, current Worker preflight
and real Qwen behavior have not been tested here. These are explicit outstanding
requirements, not replaced by Mock results or C5 historical measurements.

## Files Changed

| Files | Purpose / verification |
|---|---|
| `live/contracts.py`, `live/c6_proposal.py` | C6-only protocol, immutable C5 verification, frozen proposal; old C4 regression |
| `live/admission.py`, `intervention/user_confirmed_admission.py` | New witness/grant scope, pre-nonce readiness, partial-claim audit; negative and combined-failure tests |
| `live/preflight.py`, `live/c6_preflight.py`, `live/c6_remote_identity.py` | Same two commands with current tokenizer/runtime evidence; fake challenge transport and read-only collector tests |
| `live/provider.py`, `live/c6_renderer.py` | Five-role window/send/usage checks and local runtime seals; 6656/6657, tampered wire, mismatch tests |
| `live/runner.py`, `live/c6_results.py`, `live/c6_audit.py` | Source eligibility, inherited source cost, strict gate audit and failure receipts; full native Mock pipeline |
| `live/c6_host.py`, `scripts/run_p2_d10c6_single_task.py` | Actual controlling-terminal host; non-TTY, negative event, mocked same-process witness tests |
| `live/c6_export.py`, `live/c6_prepare.py`, `scripts/prepare_p2_d10c6_renderer.py` | Separate finite renderer preparation; safe bounded archive and collector tests; actual transfer NOT RUN |
| `live/c6_offline.py`, `live/c6_validation.py`, `scripts/prepare_p2_d10c6_admission.py`, `scripts/audit_p2_d10c6_run.py` | Frozen separate ledgers, pre-nonce readiness and read-only result audit; corrupt/missing receipt matrix |
| `schemas/p2_d10c6_live_admission_v1.schema.json`, `tests/test_p2_d10c6.py` | C6-only schema and 91 pre-frozen tests; no Candidate/Validator/Verifier change |

Paths beginning `live/` above are under `src/risk_agent_epr/`; intervention is
under `src/risk_agent/`. C5 source abstractions ContextMeter, BranchBudget,
CandidateAuditFailure, ResultRecorder and outcomes are reused.

## Artifacts Generated

Final receipt/hash index, frozen collections, pending proposal/acceptance and
delivery manifest are in `docs/phase2/audits/p2_d10c6_*`. Large JUnits, traces,
fixture SQLite/checkpoints and failed development attempts remain private under
`runs/phase2_p2_d10c6_offline/`; they are not pooled, rewritten or committed.

## Commands and Tests

Final commands and receipts are recorded in the C6 test-results JSON. Each suite
has its own actual command, JUnit hash and receipt hash. Revised code invalidates
the old freeze; earlier attempts are retained separately. Compileall and
`git diff --check` are also required before delivery.

## Test Results

All four final independent suites passed with zero failures, errors and skips:

| Suite | Passed | JUnit SHA-256 |
|---|---:|---|
| Main | 481 | fd6267a2858f0b9d1075e32f848e59eaaee347ebeb43efd2b4920dd50dbfda9f |
| Provider Audit | 16 | f7656fc7d97a911c8561b13e5dc63f5acafc3b56974afbf428264090125edc62 |
| C5 regression | 141 | ddca4f3449d4119e5ebc91033f409806c9f7fce7b321be56ab5e794b568796de |
| C6 new | 91 | 62170db62b0e08243293a490674ee74e5f835c525036fcbb555f6886fe306289 |

Authoritative pre-execution node ID freeze:
`1bd5631f2a6150c45a40eeeaaf60166915b3a93b633538750b8c7e9a6c305a3f`.
The seven C5 E2E scenarios passed raw evidence/state/count verification. C6's
new native Mock pipeline independently passed Source eligibility, full EPR,
Final Answer accounting, all nine original Verifier checks, isolation and the
strict read-only audit. Known truncation/rejection settled before REPLAN;
unknown usage and EPR send-integrity failures stopped the parent without resend.
`compileall -q src tests scripts` and staged/working `git diff --check` passed.
The pytest processes reported an existing plugin rewrite warning (anyio);
this was a warning, not a failure/error/skip.

The `final_v2_20261212` collection alone supplies these receipts; earlier freezes
and runs were retained separately. The first development run failed 11/68 tests
(proposal test field and ordinary stop-field admission) and was not reused as
final evidence. Later additions caused new freezes and full final reruns. The
source content tested before the source commit exactly matches the Git blobs in
F `bd7bd2b40008af7acfc280b0f082017b9aade04e`. See
`p2_d10c6_offline_test_results.json` for commands, receipt hashes and validation.

## Acceptance Checklist

- Historical C4/C5 evidence is verified from files and Git blobs.
- No algorithm, task, fault, label, Candidate Schema, Validator or Verifier change.
- No increase to SSH/GET/model/token/tool/step/wall budgets.
- Separate pre-frozen 481/16/141/91 test ledgers; zero failure/error/skip required.
- Actual live readiness remains blocked until real dynamic renderer calibration.
- A new real Gate remains separately reviewed and terminal-confirmed.

## Known Issues / Remaining Work

The project environment lacks the required Transformers, Tokenizers and Torch
stack and complete tokenizer bundle. Preparing the real isolated renderer
requires the separately approved asset operation. Then a versioned ready proposal
and acceptance need review before any real Gate. The pending v1 proposal must not
be mistaken for that authorization.

## Status: BLOCKED

C6 real Gate is BLOCKED on renderer preparation and separate live review. Offline
compatibility is reported independently in the final test-results artifact.
C5's historical final status is unchanged.

## Git Commit

Source freeze F: `bd7bd2b40008af7acfc280b0f082017b9aade04e`, recorded in the pending C6 manifest/acceptance and test-results JSON.
The subsequent artifact commit H is reported in the delivery response; a future
grant must bind the then-reviewed final HEAD, never a placeholder.
