"""Base class every intake sub-agent shares.

Each sub-agent owns exactly one task with a typed output contract, reads only the
inputs it needs, and writes only its own slice of the result (single-writer per
field — see the orchestrator). Sub-agents do not swallow their own errors: a
failure propagates to the orchestrator, which is the component responsible for
graceful degradation.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from ..harness import LLMHarness
from ..schemas import IntakeForm


class SubAgent:
    #: Stable key under which the orchestrator stores this agent's output.
    name: str = ""
    #: Tool name the harness uses (also the MockProvider response key).
    tool_name: str = ""
    #: The agent's output contract.
    output_schema: type[BaseModel]
    #: The agent's input contract (validated by the harness on every call).
    input_model: type[BaseModel] = IntakeForm
    #: System framing for the LLM call.
    system: str = ""

    def build_prompt(self, form: IntakeForm) -> str:
        raise NotImplementedError

    def mock_response(self, form: IntakeForm) -> dict[str, Any]:
        """Deterministic offline output, used to seed the MockProvider."""
        raise NotImplementedError

    def run(
        self, harness: LLMHarness, form: IntakeForm, *, request_id: str
    ) -> BaseModel:
        """Call the harness. May raise — the orchestrator handles failures."""
        return harness.run(
            prompt=self.build_prompt(form),
            output_schema=self.output_schema,
            tool_name=self.tool_name,
            system=self.system,
            input_model=self.input_model,
            input_payload=form.model_dump(),
            request_id=request_id,
        )
