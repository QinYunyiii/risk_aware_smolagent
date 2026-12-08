# D9.1 time evidence and continuation amendment v2 — offline proposal

Only clock evidence binding changes. Original D9 action semantics, Checkpoint
sampling, public features, TaskSpec/Fixture/Prompt/Verifier, order, model settings,
Worker-0, Source/branch budgets and cohort hard limits remain unchanged.
Historical V1 evidence and results keep their original meaning and hashes.

## Clocks and trusted boundary

`separated_identity_time_evidence_v2` binds an independently new evidence ID and
fresh challenge to the exact request/binding and actual reviewed SSH program.
Remote fields are stamped after the original ownership/file/weight checks using
kernel boot ID, worker PID/start ticks, UTC and `time.monotonic_ns()`. Boot ID and
PID/start identity must remain consistent. No NTP/Chrony command is authorized:
sync status and remotely reported offset/uncertainty are explicitly UNKNOWN.

The local controller records UTC and monotonic at issue/receive, local boot and
process clock domain. Anchor UTC once to that controller's monotonic timeline;
the resulting anchored timeline is NOT externally certified UTC. Preserve raw
wall samples and their correction from that timeline; do not rename raw wall
timestamps or infer drift from them. A forward raw wall correction can shorten
deadlines; a backward correction cannot extend them.

A correctly authenticated fresh challenge response proves its remote event is
inside the local send/receive causal bracket. If remote UTC is W and the local
anchored UTC bracket is [S,R], derive remote-minus-anchored-local offset
interval [W-R,W-S]; its width is the entire bracket, not guessed half-network
latency. Absolute UTC accuracy remains UNKNOWN. This is a per-event bound, not
proof the offset or wall clock stayed constant between requests.

Require both local request order and same-boot remote monotonic order. UTC
comparisons use the explicitly mapped intervals on the SAME anchored reference;
overlap, unknown offsets, different reference domains or missing clocks yield
`CLOCK_ORDER_UNVERIFIABLE`. Never directly compare remote raw UTC with local raw
UTC, add a fixed 2.14-second allowance, use file mtime, or claim NTP synchronization.

Within a live controller process, repeatedly validate sealed receipts without
resubmitting them. Submission consumes persistent new D9.1 nonce/evidence claims,
including rejected attempts. A restarted controller cannot resurrect that
session. V1 records lack the challenge/boot/monotonic fields and are NOT upgraded.

## Identity and expiry

Reapply the original collector, actual program SHA, stdout SHA, strict SSH,
release, weight snapshot/hash, CA, process/ownership and configuration checks.
The original `validate_pair` V1 API is preserved for historical consumers.
V2 admission uses an explicit local-time proof source and conservative earliest
challenge-send bound; it does not pretend this is remote scan completion time.

Freshness remains at most600 seconds, lifetime3600 and minimum remaining3000.
Take the larger elapsed age from local monotonic and any forward UTC correction.
The earliest full-scan challenge send bound includes its whole RTT: a slow scan
whose uncertainty cannot prove freshness is rejected, even if its remote
completion wall time looks recent. Do not weaken this for throughput.

The V2 packet producer and identity-admission verifier are tested with Mock.
No live transport/continuation execution entry is enabled by this stage. A
future authorized continuation must share this clock domain with all session
deadlines, persist actual send/receive samples, and retain the existing TLS,
SafetyGuard, ReplayGuard and Runner. A standalone pure clock result is not
sufficient to authorize a model request.

## Continuation cohort and accounting

Keep exact original manifest rows21–48. Task21 had an SSH preflight but zero
Source/GET/model requests; it is an unstarted Source, not permission to reuse the
old failed nonce. New Run, new authorization, new challenge and new batch nonce
are mandatory. Existing20 tasks and all their60 action checks are immutable.

Retain the failed parent's unused full-group reservation as separately labelled
safety margin. It is neither actual usage nor silently reclaimed capacity.
New child caps are original total minus actual usage minus retained reservation,
rounded DOWN. Old charged plus new caps cannot exceed any original global cap.
Reserve a full pairing before each Source and stop before a task that cannot fit;
do not force a partial action group. NA and Safety Veto remain null labels.

Budget feasibility is part of authorization, not a checkbox: 28 residual tasks
need5 new preparations and33 SSH under the original6-per-epoch rule. Only4
scans/31 SSH remain. No V1 scan is converted into V2; no epoch is enlarged, probes
combined, or budget increased without a separately reviewed change. Accordingly
the full28 request is BLOCKED, even though the clock implementation passes
offline tests. At most24 tasks can pass preflight within the old remaining
limits; only6 full worst-case groups fit the conservative execution reserve.
These are different bounds, not a promise24 or28 will finish.

## Approval boundary

The manifest/config are `PROPOSED_NOT_APPROVED_NOT_EXECUTABLE`; a proposed nonce
is not an issued grant. Do not invoke old D9 CLI with modified bindings, loop
around admission, rerun completed tasks, switch Worker, restart services, train,
or execute a real check. Keep `research_dataset_eligible=false`, runtime UNKNOWN.
Generate one reviewable request showing this blocker, commit/push the offline
work, then stop. Full28 cannot honestly be approved under the unchanged limits.
