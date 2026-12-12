# P2-D10-C6 Remote Renderer R1 — 2026-12-12

## Objectives

Implement the approved server-side CPU renderer architecture from C6
`568baffd3678ad960743d0dfc4e9fbfea1ddda81`. Remove local renderer transfer and
local Transformers/Tokenizers/Torch installation from R1 admission. Preserve
the original task, fault, prompts, Candidate Schema, Validator, Verifier,
outcome labels and model budgets. The actual terminal confirmation remains
mandatory before production Parent/Nonce/Run creation.

## Local Environment Work

Branch: `exp/p2-d10c6-remote-r1`, created from the exact reviewed C6 HEAD. The
initial worktree was clean. No reset, rebase, stash, clean, history overwrite,
external Recovery-Bench edit, Docker operation or dependency download occurred.
The existing local `.venv` runs the Agent/SDK; it does not load the remote model
or require the server's renderer packages.

The existing private environment bootstrap was located at
`/home/three/.config/risk-aware-smolagents/codex-project-env.sh`, mode 0600.
Loading it was checked using presence/readability/TLS-context validation only;
no API key, its hash or Authorization header was printed. This check issued no
network request. The file and keys are outside the Git delivery.

## Remote Environment Work

The user explicitly approved one independent CPU-only SSH acceptance after five
separate offline suites, and a future Gate limit of three SSH attempts
(identity=2, persistent CPU renderer=1), with GET=1. There is no reconnect or
retry. CPU acceptance creates no production Parent, Nonce, Checkpoint or real
Agent Run and performs no HTTP/model request. The one actual CPU-only acceptance passed; its results are recorded below. Simulations were not substituted for it.

## Work Completed

### Architecture and production entry

R1 has a distinct registered protocol, namespace, Manifest, Acceptance, grant
schema, terminal confirmation text and CLI. C4 and C6 local-renderer defaults
remain supported. Historical C4/C5/C6 reports, manifests, receipts and labels
are preserved byte-for-byte; modified historical source is checked against its
original Git blobs. C5's 46 historical members/16 protected files and C4's
125-file/seven-manifest inventory remain authoritative.

The R1 entry is `scripts/run_p2_d10c6_remote_r1.py`, defaulting to plan. Its live
host validates the ready artifacts and secure local environment, prints the
complete scope and one-shot consumption warning, then reads the exact user line
from `/dev/tty`. It retains the actual in-memory Witness through grant creation
and execution. No JSON, flag, copied old grant or Agent-written terminal input
can replace that required event.

Parent initialization still consumes approval, nonce and run claims before
formal preflight. Subsequent failures cannot reuse those claims. No production
claim was made as part of this implementation or CPU acceptance.

### Persistent CPU meter

`RemoteMeterLease` owns one SSH client for the entire Gate. The reviewed SSH argv
source is hash-bound to C5 evidence; strict host key, public-key-only auth,
ConnectionAttempts=1 and disabled forwarding remain enforced. The remote
program is supplied with `python -I -B -u -c`, leaving stdin available for JSONL.

The remote session has one supervisor and one reused Tokenizer child process.
The supervisor enforces deadlines, watches the worker, limits child RSS to
2 GiB, and reaps only its own child. The child loads the existing Qwen2Tokenizer
once and renders every measurement afresh. There is no production wire-to-count
lookup cache. A single in-flight RPC and reader thread enforce session, sequence,
request ID and response pairing; duplicate, malformed, missing, oversized or
unsolicited frames invalidate the channel. Raw stdout, stderr and structured
request/response evidence are retained privately.

The pinned target environment is the audited C5 environment: worker-0,
Qwen/Qwen3-8B, Python 3.12.16, Transformers 5.22.2, Tokenizers 0.23.3,
Jinja2 3.1.6 and vLLM metadata 0.34.0. The actual loaded class, four tokenizer
assets, template, content format and package metadata/init hashes are checked.
Worker ownership/PID/start ticks and boot identity are observed. Formal Gate
startup additionally requires equality to the new challenge-bound Worker proof.
These are authenticated SSH/current-process observations, not an independently
signed Server Attestation.

The CPU program uses the successful C5 rendering settings: string content,
actual embedded chat template, `add_generation_prompt=True`, token IDs returned
as a flat list, no thinking, local files only, and trust_remote_code=false. It
also checks rendered-text encoding equals the returned token IDs. The first
12 calibration results must match both historical Token counts and Token-ID /
rendered-text hashes. New probes use the current PlanGenerator for the dynamic
Candidate Tool Schema and separately test Final Answer.

### Window protection, budgets and isolation

The original `wire_input`, order-sensitive `render_hash` and ContextMeter window
predicate are reused. Nested tool-key order is preserved across JSONL. Every
Source, CONTINUE, Candidate, Final Answer and REPLAN request is measured before
SDK delegation; `_send` checks the actual HTTP body's hash and fixed generation
parameters and compares actual Provider prompt usage with the measured count.
Messages, Evidence, Obligations and the original/dynamic tool schemas are never
truncated to fit a protocol frame.

An ordinary valid count above 6656 remains a ContextBlocked abstention. RPC,
identity, program, usage or audit failures abort the Parent and preserve null
labels; they cannot become a REPLAN fallback. The remote adapter validates RPC
results outside the base ContextMeter exception wrapper so transport failures
remain infrastructure failures. The existing controlled-dispatch hook checks
Parent health before each EPR business tool operation.

Source → CONTINUE → EPR → REPLAN still uses one new Source checkpoint, separate
restores, SDK clients, agents, runtimes, workspaces, SQLite files and native
budgets. The shared meter contains no business execution or mutable branch
Evidence state. Source cost is inherited and counted once. Existing Source
eligibility, Final Answer ActionStep/request numbering and all nine original
Verifier checks remain unchanged. All outputs remain research_dataset_eligible=false.

| Resource | R1 limit |
|---|---:|
| Formal identity SSH / GET | 2 / 1 |
| Formal persistent CPU SSH | 1 |
| Formal SSH total | 3 |
| Startup + calibration | 150 seconds, within existing preflight allowance |
| Per measurement | 5 seconds, also bounded by remaining phase/task wall |
| Calibration / live / total measurement RPC | 17 / 21 / 38 |
| Request / response / stderr limit | 2 MiB / 64 KiB / 1 MiB |
| Renderer CPU threads / child RSS | 1 / 2 GiB |
| Model requests / joint Tokens / business tools / Agent Steps | 19 / 118432 / 20 / 26 |
| Task wall / native parent wall | 900 / 15450 seconds |
| Prompt / output reserve / safety margin / window | 6656 / 1024 / 512 / 8192 |

EPR retains its two existing inspection locations for Candidate and Final Answer.
Consequently a Gate can have up to two additional CPU RPCs beyond its model
request count. They are recorded separately and do not charge model requests,
Joint Tokens, tools or Steps. Physical elapsed time remains chargeable. The
original full-weight identity scan is retained in the two-command preflight;
the new CPU process never reads tensor weights.

### CPU-only safety and cleanup

No vLLM API, model generation, GPU command, CUDA initialization, package install,
download or persistent server configuration mutation is part of the renderer.
The successful C5 guards are reused, including its necessary read-only
`ldconfig -p` and `/dev/null` allowances. Non-temp writes, network operations,
model-library imports and weight-file reads are rejected. Cache/temp paths are
limited to the session-owned temporary directory and bytecode writes are disabled.

Normal shutdown requires a closed frame confirming child reaping and temp removal,
SSH exit=0/public-key authentication, and cleanup of only the owned Windows proxy.
All available finalizers are attempted with CandidateAuditFailure preserving
Primary and Secondary Exceptions. Missing cleanup confirmation keeps the Gate
blocked. No second SSH may be opened to repair a failed channel.

## Files Changed

| Files | Purpose |
|---|---|
| `live/c6_remote_protocol.py` | Shared strict JSONL and identity/measurement validation |
| `live/c6_meter_program.py` | Actual supervised CPU Tokenizer program |
| `live/c6_remote_meter.py` | SSH ownership, reader, quotas, adapter and cleanup |
| `live/c6_remote_spec.py` | Pinned C5 evidence, 12 historical jobs and five new/boundary probes |
| `live/c6_remote_proposal.py`, `live/c6_remote_host.py` | Independent R1 proposal/readiness/grant and real terminal host |
| `live/c6_remote_tests.py`, `live/c6_remote_audit.py` | Five test ledgers and RPC/HTTP/identity reconciliation |
| Existing admission/contracts/preflight/provider/runner/audit modules | Small protocol-family and ownership integration |
| User-confirmation module | R1 event scope in the existing in-memory registry |
| New R1 preparation/run scripts and schema | Default-safe entry, separate CPU acceptance, new artifacts |
| `tests/test_p2_d10c6_remote_r1.py` | 63 pre-frozen protocol, resource and native integration tests |

`live/` paths above are under `src/risk_agent_epr/`. Local export/prepare modules
are retained for historical compatibility and are not called by R1. Candidate
Schema, Validator, Updater, ExpansionVerifier, EPR prompts and Evidence semantics
are unchanged.

## Artifacts Generated

New R1 artifacts use `docs/phase2/audits/p2_d10c6_remote_r1_*`; private test and
CPU evidence stay under `runs/phase2_p2_d10c6_remote_r1_offline/` and
`runs/phase2_p2_d10c6_remote_r1_CPU/`. Large JUnits, raw messages, SSH logs,
checkpoints and environment/renderer assets are not uploaded to Git.

## Commands and Tests

The authoritative collection is frozen before execution and has separate
Main 481, Provider Audit 16, C5 regression 141, C6 regression 91 and Remote R1 63
node-ID lists. Each has its own JUnit, command receipt and hashes. Earlier failed
development attempts remain separate; they are not combined into final evidence.

Remote tests include real local subprocess/pipe supervision against an explicitly
fake Tokenizer and owned dummy worker: normal cleanup, worker exit, asset change,
attempted network/weight read/non-temp write rejection. These are synthetic safety
tests, not actual Qwen Tokenizer calibration. No real network is allowed by the
offline runner.

The independent real CPU audit is a separate receipt, never pooled into JUnit.
It requires all five suites first and consumes its one approved SSH allowance
with an exclusive local claim. That claim is not a production Nonce. The same
CPU-audit command cannot silently reconnect or run again under this authorization.

## Test Results

| Independent suite | Tests | Failures / Errors / Skipped |
|---|---:|---|
| Main | 481 | 0 / 0 / 0 |
| Provider Audit | 16 | 0 / 0 / 0 |
| C5 regression | 141 | 0 / 0 / 0 |
| C6 regression | 91 | 0 / 0 / 0 |
| Remote R1 | 63 | 0 / 0 / 0 |

Public test receipts, exact frozen node IDs, all five JUnit hashes, the seven
scenario counts and executed delivery-check commands are in
`../audits/p2_d10c6_remote_r1_test_results.json`. The public CPU summary is
`../audits/p2_d10c6_remote_r1_cpu_summary.json`. The user handoff is
`../p2_d10c6_remote_r1_authorization_request.md`.

All five final independent suites passed: Main 481, Provider Audit 16, C5
regression 141, C6 regression 91 and Remote R1 63. Every JUnit reports zero
failures/errors/skips. The seven original C5 scenario statuses/counts and their
raw evidence passed reconciliation. The final freeze SHA-256 is
`bdb02e7db14b0fb28f7dbf317e4543881e679e64d35572de3711038ae490a19b`.
The code content tested matches source freeze
`5fc7837e8c2f0db2469677a41761532bd4a5b9ac`.

The independent real CPU-only audit passed on its one authorized SSH attempt:
`20261212T144539Z_7abd2234`, elapsed 106.8626 seconds. All 12 historical counts,
Token-ID hashes and rendered UTF-8 hashes exactly matched C5. New probes measured
4209 Tokens (new wire), 4180 (current dynamic Candidate Schema), and 4185
(Final Answer). Actual boundary inputs rendered to exactly 6656 and 6657;
the former satisfies the unchanged window predicate and the latter is blocked.
These are probe measurements, not future Gate prompt-size constants.

The observed Worker process identity still matched C5's historical process:
`a956d18d3735c4cf3b939840a0080f95297788d17e9d5647276ea318bec29b0e`.
The R1 tokenizer identity is
`d2add2c7dc6ae02ac0065022f95f085282faaf629052325ff3708a6309b2dcac`.
The frozen CPU program SHA-256 is
`0d8971a5bddfee1d90757626f86a4375a0aa7b593085f25f385519aa8fe91eaf`.
The private CPU audit receipt SHA-256 is
`8bd3c5e7acd166d6d330754d16157257db338e82caa4146c878660a785fe016d`.

The close frame confirmed all 17 responses, child reaping, temporary directory
removal, no primary/secondary errors, successful SSH exit/public-key auth, and
owned proxy release. HTTP/Qwen/GPU operations, dependency downloads, production
Nonce claims and real Agent Runs were zero. Compileall, staged/working diff
checks, schema validation and sensitive-file checks passed. The existing anyio
pytest rewrite warning remained a warning, not a failure/error/skip.

Earlier development freezes/runs remain separately stored. They exposed a probe
schema-wrapper mistake, a phase-construction clock guard, a synthetic Provider
usage mismatch and misuse of the full typed-tool helper for a single Candidate
probe. These were repaired and the final five groups rerun from one fresh frozen
source set; no real SSH was used during those failures.

## Acceptance Checklist

- Five independent frozen suites must have zero failures/errors/skips.
- Seven original C5 E2E scenarios must retain exact status/count/evidence checks.
- R1 native Mock integration must retain original nine-check success and isolation.
- Real CPU acceptance must recompute 12 histories and five probes/boundaries.
- Every actual model send must have a matching identity-bound CPU measurement.
- Existing C4/C5/C6 artifacts, checkpoints and null labels remain unchanged.
- No production grant or Run is created before the actual terminal event.

## Known Issues / Remaining Work

The inherited Manifest `adapter_entry.shipped_cli` describes the original
offline EPR adapter. R1's production entry is the separate `entry.CLI` field,
`scripts/run_p2_d10c6_remote_r1.py`, with default `plan` and an actual TTY
confirmation for `live`; it does not call the historical export/prepare CLI.

Formal Gate is deliberately not executed by Codex on behalf of the user's actual
terminal event. An interrupted or failed CPU acceptance consumes its one attempt;
any subsequent remote attempt requires a new user authorization. Readiness never
permits auto retry, model failover, a second Candidate or label rewriting.

## Future Gate Runbook

Only after new R1 Acceptance is ready and committed, the user can execute in WSL:

```bash
cd /home/three/projects/risk-aware-smolagents
source /home/three/.config/risk-aware-smolagents/codex-project-env.sh
.venv/bin/python scripts/run_p2_d10c6_remote_r1.py --mode live
```

The script checks the current clean HEAD, source freeze, new Manifest and CPU
evidence, then prints the exact confirmation line. The user must personally
enter it. Parent initialization consumes the authorization once. Two current
identity SSH commands and one verified GET precede the third persistent CPU SSH;
that new process recalibrates before Source. Run output is limited to the one
proposed `runs/phase2_p2_d10c6_remote_r1/<run_id>/` directory. Existing C6 pending
files and old grants cannot authorize this entry.

Audit after a completed authorized run:

```bash
.venv/bin/python scripts/audit_p2_d10c6_run.py <actual-R1-run-directory>
```

The auditor checks sealed files, original labels, new RPC/HTTP counts, the
2+1 SSH allocation, one GET, original native costs, Source counted once,
checkpoint/restore integrity, Final Answer accounting and cleanup. A raw paired
completion alone is insufficient for Gate PASS. No research conclusion or
multi-task batch follows automatically.

## Status: CONDITIONAL PASS

`C6_REMOTE_R1_READY_AWAITING_ACTUAL_TERMINAL_CONFIRMATION`.

The local-renderer blocker is resolved for R1 by real server-side dynamic CPU
acceptance. Formal Source/CONTINUE/EPR/REPLAN has not started. The final user
terminal event is still outstanding. Historical C6 remains unchanged; its old
BLOCKED report is not rewritten.

## Git Commit

Source freeze: `5fc7837e8c2f0db2469677a41761532bd4a5b9ac`. It is bound in the new R1 Manifest/Acceptance. The later artifact/delivery commit is reported in the final response, without a self-hash cycle.
