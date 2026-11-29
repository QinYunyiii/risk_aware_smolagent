"""Day 3 offline admission and result vocabulary; no live authorization switch."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from risk_agent.faults import Action

ROLE = "offline_fixture_not_formal"


class BranchStatus(StrEnum):
    VERIFIED = "VERIFIED"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    SAFETY_VETO = "SAFETY_VETO"
    MODEL_PLANNING_FAILURE = "MODEL_PLANNING_FAILURE"
    TOOL_EXECUTION_FAILURE = "TOOL_EXECUTION_FAILURE"
    VERIFICATION_FAILURE = "VERIFICATION_FAILURE"
    INFRASTRUCTURE_CENSORING = "INFRASTRUCTURE_CENSORING"
    BUDGET_EXHAUSTION = "BUDGET_EXHAUSTION"


class SafetyVeto(BaseException):
    """Must escape smolagents' ordinary tool-error recovery loop."""


class EvidenceWriteFailure(BaseException):
    """Do not continue or retry after an uncertain execution/audit boundary."""


class InputContractViolation(BaseException):
    """An action may add only its registered public Memory delta."""


@dataclass(frozen=True)
class OfflineExecutionConfig:
    """The sole shipped admission mode. Real Qwen admission needs separate review."""
    evidence_role: str = ROLE

    def __post_init__(self) -> None:
        if self.evidence_role != ROLE:
            raise ValueError("Day 3 does not authorize live or formal execution")


@dataclass(frozen=True)
class CheckpointInput:
    checkpoint_id: str
    checkpoint_path: Path
    task: Any


__all__ = ["Action", "ROLE", "BranchStatus", "SafetyVeto", "EvidenceWriteFailure",
           "InputContractViolation", "OfflineExecutionConfig", "CheckpointInput"]
