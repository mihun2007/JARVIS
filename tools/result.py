"""Shared result object for local tool execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class ToolResult:
    """Simple success/failure response from a local tool."""

    success: bool
    message: str
    details: Optional[Dict[str, str]] = None
    requires_confirmation: bool = False
