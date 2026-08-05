"""A description of the processing pipeline, used by the UI's workflow view.

Keeping this as data rather than hard-coded labels means the diagram in the UI
and the documentation cannot drift apart.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class WorkflowStage:
    """One stage of the recognition pipeline."""

    name: str
    description: str
    icon: str


#: The end-to-end pipeline, in execution order.
PIPELINE: Final[tuple[WorkflowStage, ...]] = (
    WorkflowStage("Camera", "Capture mirrored webcam frames", "[C]"),
    WorkflowStage("MediaPipe", "Detect 21 hand landmarks per hand", "[M]"),
    WorkflowStage("Gesture Recognition", "Count fingers, map pose to a token", "[G]"),
    WorkflowStage("Expression Builder", "Accumulate tokens, debounce input", "[E]"),
    WorkflowStage("Calculator", "Evaluate safely with an AST whitelist", "[=]"),
    WorkflowStage("Result", "Display, speak and record the answer", "[R]"),
)
