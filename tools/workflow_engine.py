"""Workflow registry and execution engine."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from tools.app_launcher import AppLauncher
from tools.browser_tools import BrowserTools
from tools.result import ToolResult


@dataclass(frozen=True)
class WorkflowStep:
    """One safe local workflow step."""

    tool: str
    app_name: Optional[str] = None
    url: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, str]) -> "WorkflowStep":
        return cls(
            tool=str(data.get("tool", "")).strip(),
            app_name=data.get("app_name"),
            url=data.get("url"),
        )


@dataclass(frozen=True)
class WorkflowDefinition:
    """A named routine made of safe local steps."""

    name: str
    steps: List[WorkflowStep]
    description: str = ""


@dataclass(frozen=True)
class WorkflowStepResult:
    """Execution result for one workflow step."""

    label: str
    result: ToolResult


class WorkflowRegistry:
    """Load built-in workflows from JSON."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.logger = logging.getLogger(__name__)
        self.workflows = self._load()

    def get(self, name: str) -> Optional[WorkflowDefinition]:
        return self.workflows.get(self.normalize_name(name))

    def list(self) -> List[WorkflowDefinition]:
        return [self.workflows[key] for key in sorted(self.workflows)]

    def normalize_name(self, name: str) -> str:
        return "_".join(name.strip().lower().replace("-", "_").split())

    def _load(self) -> Dict[str, WorkflowDefinition]:
        if not self.path.exists():
            return {}

        try:
            with self.path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, json.JSONDecodeError) as exc:
            self.logger.warning("could not load workflow registry: %s", exc)
            return {}

        workflows = {}
        for raw_name, raw_definition in data.items():
            name = self.normalize_name(raw_name)
            steps = [
                WorkflowStep.from_dict(step)
                for step in raw_definition.get("steps", [])
                if isinstance(step, dict)
            ]
            workflows[name] = WorkflowDefinition(
                name=name,
                steps=steps,
                description=str(raw_definition.get("description", "")),
            )
        return workflows


class WorkflowEngine:
    """Execute safe workflow steps in sequence."""

    def __init__(self, app_launcher: AppLauncher, browser_tools: BrowserTools) -> None:
        self.app_launcher = app_launcher
        self.browser_tools = browser_tools
        self.logger = logging.getLogger(__name__)

    def run(self, workflow: WorkflowDefinition) -> ToolResult:
        step_results = []
        self.logger.info("workflow=%s starting steps=%s", workflow.name, len(workflow.steps))

        for step in workflow.steps:
            result = self._run_step(step)
            label = self._label_step(step)
            step_results.append(WorkflowStepResult(label=label, result=result))
            self.logger.info(
                "workflow=%s step=%s success=%s result=%r",
                workflow.name,
                label,
                result.success,
                result.message,
            )

        opened = [step.label for step in step_results if step.result.success]
        failed = [
            f"{step.label}: {step.result.message}"
            for step in step_results
            if not step.result.success
        ]

        details = {
            "workflow": workflow.name,
            "opened": ", ".join(opened) if opened else "none",
        }
        if failed:
            details["failed"] = " | ".join(failed)
            return ToolResult(
                False,
                f"I ran {workflow.name}, but some steps need attention.",
                details,
            )

        return ToolResult(
            True,
            f"{workflow.name.replace('_', ' ').title()} is ready.",
            details,
        )

    def _run_step(self, step: WorkflowStep) -> ToolResult:
        if step.tool == "open_browser":
            return self.browser_tools.open_browser()
        if step.tool == "open_url":
            return self.browser_tools.open_url(step.url or "")
        if step.tool == "open_app":
            return self.app_launcher.open_app(step.app_name or "")
        return ToolResult(False, f"Unknown workflow step: {step.tool}")

    def _label_step(self, step: WorkflowStep) -> str:
        if step.tool == "open_browser":
            return "browser"
        if step.tool == "open_url":
            return step.url or "url"
        if step.tool == "open_app":
            return step.app_name or "app"
        return step.tool
