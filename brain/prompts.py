"""Prompt templates and system instructions for model calls."""

from __future__ import annotations

from pathlib import Path


SYSTEM_PROMPT_PATH = Path(__file__).with_name("system_prompt.md")


def build_system_prompt() -> str:
    """Return the base prompt for OpenAI Responses API requests."""
    return SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").strip()
