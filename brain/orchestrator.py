"""OpenAI-powered orchestration for JARVIS."""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Dict, List, Optional

from app.state import AppState
from brain.openai_client import OpenAIResponsesClient, OpenAIUnavailableError
from brain.router_types import Intent, IntentCategory, RouteResult
from brain.tools_schema import get_tool_schemas
from tools.result import ToolResult


ToolHandler = Callable[..., ToolResult]


class OpenAIOrchestrator:
    """Run a Responses API tool-calling loop against local tools."""

    def __init__(
        self,
        state: AppState,
        tool_handlers: Dict[str, ToolHandler],
        tool_executor: Optional[Callable[[str, str, Dict[str, Any], bool], ToolResult]] = None,
        client: Optional[OpenAIResponsesClient] = None,
        max_tool_rounds: int = 4,
    ) -> None:
        self.state = state
        self.tool_handlers = tool_handlers
        self.tool_executor = tool_executor
        self.client = client or OpenAIResponsesClient(state.settings)
        self.max_tool_rounds = max_tool_rounds
        self.logger = logging.getLogger(__name__)

    def is_available(self) -> bool:
        return self.client.is_configured

    def respond(self, user_input: str) -> Optional[RouteResult]:
        """Return an OpenAI response, or None when fallback should handle it."""
        if not self.is_available():
            return None

        try:
            response = self.client.create_response(
                input_items=[{"role": "user", "content": user_input}],
                tools=get_tool_schemas(),
            )
            last_tool_name = None

            for _ in range(self.max_tool_rounds):
                calls = self._extract_tool_calls(response)
                if not calls:
                    return self._final_result(response, last_tool_name)

                last_tool_name = self._get_attr(calls[-1], "name")
                tool_outputs = [self._execute_tool_call(call) for call in calls]
                response = self.client.create_response(
                    input_items=tool_outputs,
                    tools=get_tool_schemas(),
                    previous_response_id=self._get_attr(response, "id"),
                )

            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.UNSUPPORTED,
                message="I stopped after too many tool rounds. Please try a simpler request.",
                handled=False,
                details={"mode": "openai", "error": "tool_round_limit"},
            )
        except OpenAIUnavailableError as exc:
            self.logger.warning("OpenAI unavailable, using fallback: %s", exc)
            return None

    def _execute_tool_call(self, call: Any) -> Dict[str, str]:
        name = self._get_attr(call, "name") or ""
        call_id = self._get_attr(call, "call_id") or self._get_attr(call, "id") or ""
        raw_arguments = self._get_attr(call, "arguments") or "{}"

        try:
            arguments = json.loads(raw_arguments) if isinstance(raw_arguments, str) else raw_arguments
        except json.JSONDecodeError:
            arguments = {}

        handler = self.tool_handlers.get(name)
        if handler is None:
            result = ToolResult(
                False,
                f"Unknown local tool requested: {name}",
                {"tool": name},
            )
        else:
            if self.tool_executor is not None:
                result = self.tool_executor("", name, arguments, False)
            else:
                result = self._call_handler(handler, arguments)

        output = {
            "success": result.success,
            "message": result.message,
            "details": result.details or {},
        }
        self.logger.info("tool=%s success=%s result=%r", name, result.success, result.message)
        return {
            "type": "function_call_output",
            "call_id": call_id,
            "output": json.dumps(output),
        }

    def _call_handler(self, handler: ToolHandler, arguments: Dict[str, Any]) -> ToolResult:
        try:
            return handler(**arguments)
        except TypeError as exc:
            return ToolResult(
                False,
                f"The tool was called with invalid arguments: {exc}",
            )
        except Exception as exc:
            return ToolResult(False, f"The local tool failed: {exc}")

    def _final_result(self, response: Any, last_tool_name: Optional[str]) -> RouteResult:
        text = self._extract_output_text(response)
        intent, category = self._intent_for_tool(last_tool_name)
        return RouteResult(
            intent=intent,
            category=category,
            message=text or "Done.",
            handled=True,
            details={"mode": "openai"},
        )

    def _intent_for_tool(self, tool_name: Optional[str]) -> tuple[Intent, IntentCategory]:
        if tool_name == "open_browser":
            return Intent.OPEN_BROWSER, IntentCategory.LOCAL_ACTION
        if tool_name == "open_url":
            return Intent.OPEN_URL, IntentCategory.LOCAL_ACTION
        if tool_name == "open_app":
            return Intent.OPEN_APP, IntentCategory.LOCAL_ACTION
        if tool_name == "close_app":
            return Intent.CLOSE_APP, IntentCategory.LOCAL_ACTION
        if tool_name == "adjust_volume":
            return Intent.ADJUST_VOLUME, IntentCategory.LOCAL_ACTION
        if tool_name == "adjust_brightness":
            return Intent.ADJUST_BRIGHTNESS, IntentCategory.LOCAL_ACTION
        if tool_name in {"create_document", "preview_document", "save_text_file", "save_markdown_file", "save_docx_file"}:
            return Intent.CREATE_DOCUMENT, IntentCategory.LOCAL_ACTION
        if tool_name == "open_work_setup":
            return Intent.OPEN_WORK_SETUP, IntentCategory.WORKFLOW_COMMAND
        if tool_name == "run_workflow":
            return Intent.OPEN_WORK_SETUP, IntentCategory.WORKFLOW_COMMAND
        return Intent.ANSWER_GENERAL_QUESTION, IntentCategory.GENERAL_AI_QUESTION

    def _extract_tool_calls(self, response: Any) -> List[Any]:
        output_items = self._get_attr(response, "output") or []
        return [
            item
            for item in output_items
            if self._get_attr(item, "type") == "function_call"
        ]

    def _extract_output_text(self, response: Any) -> str:
        output_text = self._get_attr(response, "output_text")
        if output_text:
            return str(output_text).strip()

        output_items = self._get_attr(response, "output") or []
        chunks = []
        for item in output_items:
            if self._get_attr(item, "type") != "message":
                continue
            for content in self._get_attr(item, "content") or []:
                if self._get_attr(content, "type") in {"output_text", "text"}:
                    text = self._get_attr(content, "text")
                    if text:
                        chunks.append(str(text))
        return "\n".join(chunks).strip()

    def _get_attr(self, item: Any, name: str) -> Any:
        if isinstance(item, dict):
            return item.get(name)
        return getattr(item, name, None)
