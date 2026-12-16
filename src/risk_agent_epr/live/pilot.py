"""Outcome-blind, fixed-order engineering pilots with separate registrations."""
from __future__ import annotations

from dataclasses import asdict
import hashlib
from pathlib import Path

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.collection.final_answer_contract import wire_for_domain
from risk_agent_epr.integration.context import public_view
from risk_agent_epr.integration.fixtures import fixture_task
from risk_agent_epr.integration.proposal import prospective_task, public_tools
from .c6_offline import read
from . import d14, d15
from .d12_tasks import ROW_COUNTS, stress_instance
from .contracts import C10, D11, D11B, D12, D12R1, D13, D13B, D13C, D13CR1, D13CR2, D14, D15, D17, D18, D19, d13_protocol, stress_protocol, pilot_protocol, PARENT_LIMITS, PREFLIGHT_LIMITS, require, sha

AUDITS = Path("docs/phase2/audits")
HISTORY = Path("runs/phase2_p2_d10c10/p2_d10c10_20261214T085748Z_9867970e")
TEMPLATES = ("data_twostage_threshold_total", "data_dualpredicate_groupmean")
SIZE = 8
SEED = 20261214
D11_MANIFEST_SHA = "fb02ccfd12054889f6337ccafc3b5a78b332a3ad5915432e855a2ed84cb960f2"
D11_RESULTS_SHA = "68a79b2c954a0e8c51f2c24eba49d3138d05cd358dcb1162b7abecb3ac7d51d8"
D11B_MANIFEST_SHA = "5dfdd681d027be2e7c8fb1dc01f842b80b753a84fd606704d2fb8fee4102a416"
D11B_RESULTS_SHA = "9f843fb548f2ebe6f816d6bfce1636570cb509b8359e06871be2d04b4a96d352"
D12_MANIFEST_SHA = 'b7c5db776cb2749e018ee6a1e54bd7dcd8027d14e53b0007c135bb17d7cb43cf'
D12_STOP_SHA = '067c5a07039ca38a5a3c01b69f5c3b1bb043b4bf77c531d708bd22ccf17b3aa3'
D12R1_MANIFEST_SHA = "1b7b9b83d6917c0a1a747499242b64294a9546e36cd3203831bb317fb6e193ba"
D12R1_RESULTS_SHA = "6a91c684b5af90633916b4cc83dfbf8183aadb9afb188a4b001c77b4c2388267"
D13_MANIFEST_SHA = "aa4fe0b8a14f9d30d862ab6d40ba9a299dffc47460ef26445a5fedaeb931a642"
D13_RESULTS_SHA = "d022be0fac86a03a7cf47eadaca8a914bff1c64ec353454d9625a934fc3f5f89"
D13_ROWS = ROW_COUNTS * 2
D13B_ROWS = D13_ROWS + ROW_COUNTS
D13B_STARTED = 4
D13C_ROWS = D13B_ROWS[D13B_STARTED:]
D13C_STARTED = 1
# Both continuations retain the original D13-B positions, including missing cells.
D13CR1_STARTED = 1
SUFFIX_START = {D13C.stage: D13B_STARTED, D13CR1.stage: D13B_STARTED + D13C_STARTED,
                D13CR2.stage: D13B_STARTED + D13C_STARTED + D13CR1_STARTED}
D13C_BLOCKS = (SIZE - D13B_STARTED, SIZE, SIZE)


def suffix_blocks(stage: str) -> tuple[int, ...]:
    return SIZE - SUFFIX_START[stage], SIZE, SIZE


def input_rows(stage: str) -> tuple[int, ...]:
    if stage in SUFFIX_START:
        return D13B_ROWS[SUFFIX_START[stage]:]
    return {D13.stage: D13_ROWS, D13B.stage: D13B_ROWS, D14.stage: d14.ROWS, D15.stage: d15.ROWS, D17.stage: d15.ROWS, D18.stage: d15.ROWS}.get(stage, ROW_COUNTS)


def template_at(stage: str, slot: int) -> str:
    if stage in SUFFIX_START:
        return template_at(D13B.stage, slot + SUFFIX_START[stage])
    if stage == D13B.stage and slot > len(D13_ROWS):
        return TEMPLATES[1]
    return TEMPLATES[(slot - 1) % len(TEMPLATES)]


def pilot_size(stage: str) -> int:
    require(stage in (D11.stage, D11B.stage, D12.stage, D12R1.stage, D13.stage, D13B.stage, D14.stage, D15.stage, D17.stage, D18.stage, D19.stage, *SUFFIX_START), "pilot_stage")
    return 24 if stage == D19.stage else len(input_rows(stage))


def batch_limits(size: int) -> dict:
    return dict(tasks=size, sequential=True, attempts_per_slot=1, replacements=0,
                temporary_forward_ssh=1, identity_ssh=2*size, cpu_ssh=size, GET=size,
                weight_read_bytes=size*PREFLIGHT_LIMITS["weight_bytes"],
                **{k: size*v for k, v in PARENT_LIMITS.items()})


def checked_size(batch: dict) -> int:
    # No caller-supplied limit or partial roster may determine a batch size.
    if batch["stage"] == D19.stage:
        from .d19_roster import check
        check(batch)
        return 24
    size = pilot_size(batch["stage"])
    require(len(batch["roster"]) == size and canonical_hash(batch["batch_limits"]) == canonical_hash(batch_limits(size))
            and all(type(row["slot"]) is int and row["slot"] == i
                    for i, row in enumerate(batch["roster"], 1)), "pilot_size")
    if batch["stage"] in (D13.stage, D13B.stage):
        require(batch.get("input_row_counts") == list(input_rows(batch["stage"]))
                and batch.get("block_size") == SIZE
                and len({row["run_id"] for row in batch["roster"]}) == size
                and len({row["task"]["task_id"] for row in batch["roster"]}) == size, "pilot_d13_blocks")
    if batch["stage"] == D13B.stage:
        require(batch.get("replication_size") == len(D13_ROWS)
                and batch.get("focused_template") == "iexp_" + TEMPLATES[1]
                and all(r["task"]["template_id"] == "iexp_" + template_at(batch["stage"], r["slot"])
                        for r in batch["roster"]), "pilot_d13b_cohorts")
    stage = batch["stage"]
    if stage == D14.stage:
        d14.check_roster(batch)
    if stage in (D15.stage, D17.stage, D18.stage):
        d15.check_roster(batch)
    if stage in SUFFIX_START:
        start = SUFFIX_START[stage]
        blocks = suffix_blocks(stage)
        require(batch.get("input_row_counts") == list(input_rows(stage))
                and batch.get("original_slots") == list(range(start + 1, len(D13B_ROWS) + 1))
                and batch.get("block_sizes") == list(blocks)
                and batch.get("replication_size") == sum(blocks[:2])
                and batch.get("focused_template") == "iexp_" + TEMPLATES[1]
                and len({r["run_id"] for r in batch["roster"]}) == size
                and all(r["task"]["template_id"] == "iexp_" + template_at(stage, r["slot"])
                        and r["task"]["task_id"] == f"{D13B.namespace}_{template_at(stage, r['slot'])}_{r['slot'] + start:02d}"
                        for r in batch["roster"]), "pilot_d13c_suffix")
    return size


def verify_predecessor(root: Path) -> dict:
    from .c6_audit import audit_run
    report = root / AUDITS / "p2_d10c10_live_20261214_results.json"
    require(sha(report) == "08fde8b9f65aa94465379350ff0fd41f3d3423b49cbc08fac73f40a80771ab3f",
            "pilot_predecessor_summary")
    previous = read(report)
    audit = audit_run(root / HISTORY, expected_protocol=C10)
    require(audit["real_gate_pass"] and audit["inventory"] == previous["private_run_inventory"]
            and audit["accounting_totals"] == previous["accounting_totals"]
            and audit["verdict"]["raw_labels"] == {"CONTINUE": 1, "EPR": 1, "REPLAN": 0},
            "pilot_predecessor_gate")
    return audit["inventory"]


def instance(root: Path, slot: int, *, protocol=D11):
    require(pilot_protocol(protocol), "pilot_protocol")
    require(type(slot) is int and 1 <= slot <= pilot_size(protocol.stage), "pilot_slot")
    if protocol is D19:
        from .d19_tasks import instance as d19_instance, schedule
        return (*d19_instance(slot),schedule()[slot-1].seed)
    if protocol.stage in SUFFIX_START:
        return instance(root, slot + SUFFIX_START[protocol.stage], protocol=D13B)
    if protocol is D12R1:
        # The stopped batch had no admitted task. Preserve every frozen input.
        return instance(root, slot, protocol=D12)
    kind = template_at(protocol.stage, slot)
    n = 10000 + int(hashlib.sha256(f"{protocol.stage}|{SEED}|{slot}|v1".encode()).hexdigest()[:12], 16) % 90000
    task, contract = fixture_task(root, kind=kind, n=n, task_id=f"{protocol.namespace}_{kind}_{slot:02d}")
    if stress_protocol(protocol):
        counts = input_rows(protocol.stage)
        task = stress_instance(task, n, counts[slot - 1])
    if protocol in (D15, D17, D18):
        return task, contract, d15.configuration(*d15.SCHEDULE[slot-1]), n
    if protocol is D14:
        return task, contract, d14.configuration(d14.SCHEDULE[slot-1]), n
    # Keep the original injector, target, seed and public eligibility rule.
    _, _, fault, _ = prospective_task(root)
    return task, contract, fault, n


def expand(root: Path, manifest: dict, *, protocol=D11) -> None:
    """Replace the single task with a roster before hashing the proposal."""
    if protocol is D19:
        from .d19_roster import expand as d19_expand
        return d19_expand(root,manifest)
    source = root / AUDITS / "p2_d9_task_manifest.json"
    require(sha(source) == "881abd1484277fa6c1c6493afd8f32382ab3130120cd69dfdbca47faf98ebce1",
            "pilot_prior_roster")
    prior = read(source)["cases"]
    old = manifest.pop("task")
    ids = {c["task_id"] for c in prior} | {old["task_id"]} | set(manifest["excluded_historical_task_ids"])
    parameters = {c["instance_parameter_n"] for c in prior} | {old["instance_parameter_n"]}
    files = {c["hashes"]["fixture_hash"] for c in prior} | {old["fixture_hash"]}
    previous_batches = []
    if protocol is D11B or stress_protocol(protocol):
        previous_batches.append((D11, D11_MANIFEST_SHA))
    if stress_protocol(protocol):
        previous_batches.append((D11B, D11B_MANIFEST_SHA))
        manifest["input_row_counts"] = list(ROW_COUNTS)
    if d13_protocol(protocol):
        from .pilot_clock import clock_policy
        previous_batches.append((D12R1, D12R1_MANIFEST_SHA))
        manifest.update(input_row_counts=list(input_rows(protocol.stage)), block_size=SIZE, preconnect_clock=clock_policy())
    if protocol is D13B or protocol.stage in SUFFIX_START:
        previous_batches.append((D13, D13_MANIFEST_SHA))
        manifest.update(replication_size=len(D13_ROWS), focused_template="iexp_" + TEMPLATES[1])
    if protocol.stage in SUFFIX_START:
        from .pilot_analysis import D13B_MANIFEST_SHA, D13C_MANIFEST_SHA
        previous_batches.append((D13B, D13B_MANIFEST_SHA))
        if protocol in (D13CR1, D13CR2):
            previous_batches.append((D13C, D13C_MANIFEST_SHA))
        if protocol is D13CR2:
            from .pilot_analysis import D13CR1_MANIFEST_SHA
            previous_batches.append((D13CR1, D13CR1_MANIFEST_SHA))
        start = SUFFIX_START[protocol.stage]
        blocks = suffix_blocks(protocol.stage)
        manifest.pop("block_size")
        manifest.update(original_slots=list(range(start + 1, len(D13B_ROWS) + 1)),
                        block_sizes=list(blocks), replication_size=sum(blocks[:2]))
    if protocol in (D14, D15, D17, D18):
        design = d15 if protocol in (D15, D17, D18) else d14
        if protocol in (D15, D17, D18):
            from .pilot_analysis import D14_MANIFEST_SHA
            previous_batches.append((D14, D14_MANIFEST_SHA))
        if protocol in (D17, D18):
            from .pilot_analysis import D15_MANIFEST_SHA
            previous_batches.append((D15, D15_MANIFEST_SHA))
        if protocol is D18:
            from .pilot_analysis import D17_MANIFEST_SHA
            previous_batches.append((D17, D17_MANIFEST_SHA))
        from .pilot_clock import clock_policy
        from .pilot_analysis import D13B_MANIFEST_SHA, D13C_MANIFEST_SHA, D13CR1_MANIFEST_SHA, D13CR2_MANIFEST_SHA
        previous_batches.extend([(D12R1, D12R1_MANIFEST_SHA), (D13, D13_MANIFEST_SHA), (D13B, D13B_MANIFEST_SHA),
                                 (D13C, D13C_MANIFEST_SHA), (D13CR1, D13CR1_MANIFEST_SHA), (D13CR2, D13CR2_MANIFEST_SHA)])
        manifest.update(input_row_counts=list(design.ROWS), block_sizes=[design.BLOCK, design.BLOCK],
                        input_index_sha256={D17: d15.D17_INPUTS_SHA, D18: d15.D18_INPUTS_SHA}.get(protocol, design.INPUTS_SHA),
                        preconnect_clock=clock_policy(), **design.controls())
    for archived, expected in previous_batches:
        require(sha(root/archived.manifest) == expected, "pilot_prior_manifest")
        archived_roster = read(root/archived.manifest)["roster"]
        if archived is D13B:
            archived_roster = archived_roster[:D13B_STARTED]
        elif archived is D13C:
            archived_roster = archived_roster[:D13C_STARTED]
        elif archived is D13CR1:
            archived_roster = archived_roster[:D13CR1_STARTED]
        for row in archived_roster:
            previous = row["task"]
            ids.add(previous["task_id"])
            parameters.add(previous["instance_parameter_n"])
            files.add(previous["fixture_hash"])
        manifest["excluded_historical_task_ids"] = sorted(ids)
    roster = []
    size = pilot_size(protocol.stage)
    for slot in range(1, size + 1):
        task, contract, fault, n = instance(root, slot, protocol=protocol)
        fixture = canonical_hash([asdict(f) for f in task.files])
        require(n not in parameters and fixture not in files and task.task_id not in ids, "pilot_collision")
        ids.add(task.task_id)
        parameters.add(n)
        files.add(fixture)
        view = public_view(contract.public_task, public_tools(contract), "NOT_YET_CAPTURED")
        config = manifest["evaluator_only_fault"]
        expected_fault = (config["configurations"][slot-1] if protocol in (D15, D17, D18) else
                          config["configurations"][d14.SCHEDULE[slot-1]] if protocol is D14 else config["configuration"])
        require(view.goal_kind in ("DUAL_PREDICATE_MEAN", "FILTERED_TOTAL_COUNT")
                and task.split.value == "train" and fault == expected_fault,
                "pilot_domain_or_fault")
        task_spec = dict(task_id=task.task_id, template_id=task.template_id, domain=task.domain.value,
                         split=task.split.value, public_goal=task.prompt, instance_parameter_n=n,
                         task_spec_hash=canonical_hash(task_to_dict(task)), fixture_hash=fixture,
                         answer_contract_hash=contract.digest, public_task_view_hash=view.view_hash,
                         fault_config_hash=canonical_hash(fault), source_fault_public_input=False,
                         template_seen_before=True, new_instance_not_independent_template_test=True)
        roster.append(dict(slot=slot, run_id=f"{manifest['run_id']}_{slot:02d}", task=task_spec,
                           tool_schema_hash=canonical_hash(wire_for_domain(task.domain, contract)),
                           prompt_hashes={**manifest["prompt_hashes"],
                                          "source_goal": hashlib.sha256(task.prompt.encode()).hexdigest()}))
        if protocol in (D15, D17, D18):
            roster[-1]["filter_index"] = fault["call_indices"][0]
        if protocol in (D14, D15, D17, D18):
            roster[-1]["fault_type"] = fault["fault_type"]
    manifest.pop("tool_schema_hash")
    manifest.pop("prompt_hashes")
    manifest["entry"].update(confirmation_scope="one_fixed_batch_shared_infrastructure",
                             module="risk_agent_epr.live.pilot_host.run")
    manifest.update(batch_id=manifest["run_id"], roster=roster, parameter_seed=SEED,
                    batch_limits=batch_limits(size),
                    analysis_unit="same checkpoint, paired verified binary labels only",
                    analysis_plan_sha256=sha(root / f"docs/phase2/p2_{protocol.namespace}_pilot.md"),
                    batch_stop="Stop on infrastructure, authorization, identity, evidence, cleanup or quota failure. "
                               "Keep audited task failure, abstention and no eligible CP without replacement.")

    if protocol in (D14, D15, D17, D18):
        design.check_inputs(root, manifest)
        from .pilot_delegation import CONTROLS
        previous = read(root / {D18: D17, D17: D15, D15: D14, D14: D13CR2}[protocol].manifest)
        changed = {"prompt_hash"} if protocol in (D17, D18) else design.controls()
        require(all(manifest[k] == previous[k] for k in CONTROLS if k not in changed),
                protocol.namespace + "_changed_controls")
    if d13_protocol(protocol):
        previous = read(root/{D13: D12R1, D13B: D13, D13C: D13B, D13CR1: D13C, D13CR2: D13CR1}[protocol].manifest)
        if protocol.stage in SUFFIX_START:
            skipped = {D13C: D13B_STARTED, D13CR1: D13C_STARTED, D13CR2: D13CR1_STARTED}[protocol]
            for old_item, new_item in zip(previous["roster"][skipped:], roster, strict=True):
                require(old_item["run_id"] != new_item["run_id"]
                        and {**old_item, "run_id": new_item["run_id"], "slot": old_item["slot"] - skipped}
                        == new_item, "pilot_d13c_input_changed")
        require(all(manifest[k] == previous[k] for k in (
            "budget", "model", "evaluator_only_fault", "source_eligibility", "prompt_hash", "verifier",
            "execution_order", "checkpoint", "proposed_grant_validity_seconds", "inference_policy",
            "renderer_limits", "connection_limits", "identity_requirements", "candidate_schema_base_hash",
            "preconnect_clock")), "pilot_d13_changed_controls")

    if protocol is D12R1:
        from .pilot_clock import clock_policy
        require(sha(root/D12.manifest) == D12_MANIFEST_SHA, "pilot_stopped_manifest")
        old_batch = read(root/D12.manifest)
        for old_item, new_item in zip(old_batch["roster"], roster, strict=True):
            require(old_item["run_id"] != new_item["run_id"]
                    and {**old_item, "run_id": new_item["run_id"]} == new_item, "pilot_r1_changed_input")
        require(all(manifest[key] == old_batch[key] for key in (
            "budget", "batch_limits", "input_row_counts", "model", "evaluator_only_fault", "source_eligibility",
            "execution_order", "verifier", "checkpoint", "proposed_grant_validity_seconds", "inference_policy",
            "renderer_limits", "connection_limits", "identity_requirements", "candidate_schema_base_hash")),
            "pilot_r1_changed_protocol")
        manifest.update(preconnect_clock=clock_policy(), stopped_batch_sha256=D12_STOP_SHA,
                        original_analysis_sha256=sha(root/"docs/phase2/p2_d12_pilot.md"))
        require(manifest["original_analysis_sha256"] == old_batch["analysis_plan_sha256"], "pilot_changed_analysis")


def select(batch: dict, run_id: str) -> dict:
    """Derive one parent input. Every live grant binds the entire original batch file."""
    require("slot" not in batch and batch["batch_id"] == batch["run_id"], "pilot_batch_required")
    rows = [row for row in batch["roster"] if row["run_id"] == run_id]
    require(len(rows) == 1, "pilot_unlisted_run")
    row, = rows
    require(run_id == f"{batch['batch_id']}_{row['slot']:02d}", "pilot_slot_binding")
    return {**batch, **row, "private_output": batch["private_output"] + "tasks/" + run_id + "/"}
