"""Permission-aware local tool executor."""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from safety.audit_log import ActionAuditLog
from safety.policy import PermissionPolicy
from tools.result import ToolResult


ToolHandler = Callable[..., ToolResult]


@dataclass(frozen=True)
class PendingAction:
    """A local action waiting for user confirmation."""

    user_request: str
    tool_name: str
    arguments: Dict[str, Any]


class SafeToolExecutor:
    """Apply permission policy before executing local tools."""

    def __init__(
        self,
        handlers: Dict[str, ToolHandler],
        policy: PermissionPolicy,
        audit_log: ActionAuditLog,
    ) -> None:
        self.handlers = handlers
        self.policy = policy
        self.audit_log = audit_log

    def execute(
        self,
        user_request: str,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        confirmed: bool = False,
    ) -> ToolResult:
        arguments = arguments or {}
        decision = self.policy.check(tool_name, arguments)

        if not decision.allowed:
            result = ToolResult(
                False,
                f"I will not run that action. {decision.reason}",
                {
                    "tool": tool_name,
                    "decision": "blocked",
                },
            )
            self._record(user_request, tool_name, arguments, result, "blocked")
            return result

        if decision.requires_confirmation and not confirmed:
            result = ToolResult(
                False,
                self._confirmation_message(tool_name, arguments),
                {
                    "tool": tool_name,
                    "decision": "requires_confirmation",
                    **{key: str(value) for key, value in arguments.items()},
                },
                requires_confirmation=True,
            )
            self._record(user_request, tool_name, arguments, result, "requires_confirmation")
            return result

        handler = self.handlers.get(tool_name)
        if handler is None:
            result = ToolResult(
                False,
                f"I do not have a handler for {tool_name}.",
                {"tool": tool_name},
            )
            self._record(user_request, tool_name, arguments, result, "missing_handler")
            return result

        try:
            call_arguments = dict(arguments)
            if self._handler_accepts_confirmed(handler):
                call_arguments["confirmed"] = confirmed
            result = handler(**call_arguments)
        except TypeError as exc:
            result = ToolResult(False, f"The tool received invalid arguments: {exc}")
        except Exception as exc:
            result = ToolResult(False, f"The local tool failed: {exc}")

        self._record(user_request, tool_name, arguments, result, "confirmed" if confirmed else "allowed")
        return result

    def _handler_accepts_confirmed(self, handler: ToolHandler) -> bool:
        try:
            signature = inspect.signature(handler)
        except (TypeError, ValueError):
            return False
        return "confirmed" in signature.parameters

    def _confirmation_message(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        target = arguments.get("url") or arguments.get("name") or arguments.get("app_name") or tool_name
        return f"Please confirm before I run {tool_name} for {target}."

    def _record(
        self,
        user_request: str,
        tool_name: str,
        arguments: Dict[str, Any],
        result: ToolResult,
        decision: str,
    ) -> None:
        self.audit_log.record(
            user_request=user_request,
            selected_tool=tool_name,
            arguments=arguments,
            success=result.success,
            result=result.message,
            decision=decision,
        )
