"""Shared runtime state for assistant components."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict

from app.config import Settings
from memory.store import MemoryStore


@dataclass
class AppState:
    """Small state container passed through orchestration layers."""

    settings: Settings
    memory: MemoryStore
    session_started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    context: Dict[str, Any] = field(default_factory=dict)
