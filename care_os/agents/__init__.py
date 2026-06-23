"""Resident-intake agent swarm (Section B2).

An orchestrator coordinates three single-responsibility sub-agents — all of which
call the shared LLM harness — and tolerates partial failure.
"""

from .base import SubAgent
from .compliance import ComplianceAgent
from .family_comm import FamilyCommunicationAgent
from .medical_history import MedicalHistoryAgent
from .orchestrator import IntakeOrchestrator, build_intake_orchestrator

__all__ = [
    "SubAgent",
    "ComplianceAgent",
    "FamilyCommunicationAgent",
    "MedicalHistoryAgent",
    "IntakeOrchestrator",
    "build_intake_orchestrator",
]
