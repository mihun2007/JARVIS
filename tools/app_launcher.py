"""Safe local application launcher tools."""

from __future__ import annotations

import json
import platform
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from memory.store import MemoryStore
from tools.result import ToolResult


class AppLauncher:
    """Launch local applications through an allowlisted alias registry."""

    def __init__(self, registry_path: Path, memory: Optional[MemoryStore] = None) -> None:
        self.registry_path = registry_path
        self.memory = memory
        self.aliases, self.work_setup = self._load_registry()

    def open_app(self, app_name: str) -> ToolResult:
        """Open an app by alias or macOS application name."""
        requested_name = app_name.strip()
        if not requested_name:
            return ToolResult(False, "I need an app name to open.")

        resolved_name = self.resolve_app_name(requested_name)
        if not resolved_name:
            return ToolResult(
                False,
                f"I do not have an app mapping for '{requested_name}'.",
                {"requested_app": requested_name},
            )

        if platform.system() != "Darwin":
            return ToolResult(
                False,
                "App launching is currently implemented for macOS only.",
                {"platform": platform.system()},
            )

        try:
            completed = subprocess.run(
                ["open", "-a", resolved_name],
                capture_output=True,
                check=False,
                text=True,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(
                False,
                f"Opening {resolved_name} took too long.",
                {"app": resolved_name},
            )
        except OSError as exc:
            return ToolResult(
                False,
                f"I could not ask macOS to open {resolved_name}: {exc}",
                {"app": resolved_name},
            )

        if completed.returncode != 0:
            error = completed.stderr.strip() or completed.stdout.strip()
            return ToolResult(
                False,
                (
                    f"I could not open {resolved_name}. Check that it is installed "
                    "or update the app registry."
                ),
                {"app": resolved_name, "error": error},
            )

        return ToolResult(
            True,
            f"Opened {resolved_name}.",
            {"app": resolved_name, "requested_app": requested_name},
        )

    def close_app(self, app_name: str) -> ToolResult:
        """Ask macOS to quit an app by alias or app name."""
        requested_name = app_name.strip()
        if not requested_name:
            return ToolResult(False, "I need an app name to close.")

        resolved_name = self.resolve_app_name(requested_name)
        if not resolved_name:
            return ToolResult(
                False,
                f"I do not have an app mapping for '{requested_name}'.",
                {"requested_app": requested_name},
            )

        if platform.system() != "Darwin":
            return ToolResult(
                False,
                "App closing is currently implemented for macOS only.",
                {"platform": platform.system()},
            )

        script = f'tell application "{resolved_name}" to quit'
        try:
            completed = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                check=False,
                text=True,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(
                False,
                f"Closing {resolved_name} took too long.",
                {"app": resolved_name},
            )
        except OSError as exc:
            return ToolResult(
                False,
                f"I could not ask macOS to close {resolved_name}: {exc}",
                {"app": resolved_name},
            )

        if completed.returncode != 0:
            error = completed.stderr.strip() or completed.stdout.strip()
            return ToolResult(
                False,
                (
                    f"I could not close {resolved_name}. Check that it is running "
                    "or update the app registry."
                ),
                {"app": resolved_name, "error": error},
            )

        return ToolResult(
            True,
            f"Closed {resolved_name}.",
            {"app": resolved_name, "requested_app": requested_name},
        )

    def list_visible_apps(self) -> List[str]:
        """Return visible macOS apps that are currently running.

        This is used only for explicit teach mode fallback, when the user says
        to save the current setup but JARVIS has no captured tool steps from
        the current session.
        """

        if platform.system() != "Darwin":
            return []

        script = (
            'tell application "System Events" to get name of '
            "(processes where background only is false)"
        )
        try:
            completed = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                check=False,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            return []

        if completed.returncode != 0:
            return []

        ignored = {
            "Finder",
            "Dock",
            "SystemUIServer",
            "Control Center",
            "Notification Center",
            "loginwindow",
            "WindowServer",
        }
        apps = []
        seen = set()
        for raw_name in completed.stdout.replace("\n", ",").split(","):
            name = raw_name.strip()
            if not name or name in ignored or name in seen:
                continue
            seen.add(name)
            apps.append(name)
        return apps

    def resolve_app_name(self, app_name: str) -> Optional[str]:
        """Resolve aliases such as 'music' to installed macOS app names."""
        normalized = self._normalize_key(app_name)
        if self.memory is not None:
            remembered = self.memory.read_app_alias(normalized)
            if remembered:
                return remembered
        if normalized in self.aliases:
            return self.aliases[normalized]
        return app_name.strip()

    def _load_registry(self) -> tuple[Dict[str, str], List[str]]:
        if not self.registry_path.exists():
            return {}, []

        try:
            with self.registry_path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, json.JSONDecodeError):
            return {}, []

        aliases = {
            self._normalize_key(alias): str(app_name).strip()
            for alias, app_name in data.get("aliases", {}).items()
            if str(alias).strip() and str(app_name).strip()
        }
        work_setup = [
            str(item).strip()
            for item in data.get("work_setup", [])
            if str(item).strip()
        ]
        return aliases, work_setup

    def _normalize_key(self, value: str) -> str:
        return " ".join(value.strip().lower().split())
