"""Central permission policy for local tool execution."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List
from urllib.parse import urlparse


@dataclass(frozen=True)
class PermissionDecision:
    """Decision for one requested local tool action."""

    allowed: bool
    requires_confirmation: bool
    reason: str


class PermissionPolicy:
    """Load and evaluate local tool permission rules."""

    def __init__(self, path: Path) -> None:
        self.path = path
        data = self._load()
        self.safe_tools = set(data.get("safe_tools", []))
        self.confirmation_required = set(data.get("confirmation_required", []))
        self.blocked_tools = set(data.get("blocked_tools", []))
        self.confirmation_exemptions = {
            str(tool): {self._normalize(str(value)) for value in values}
            for tool, values in data.get("confirmation_exemptions", {}).items()
            if isinstance(values, list)
        }

    def check(self, tool_name: str, arguments: Dict[str, object]) -> PermissionDecision:
        if tool_name in self.blocked_tools:
            return PermissionDecision(False, False, f"{tool_name} is blocked by policy.")

        if tool_name not in self.safe_tools:
            return PermissionDecision(False, False, f"{tool_name} is not in the safe tool allowlist.")

        if tool_name in self.confirmation_required and not self._is_exempt(tool_name, arguments):
            return PermissionDecision(True, True, f"{tool_name} requires confirmation.")

        return PermissionDecision(True, False, f"{tool_name} is allowed.")

    def _is_exempt(self, tool_name: str, arguments: Dict[str, object]) -> bool:
        exemptions = self.confirmation_exemptions.get(tool_name, set())
        if not exemptions:
            return False

        if tool_name == "open_url":
            url = str(arguments.get("url", ""))
            candidates = {self._normalize(url)}
            parsed = urlparse(url if "://" in url else f"https://{url}")
            if parsed.netloc:
                candidates.add(self._normalize(parsed.netloc))
                candidates.add(self._normalize(parsed.netloc.removeprefix("www.")))
            return bool(candidates & exemptions)

        return False

    def _load(self) -> Dict[str, List[str]]:
        if not self.path.exists():
            return {
                "safe_tools": [],
                "confirmation_required": [],
                "confirmation_exemptions": {},
                "blocked_tools": [],
            }
        with self.path.open("r", encoding="utf-8") as file:
            return json.load(file)

    def _normalize(self, value: str) -> str:
        return " ".join(value.strip().lower().split())
