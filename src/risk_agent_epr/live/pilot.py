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
from .d12_tasks import ROW_COUNTS, stress_instance
from .contracts import C10, D11, D11B, D12, D12R1, d12_protocol, pilot_protocol, PARENT_LIMITS, PREFLIGHT_LIMITS, require, sha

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
    require(type(slot) is int and 1 <= slot <= SIZE, "pilot_slot")
    if protocol is D12R1:
        # The stopped batch had no admitted task. Preserve every frozen input.
        return instance(root, slot, protocol=D12)
    kind = TEMPLATES[(slot - 1) % len(TEMPLATES)]
    n = 10000 + int(hashlib.sha256(f"{protocol.stage}|{SEED}|{slot}|v1".encode()).hexdigest()[:12], 16) % 90000
    task, contract = fixture_task(root, kind=kind, n=n, task_id=f"{protocol.namespace}_{kind}_{slot:02d}")
    if protocol is D12:
        task = stress_instance(task, n, ROW_COUNTS[slot - 1])
    # Keep the original injector, target, seed and public eligibility rule.
    _, _, fault, _ = prospective_task(root)
    return task, contract, fault, n


def expand(root: Path, manifest: dict, *, protocol=D11) -> None:
    """Replace the single task with a roster before hashing the proposal."""
    source = root / AUDITS / "p2_d9_task_manifest.json"
    require(sha(source) == "881abd1484277fa6c1c6493afd8f32382ab3130120cd69dfdbca47faf98ebce1",
            "pilot_prior_roster")
    prior = read(source)["cases"]
    old = manifest.pop("task")
    ids = {c["task_id"] for c in prior} | {old["task_id"]} | set(manifest["excluded_historical_task_ids"])
    parameters = {c["instance_parameter_n"] for c in prior} | {old["instance_parameter_n"]}
    files = {c["hashes"]["fixture_hash"] for c in prior} | {old["fixture_hash"]}
    previous_batches = []
    if protocol is D11B or d12_protocol(protocol):
        previous_batches.append((D11, D11_MANIFEST_SHA))
    if d12_protocol(protocol):
        previous_batches.append((D11B, D11B_MANIFEST_SHA))
        manifest["input_row_counts"] = list(ROW_COUNTS)
    for archived, expected in previous_batches:
        require(sha(root/archived.manifest) == expected, "pilot_prior_manifest")
        for row in read(root/archived.manifest)["roster"]:
            previous = row["task"]
            ids.add(previous["task_id"])
            parameters.add(previous["instance_parameter_n"])
            files.add(previous["fixture_hash"])
        manifest["excluded_historical_task_ids"] = sorted(ids)
    roster = []
    for slot in range(1, SIZE + 1):
        task, contract, fault, n = instance(root, slot, protocol=protocol)
        fixture = canonical_hash([asdict(f) for f in task.files])
        require(n not in parameters and fixture not in files and task.task_id not in ids, "pilot_collision")
        ids.add(task.task_id)
        parameters.add(n)
        files.add(fixture)
        view = public_view(contract.public_task, public_tools(contract), "NOT_YET_CAPTURED")
        require(view.goal_kind in ("DUAL_PREDICATE_MEAN", "FILTERED_TOTAL_COUNT")
                and task.split.value == "train" and fault == manifest["evaluator_only_fault"]["configuration"],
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
    manifest.pop("tool_schema_hash")
    manifest.pop("prompt_hashes")
    manifest["entry"].update(confirmation_scope="one_fixed_batch_shared_infrastructure",
                             module="risk_agent_epr.live.pilot_host.run")
    manifest.update(batch_id=manifest["run_id"], roster=roster, parameter_seed=SEED,
                    batch_limits=dict(tasks=SIZE, sequential=True, attempts_per_slot=1, replacements=0,
                                      temporary_forward_ssh=1, identity_ssh=2*SIZE, cpu_ssh=SIZE, GET=SIZE,
                                      weight_read_bytes=SIZE*PREFLIGHT_LIMITS["weight_bytes"],
                                      **{k: SIZE*v for k, v in PARENT_LIMITS.items()}),
                    analysis_unit="same checkpoint, paired verified binary labels only",
                    analysis_plan_sha256=sha(root / f"docs/phase2/p2_{protocol.namespace}_pilot.md"),
                    batch_stop="Stop on infrastructure, authorization, identity, evidence, cleanup or quota failure. "
                               "Keep audited task failure, abstention and no eligible CP without replacement.")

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
