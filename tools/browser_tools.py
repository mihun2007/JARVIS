"""Safe local browser tools."""

from __future__ import annotations

import json
import platform
import subprocess
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import quote_plus, urlparse

from tools.app_launcher import AppLauncher
from tools.result import ToolResult


class BrowserTools:
    """Browser helpers backed by macOS-native open commands."""

    def __init__(self, app_launcher: AppLauncher, site_registry_path: Optional[Path] = None) -> None:
        self.app_launcher = app_launcher
        self.site_registry_path = site_registry_path or Path("config/sites.json")
        self.site_aliases = self._load_site_registry()

    def open_browser(self) -> ToolResult:
        return self.app_launcher.open_app("browser")

    def open_url(self, url: str) -> ToolResult:
        safe_url = self._normalize_url(url)
        if not safe_url:
            return ToolResult(
                False,
                "I can only open http or https URLs.",
                {"url": url.strip()},
            )

        if platform.system() != "Darwin":
            return ToolResult(
                False,
                "Opening URLs is currently implemented for macOS only.",
                {"platform": platform.system()},
            )

        try:
            completed = subprocess.run(
                ["open", safe_url],
                capture_output=True,
                check=False,
                text=True,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(
                False,
                "Opening that URL took too long.",
                {"url": safe_url},
            )
        except OSError as exc:
            return ToolResult(
                False,
                f"I could not ask macOS to open that URL: {exc}",
                {"url": safe_url},
            )

        if completed.returncode != 0:
            error = completed.stderr.strip() or completed.stdout.strip()
            return ToolResult(
                False,
                "I could not open that URL.",
                {"url": safe_url, "error": error},
            )

        return ToolResult(True, f"Opened {safe_url}.", {"url": safe_url})

    def youtube_search_url(self, query: str) -> str:
        """Build a safe YouTube search URL for a spoken song or video query."""
        cleaned = " ".join(query.strip().split())
        if not cleaned:
            return ""
        return f"https://www.youtube.com/results?search_query={quote_plus(cleaned)}"

    def _normalize_url(self, url: str) -> str:
        candidate = url.strip()
        if not candidate:
            return ""

        resolved = self._resolve_site_alias(candidate)
        if resolved == candidate and "://" not in candidate and " " in candidate:
            return ""
        candidate = resolved
        if "://" not in candidate:
            candidate = f"https://{candidate}"

        parsed = urlparse(candidate)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return ""
        return candidate

    def can_open_target(self, target: str) -> bool:
        """Return whether a spoken browser target can become a safe URL."""
        return bool(self._normalize_url(target))

    def _resolve_site_alias(self, target: str) -> str:
        normalized = self._normalize_key(target)
        if normalized in self.site_aliases:
            return self.site_aliases[normalized]
        return target.strip()

    def _load_site_registry(self) -> Dict[str, str]:
        if not self.site_registry_path.exists():
            return {}

        try:
            with self.site_registry_path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, json.JSONDecodeError):
            return {}

        aliases = {}
        for alias, url in data.get("aliases", {}).items():
            key = self._normalize_key(str(alias))
            value = str(url).strip()
            if key and value:
                aliases[key] = value
        return aliases

    def _normalize_key(self, value: str) -> str:
        return " ".join(value.strip().lower().split())
