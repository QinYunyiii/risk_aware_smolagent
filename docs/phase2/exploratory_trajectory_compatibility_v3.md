# Exploratory trajectory compatibility v3

Status: OFFLINE_IMPLEMENTED_NOT_LIVE_AUTHORIZED. Cohort: exploratory_expansion48_v3.

This release supersedes the active v2 production entry. The v2 config, Manifest,
acceptance receipt, raw runs and labels remain historical records. Its pinned
source is reproducible from b431a98b2df2224dd6cdba01f8c72f20f5ed96fd; the active
working tree now implements v3 and is not a valid v2 execution checkout.

## Scope and unchanged contracts

The same saved 48 Train tasks / 24 templates, worker bindings, prompts, reference
fixtures, faults and original ExpansionVerifier are reused byte for byte.
The v2 public sampling triggers and four-Checkpoint maximum are unchanged.
One Source attempt and one independent primary CONTINUE per task; late CPs share
that suffix. No RETRY/REPLAN, no merging into Train95, no research eligibility.

Per task: 10 model requests, 50,000 joint tokens, 12 tool attempts, 900 seconds;
context 8192, completion 1024, timeout 120. Batch: 480 requests, 2,400,000 joint
tokens, 576 tools, 50 SSH / 50 authenticated GET, 7500 seconds preflight,
50,700 seconds whole batch. No extra credit, retry or failover.

## Authorization clock

Each new task anchors timezone-aware local UTC and monotonic time once. Effective
UTC advances by monotonic elapsed time and accepts only forward wall corrections.
Backward wall corrections are recorded without moving effective UTC backward.
Every check durably records raw UTC, projected/effective UTC and monotonic time.
Missing/unwritable evidence, invalid UTC or monotonic regression fails closed.
The original issued_at <= effective_now < expires_at check and independent task /
batch monotonic deadlines remain enforced. Forward UTC jumps can expire a grant
sooner. This is process-local elapsed-time continuity, not trusted external time.
No system clock change, extra validity tolerance, restart/resume or nonce reset.
Preflight identity / certificate validity retains its independent strict checks;
this repair does not bypass stale or future identity evidence.

## Actual wire schema

Only new-cohort SDK model instances receive a scoped serializer. The installed
SDK maps FinalAnswerTool.inputs.answer.type=any to wire string. v3 removes that
lossy wire type constraint, retaining the description, required answer property
and all other tool schemas. An unconstrained JSON Schema value accepts native
JSON objects, arrays, scalars and null, matching the original public any intent.
No strings are decoded into objects after generation; the original strict typed
Verifier still rejects a string where a task requires an object.
The adapter checks the full actual outgoing tools against the expected scoped
serialization before dispatch. Source, restored CONTINUE and zero-send restore
probes use the same profile. No global SDK patch or three-action Runner change.
Manifest, cohort/experiment ID and deterministic CP IDs distinguish this release;
old CPs or results cannot be imported into the new branch admission.

## Execution boundary

The new Manifest and matching offline acceptance receipt must be frozen along
with a clean commit before a fresh explicit batch approval. Neither consumed v2
grant can authorize v3. Old failed/partial runs must never be resumed or relabeled.
Default CLI remains a zero-network plan. Positive fixtures are offline test oracles
and cannot be passed into a production session.
