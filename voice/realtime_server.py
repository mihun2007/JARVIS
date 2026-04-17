"""Server-side helpers for OpenAI Realtime sessions."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict

from app.config import Settings
from brain.prompts import build_system_prompt
from brain.tools_schema import get_realtime_tool_schemas


class RealtimeUnavailableError(RuntimeError):
    """Raised when a Realtime session cannot be created."""


class RealtimeSessionServer:
    """Create ephemeral client secrets for browser Realtime sessions."""

    CLIENT_SECRET_URL = "https://api.openai.com/v1/realtime/client_secrets"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def is_available(self) -> bool:
        key = (self.settings.openai_api_key or "").strip()
        return bool(
            self.settings.realtime_enabled
            and key
            and key != "sk-your-key-here"
            and key.startswith("sk-")
        )

    def create_client_secret(self) -> Dict[str, Any]:
        """Create a short-lived Realtime client secret for browser use."""
        if not self.is_available():
            raise RealtimeUnavailableError(
                "Realtime is unavailable. Set OPENAI_API_KEY and JARVIS_REALTIME_ENABLED=true."
            )

        # Primary session config: realtime voice plus local tool schemas. The
        # standard API key stays on this backend; the browser receives only the
        # short-lived secret returned by OpenAI.
        payload = {
            "session": {
                "type": "realtime",
                "model": self.settings.realtime_model,
                "instructions": build_system_prompt(),
                "audio": {
                    "output": {
                        "voice": self.settings.realtime_voice,
                    }
                },
                "tools": get_realtime_tool_schemas(),
                "tool_choice": "auto",
            }
        }
        try:
            return self._post_client_secret(payload)
        except RealtimeUnavailableError as exc:
            # The Realtime API is still evolving. If the rich session config
            # fails with a transient server-side error, retry a minimal voice
            # session so the UI can still offer live conversation.
            if "failed: 500" not in str(exc):
                raise

            fallback_payload = {
                "session": {
                    "type": "realtime",
                    "model": self.settings.realtime_model,
                    "audio": {
                        "output": {
                            "voice": self.settings.realtime_voice,
                        }
                    },
                }
            }
            try:
                return self._post_client_secret(fallback_payload)
            except RealtimeUnavailableError:
                raise exc

    def _post_client_secret(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Send a client secret request to OpenAI and normalize errors."""
        request = urllib.request.Request(
            self.CLIENT_SECRET_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.settings.openai_api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            error_body = exc.read().decode("utf-8", errors="replace")
            raise RealtimeUnavailableError(
                f"Realtime session creation failed: {exc.code} {error_body}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RealtimeUnavailableError(f"Realtime session creation failed: {exc}") from exc
