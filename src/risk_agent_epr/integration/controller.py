"""Outcome-blind order, separate original branches and EPR, one CP pairing."""
from __future__ import annotations

import hashlib
import json
import random
import time

from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.collection.day5_gate import checkpoint_inventory
from risk_agent.intervention.model_backed_runner import write_json
from .context import public_view
from .harness import run_original, admit_offline
from .branch import run_epr
from .outcomes import summarize
from .budget import LIMITS

ORDER_SEED = 20261209


def frozen_binding(checkpoint, contract):
    payload = json.loads((checkpoint.checkpoint_path/"agent/agent_state.json").read_text())["payload"]
    # Public schema proxy, no tools/Agent/environment construction required.
    from types import SimpleNamespace
    tools = [SimpleNamespace(**{k: t.get(k) for k in ("name", "description", "inputs", "output_type", "output_schema")}) for t in payload["tool_registry"]]
    view = public_view(contract.public_task, tools, checkpoint.checkpoint_id)
    manifest = json.loads((checkpoint.checkpoint_path/"manifest.json").read_text())
    return dict(task_spec_hash=canonical_hash(task_to_dict(checkpoint.task)), source_prefix_hash=payload["next_model_input_hash"],
        checkpoint_hash=canonical_hash(checkpoint_inventory(checkpoint.checkpoint_path)), six_hashes=manifest["hashes"],
        restored_first_input_hash=payload["next_model_input_hash"], public_task_view_hash=view.view_hash,
        answer_contract_hash=contract.digest, base_tool_schema_hash=canonical_hash(payload["tool_registry"]),
        source_budget=manifest["runtime_state"]["budget_state"], generation=payload["model"]["generation"],
        paired_budget_hash=canonical_hash(dict(source=manifest["runtime_state"]["budget_state"], outer_limits=LIMITS)))


def run_fake_pair(*, root, directory, checkpoint, contract, client_factory, seed=ORDER_SEED):
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    binding = frozen_binding(checkpoint, contract)
    order = ["CONTINUE", "REPLAN", "EPR"]
    random.Random(seed).shuffle(order)
    results, clients, retained = [], [], []
    before = checkpoint_inventory(checkpoint.checkpoint_path)
    for action in order:
        client = client_factory(action)
        admit_offline(client, checkpoint.task)
        if any(client is c or client.client is c.client for c in clients):
            raise PermissionError("branch_client_or_session_shared")
        clients.append(client)
        started = time.monotonic()
        if action == "EPR":
            result = run_epr(root=root, directory=directory/"EPR", checkpoint=checkpoint, contract=contract, client=client)
            retained.append(result.pop("_retained", None))
        else:
            result = run_original(root=root, directory=directory/action, checkpoint=checkpoint, contract=contract, client=client, action=action)
            retained.append(result.pop("_retained", None))
        result["recovery_latency_seconds"] = time.monotonic()-started
        result["pair_binding"] = binding
        result["paired_budget_hash"] = binding["paired_budget_hash"]
        if result["status"] == "INFRASTRUCTURE_CENSORING" and not result.get("initial_hashes"):
            results.append(result)
            break
        if result.get("initial_hashes") != binding["six_hashes"]:
            raise ValueError("branch_initial_hashes_not_pairable")
        if result["baseline_next_input_hash"] != binding["restored_first_input_hash"]:
            raise ValueError("branch_restored_input_not_pairable")
        if result.get("context_hashes", {}).get("public_task_view_hash", binding["public_task_view_hash"]) != binding["public_task_view_hash"]:
            raise ValueError("branch_public_task_view_not_pairable")
        if results and result["initial_budget"] != results[0]["initial_budget"]:
            raise ValueError("branch_remaining_budget_not_fair")
        results.append(result)
        if not result.get("source_unchanged") or result["status"] == "INFRASTRUCTURE_CENSORING":
            break
    def distinct(key):
        values = [r.get(key) for r in results]
        return all(v is not None for v in values) and len(set(values)) == len(results)
    isolation = dict(complete=len(results) == 3, initial_state_equal=all(r.get("initial_hashes") == binding["six_hashes"] for r in results),
        source_unchanged=checkpoint_inventory(checkpoint.checkpoint_path) == before,
        unique_workspaces=distinct("workspace"), unique_sqlite=distinct("sqlite_inode"),
        unique_clients=len({id(c) for c in clients}) == len(clients), all_clients_closed=all(c.client.closed for c in clients),
        unique_agents=distinct("agent_id"), unique_runtimes=distinct("runtime_id"),
        unique_budgets=distinct("budget_id"), unique_models=distinct("model_object_id"),
        generation_equal=all(r.get("initial_generation") == binding["generation"] for r in results),
        branch_order=order, order_seed=seed, original_replan_prompt_changed=False,
        original_checkpoint_modified=False, research_dataset_eligible=False)
    integrity = all(isolation[k] for k in ("initial_state_equal", "source_unchanged", "unique_workspaces",
        "unique_sqlite", "unique_clients", "all_clients_closed", "unique_agents", "unique_runtimes",
        "unique_budgets", "unique_models", "generation_equal")) and all(
            r["status"] != "INFRASTRUCTURE_CENSORING" for r in results)
    result = dict(summarize(results, integrity=integrity), binding=binding, isolation=isolation, branches=results)
    write_json(directory/"pair_result.json", result)
    return dict(result, _retained=retained, _clients=clients)
