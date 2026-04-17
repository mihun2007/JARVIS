from tools.result import ToolResult
from tools.workflow_engine import WorkflowDefinition, WorkflowEngine, WorkflowStep


class FakeAppLauncher:
    def __init__(self, failures=None):
        self.failures = set(failures or [])

    def open_app(self, app_name):
        if app_name in self.failures:
            return ToolResult(False, f"Could not open {app_name}.", {"app": app_name})
        return ToolResult(True, f"Opened {app_name}.", {"app": app_name})


class FakeBrowserTools:
    def open_browser(self):
        return ToolResult(True, "Opened browser.", {"target": "browser"})

    def open_url(self, url):
        return ToolResult(True, f"Opened {url}.", {"url": url})


def test_workflow_engine_success():
    engine = WorkflowEngine(FakeAppLauncher(), FakeBrowserTools())
    workflow = WorkflowDefinition(
        name="coding_mode",
        steps=[
            WorkflowStep(tool="open_browser"),
            WorkflowStep(tool="open_app", app_name="Cursor"),
            WorkflowStep(tool="open_url", url="https://github.com"),
        ],
    )

    result = engine.run(workflow)

    assert result.success is True
    assert result.details["opened"] == "browser, Cursor, https://github.com"


def test_workflow_engine_partial_failure_continues():
    engine = WorkflowEngine(FakeAppLauncher(failures={"Telegram"}), FakeBrowserTools())
    workflow = WorkflowDefinition(
        name="work_mode",
        steps=[
            WorkflowStep(tool="open_browser"),
            WorkflowStep(tool="open_app", app_name="Telegram"),
            WorkflowStep(tool="open_app", app_name="Cursor"),
        ],
    )

    result = engine.run(workflow)

    assert result.success is False
    assert result.details["opened"] == "browser, Cursor"
    assert "Telegram" in result.details["failed"]
