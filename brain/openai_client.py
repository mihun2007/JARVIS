"""Small wrapper around the OpenAI Responses API."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.config import Settings
from brain.prompts import build_system_prompt


class OpenAIUnavailableError(RuntimeError):
    """Raised when OpenAI cannot be used for this request."""


class OpenAIResponsesClient:
    """Thin, testable Responses API adapter."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = None

    @property
    def is_configured(self) -> bool:
        key = (self.settings.openai_api_key or "").strip()
        return bool(
            self.settings.use_openai
            and key
            and key != "sk-your-key-here"
            and key.startswith("sk-")
        )

    def create_response(
        self,
        input_items: Any,
        tools: Optional[List[Dict[str, Any]]] = None,
        previous_response_id: Optional[str] = None,
        model: Optional[str] = None,
        reasoning: Optional[Dict[str, Any]] = None,
        max_output_tokens: Optional[int] = None,
    ) -> Any:
        """Create a Responses API response.

        The OpenAI SDK import is intentionally lazy so fallback mode still works
        when dependencies or credentials are missing.
        """
        if not self.is_configured:
            raise OpenAIUnavailableError(
                "OpenAI is not configured. Set OPENAI_API_KEY or disable OpenAI mode."
            )

        if self._client is None:
            try:
                from openai import APIConnectionError, APIStatusError, OpenAI
            except ImportError as exc:
                raise OpenAIUnavailableError(
                    "The openai package is not installed. Run pip install -r requirements.txt."
                ) from exc

            self._api_connection_error = APIConnectionError
            self._api_status_error = APIStatusError
            self._client = OpenAI(api_key=self.settings.openai_api_key)

        try:
            request = {
                "model": model or self.settings.openai_model,
                "instructions": build_system_prompt(),
                "input": input_items,
                "parallel_tool_calls": False,
            }
            if tools is not None:
                request["tools"] = tools
            if previous_response_id:
                request["previous_response_id"] = previous_response_id
            if reasoning is not None:
                request["reasoning"] = reasoning
            if max_output_tokens is not None:
                request["max_output_tokens"] = max_output_tokens
            return self._client.responses.create(**request)
        except (self._api_connection_error, self._api_status_error) as exc:
            raise OpenAIUnavailableError(f"OpenAI API request failed: {exc}") from exc
        except Exception as exc:
            raise OpenAIUnavailableError(f"OpenAI API request failed: {exc}") from exc
