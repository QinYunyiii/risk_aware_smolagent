"""Engineering gate results and independently verified binary comparisons."""
from __future__ import annotations


def verified_label(row: dict) -> int | None:
    y = row.get("y")
    if type(y) is not int or y not in (0, 1) or row.get("fatal_integrity"):
        return None
    if row["action"] == "EPR":
        if row.get("status") not in ("VERIFIED", "VERIFICATION_FAILURE", "FINAL_ANSWER_CONTRACT_FAILURE"):
            return None
        verdict = row.get("verifier") or {}
        passed, checks = verdict.get("passed"), verdict.get("checks")
    else:
        verdict = row.get("outcome") or {}
        passed, checks = verdict.get("verifier_passed"), verdict.get("verifier_checks")
        expected = "verified_success" if y else "verified_failure"
        if verdict.get("outcome_status") != expected or verdict.get("y_continue") != y or verdict.get("verifier_error"):
            return None
    if (passed is not bool(y) or not isinstance(checks, dict) or not checks
            or any(type(value) is not bool for value in checks.values()) or all(checks.values()) != passed):
        return None
    return y


def summarize(branches: list[dict], *, integrity: bool) -> dict:
    labels = {r["action"]: verified_label(r) for r in branches}
    complete = len(branches) == 3 and set(labels) == {"CONTINUE", "EPR", "REPLAN"}
    verified = complete and all(y is not None for y in labels.values())
    comparisons = {}
    for action in ("EPR", "REPLAN"):
        base, other = labels.get("CONTINUE"), labels.get(action)
        valid = integrity and base is not None and other is not None
        comparisons[action] = dict(binary_pair_count=int(valid),
            rescue=int(base == 0 and other == 1) if valid else None,
            harm=int(base == 1 and other == 0) if valid else None)
    return dict(status="PAIRED_SINGLE_TASK_COMPLETE" if verified and integrity else "BLOCKED",
        execution_completed=complete, all_branches_verified=verified,
        all_labels_binary=complete and all(type(r.get("y")) is int and r["y"] in (0, 1) for r in branches),
        all_verifier_checks_passed=verified and all(labels.values()), pairing_valid=verified and integrity,
        paired_analysis=comparisons, research_dataset_eligible=False)
