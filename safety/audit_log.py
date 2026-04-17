"""Structured JSONL audit logging for local actions."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


class ActionAuditLog:
    """Append structured action records to a local JSONL file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        user_request: str,
        selected_tool: str,
        result: str,
        success: bool,
        arguments: Optional[Dict[str, Any]] = None,
        decision: Optional[str] = None,
    ) -> None:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "user_request": user_request,
            "selected_tool": selected_tool,
            "arguments": arguments or {},
            "success": success,
            "result": result,
            "decision": decision or "",
        }
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(payload, sort_keys=True))
            file.write("\n")
