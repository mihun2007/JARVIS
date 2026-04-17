"""Safe local workflow automation tools."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from tools.app_launcher import AppLauncher
from tools.browser_tools import BrowserTools
from tools.workflow_engine import (
    WorkflowDefinition,
    WorkflowEngine,
    WorkflowRegistry,
    WorkflowStep,
)
from tools.result import ToolResult


class WorkflowTools:
    """Small, explicit workflows composed from safe local tools."""

    def __init__(
        self,
        app_launcher: AppLauncher,
        browser_tools: BrowserTools,
        registry_path: Optional[Path] = None,
    ) -> None:
        self.app_launcher = app_launcher
        self.browser_tools = browser_tools
        self.engine = WorkflowEngine(app_launcher, browser_tools)
        self.registry = WorkflowRegistry(registry_path) if registry_path else None

    def open_work_setup(self) -> ToolResult:
        """Open the configured work setup apps."""
        return self.run_workflow("work_mode")

    def run_workflow(self, name: str) -> ToolResult:
        """Run a named built-in workflow from the registry."""
        if self.registry is None:
            return ToolResult(False, "No workflow registry is configured.")

        workflow = self.registry.get(name)
        if workflow is None:
            return ToolResult(
                False,
                f"I do not know the workflow '{name}'.",
                {"workflow": name},
            )
        return self.engine.run(workflow)

    def open_workflow(self, name: str, targets: List[str]) -> ToolResult:
        """Run a memory-defined workflow made of app aliases or app names."""
        steps = [
            WorkflowStep(tool="open_browser")
            if self._normalize(target) == "browser"
            else WorkflowStep(tool="open_app", app_name=target)
            for target in targets
        ]
        return self.engine.run(
            WorkflowDefinition(
                name=self._normalize(name).replace(" ", "_"),
                steps=steps,
            )
        )

    def list_workflows(self) -> List[Dict[str, str]]:
        if self.registry is None:
            return []
        return [
            {
                "name": workflow.name,
                "description": workflow.description,
                "steps": ", ".join(self._describe_step(step) for step in workflow.steps),
            }
            for workflow in self.registry.list()
        ]

    def _describe_step(self, step: WorkflowStep) -> str:
        if step.tool == "open_browser":
            return "browser"
        if step.tool == "open_url":
            return step.url or "url"
        if step.tool == "open_app":
            return step.app_name or "app"
        return step.tool

    def _normalize(self, value: str) -> str:
        return " ".join(value.strip().lower().split())
