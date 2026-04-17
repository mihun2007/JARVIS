"""Shared routing response types."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, Optional


class Intent(str, Enum):
    """Supported assistant intents."""

    OPEN_BROWSER = "open_browser"
    OPEN_URL = "open_url"
    OPEN_APP = "open_app"
    CLOSE_APP = "close_app"
    OPEN_WORK_SETUP = "open_work_setup"
    ADJUST_VOLUME = "adjust_volume"
    ADJUST_BRIGHTNESS = "adjust_brightness"
    CREATE_DOCUMENT = "create_document"
    ANSWER_GENERAL_QUESTION = "answer_general_question"
    UNSUPPORTED = "unsupported"


class IntentCategory(str, Enum):
    """High-level command categories."""

    LOCAL_ACTION = "local_action"
    WORKFLOW_COMMAND = "workflow_command"
    GENERAL_AI_QUESTION = "general_ai_question"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class RouteResult:
    """Structured assistant response returned by the command router."""

    intent: Intent
    category: IntentCategory
    message: str
    handled: bool = True
    details: Optional[Dict[str, str]] = None

    def render(self) -> str:
        """Format the response for the terminal."""
        lines = [
            f"Route: {self.intent.value}",
            f"Category: {self.category.value}",
            f"Assistant: {self.message}",
        ]
        if self.details:
            lines.append("Details:")
            lines.extend(
                f"- {key.replace('_', ' ').title()}: {value}"
                for key, value in self.details.items()
            )
        return "\n".join(lines)
