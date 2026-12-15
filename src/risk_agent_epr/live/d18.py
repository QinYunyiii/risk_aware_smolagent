"""D18 history and accounting checks, separate from the runtime decision."""
from pathlib import Path

from risk_agent_epr.integration.identity_observation import checked_path
from .c6_offline import read
from .contracts import D17, require, sha

D17_STOP = "00d9a08626d327d0cdda3581e71c5d12c6c4bd86a2185c21b36bb2b1923b69f9"
D17_PREFIX = "60c0db75d3aade5fffd43df27288ce1e1c764e1029aca5010a0b4032d3e65b76"
TOOL_LIMIT = "tool_call_budget:phase_tool_limit"


def verify_d17_stop(root: Path) -> dict:
    """A historical interruption is neither a completed pilot nor a reusable authorization."""
    from .pilot_analysis import AUDITS, review
    prefix = root/AUDITS/"p2_d17_audited_prefix_20261215_results.json"
    stop = root/AUDITS/"p2_d17_stopped_20261215_results.json"
    require(sha(prefix) == D17_PREFIX and sha(stop) == D17_STOP
            and sha(root/D17.acceptance) == "f465366d40b1561fface682d2fc6d8a2fe35d75344a7f5d918c205a5b2814d33"
            and sha(root/AUDITS/"p2_d17_comparable_slots_20261215.json")
            == "265d091c26ec29295fc2fd673f1402216fdc1fd3ecfb5a4e33104d598562b98d"
            and sha(root/AUDITS/"p2_d17_candidate_diagnostics_20261215.json")
            == "742aeeda610970c158b058bbd2b2ce3abd5115397ecd7cefd871814de44cb2d1", "d18_d17_history")
    archived, last = read(prefix), read(stop)
    actual = review(root, protocol=D17)
    require(actual["status"] == "BLOCKED_OR_IN_PROGRESS" and actual["started"] == 20
            and actual["audited"] == 19 and actual["unstarted"] == 4
            and all(archived[k] == v for k, v in actual.items()), "d18_d17_replay")
    manifest = read(root/D17.manifest)
    folder = root/manifest["private_output"]
    directory = folder/"tasks"/manifest["roster"][19]["run_id"]
    inventory = directory/"artifact_manifest.json"
    require(sha(folder/"stopped.json") == last["batch_stopped_sha256"]
            and sha(folder/"closed.json") == last["forward_closed_sha256"]
            and sha(inventory) == last["artifact_root_sha256"]
            and not (folder/"report.json").exists() and not (folder/"audit_20.json").exists()
            and {p.name for p in (folder/"tasks").iterdir()} == {r["run_id"] for r in manifest["roster"][:20]},
            "d18_d17_stop")
    files = read(inventory)
    require(set(files) == {p.relative_to(directory).as_posix() for p in directory.rglob("*")
                           if p.is_file() and p != inventory} and len(files)+1 == last["files_checked"], "d18_d17_files")
    for name, spec in files.items():
        path = checked_path(directory.resolve(), name)
        require(sha(path) == spec["sha256"] and path.stat().st_size == spec["size_bytes"], "d18_d17_member")
    result, = directory.glob("collection/branches/*_CONTINUE_*/result.json")
    branch = read(result)
    require(branch["y"] is None and branch["status"] == "INFRASTRUCTURE_CENSORING"
            and branch["reason"] == "LiveAdmissionDenied: D10C4_phase_tool_limit", "d18_d17_outcome")
    return dict(audited=actual["audited"], started=actual["started"], prefix=D17_PREFIX, stopped=D17_STOP)


def verify_budget(directory: Path, branches: list[dict], accounting: dict) -> None:
    """Reproduce a prospective tool refusal from settled usage and the raw last response."""
    from risk_agent.agent.agent_state_adapter import canonical_hash
    from risk_agent_epr.integration.budget import LIMITS
    from risk_agent_epr.integration.outcomes import verified_label

    source = accounting["providers"][0]["parent_cost"]
    for branch, provider, receipt in zip(branches, accounting["providers"][1:],
                                          accounting["parent_phase_receipts"][1:], strict=True):
        action = branch["action"]
        require(action == provider["phase"] == receipt["phase"], "d18_phase_binding")
        marker = directory/(action + "_tool_limit.json")
        rejected = branch.get("budget_exhaustion_reason") == TOOL_LIMIT
        require(marker.exists() == rejected == (branch.get("reason") == "ModelRequestRejected: " + TOOL_LIMIT),
                "d18_refusal_binding")
        if not rejected:
            continue
        require(action in ("CONTINUE", "REPLAN") and branch["status"] == "BUDGET_EXHAUSTION"
                and branch["termination"] == "budget_exhaustion" and verified_label(branch) == 0
                and branch["exception_chain"] == [dict(type="ModelRequestRejected", message=TOOL_LIMIT)]
                and branch["client_closed"] and provider["totals_match"], "d18_budget_outcome")
        last = provider["wire"][-1]["raw_response_snapshot"]
        proposed = [c["function"]["name"] for c in last["choices"][0]["message"]["tool_calls"]]
        count = sum(name != "final_answer" for name in proposed)
        claim = accounting["quota"]["claims"][action]
        limit = LIMITS["tool_attempts"] - source["tool_attempts"]
        cost = provider["parent_cost"]
        used = cost["tool_attempts"]
        require(cost == receipt["cost"] == branch["cost"] == claim["actual"]
                and 0 <= used <= limit == claim["reserved"]["tool_attempts"] < used + count,
                "d18_prospective_only")
        folder = Path(branch["directory"]).resolve()
        require(folder.parent == (directory/"collection/branches").resolve(), "d18_budget_directory")
        runtime = read(folder/"final_runtime.json")
        step = source["agent_steps"] + cost["agent_steps"]
        require(len(runtime["tool_history"]) == runtime["budget"]["tool_calls_used"]
                == branch["final_tool_history_length"] == source["tool_attempts"] + used
                and branch["initial_tool_history_length"] == source["tool_attempts"]
                and branch["final_step"] == step <= LIMITS["agent_steps"]
                and [e["number"] for e in receipt["step_events"]] == list(range(source["agent_steps"]+1, step+1))
                and canonical_hash(read(marker)) == canonical_hash(dict(
                    phase=action, reason=TOOL_LIMIT, used=used, limit=limit, proposed=proposed,
                    step=step, response_hash=canonical_hash(last))), "d18_refusal_evidence")
