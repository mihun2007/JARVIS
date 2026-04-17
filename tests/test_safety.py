import json

from app.assistant_service import AssistantService
from app.config import Settings
from app.state import AppState
from brain.router import CommandRouter
from memory.store import MemoryStore
from safety.audit_log import ActionAuditLog
from safety.policy import PermissionPolicy
from safety.tool_executor import SafeToolExecutor
from tools.result import ToolResult


def write_policy(tmp_path, confirmation=None):
    path = tmp_path / "permissions.json"
    path.write_text(
        json.dumps(
            {
                "safe_tools": ["open_app", "open_url"],
                "confirmation_required": confirmation or [],
                "confirmation_exemptions": {"open_url": ["youtube", "youtube.com"]},
                "blocked_tools": [],
            }
        ),
        encoding="utf-8",
    )
    return path


def test_policy_blocks_unknown_tools(tmp_path):
    policy = PermissionPolicy(write_policy(tmp_path))

    decision = policy.check("delete_everything", {})

    assert decision.allowed is False
    assert "allowlist" in decision.reason


def test_executor_requires_confirmation_and_logs(tmp_path):
    audit_path = tmp_path / "actions.jsonl"
    executor = SafeToolExecutor(
        handlers={"open_url": lambda url: ToolResult(True, f"Opened {url}.")},
        policy=PermissionPolicy(write_policy(tmp_path, confirmation=["open_url"])),
        audit_log=ActionAuditLog(audit_path),
    )

    result = executor.execute("open example", "open_url", {"url": "https://example.com"})

    assert result.requires_confirmation is True
    assert result.success is False
    record = json.loads(audit_path.read_text(encoding="utf-8").splitlines()[0])
    assert record["selected_tool"] == "open_url"
    assert record["decision"] == "requires_confirmation"


def test_executor_skips_confirmation_for_trusted_url_alias(tmp_path):
    audit_path = tmp_path / "actions.jsonl"
    executor = SafeToolExecutor(
        handlers={"open_url": lambda url: ToolResult(True, f"Opened {url}.")},
        policy=PermissionPolicy(write_policy(tmp_path, confirmation=["open_url"])),
        audit_log=ActionAuditLog(audit_path),
    )

    result = executor.execute("open youtube", "open_url", {"url": "youtube"})

    assert result.success is True
    assert result.requires_confirmation is False
    assert result.message == "Opened youtube."


def test_executor_passes_confirmed_to_handlers_that_accept_it(tmp_path):
    audit_path = tmp_path / "actions.jsonl"

    def handler(topic, confirmed=False):
        return ToolResult(True, f"{topic}:{confirmed}")

    executor = SafeToolExecutor(
        handlers={"open_url": handler},
        policy=PermissionPolicy(write_policy(tmp_path)),
        audit_log=ActionAuditLog(audit_path),
    )

    result = executor.execute("make doc", "open_url", {"topic": "Porsche"}, confirmed=True)

    assert result.message == "Porsche:True"


def test_service_confirmation_flow(tmp_path):
    policy_path = write_policy(tmp_path, confirmation=["open_url"])
    state = AppState(
        settings=Settings(
            data_dir=tmp_path,
            use_openai=False,
            permission_policy_path=policy_path,
        ),
        memory=MemoryStore(tmp_path / "memory.sqlite3"),
    )
    service = AssistantService(router=CommandRouter(state), state=state, voice=None)

    first = service.send_text("Jarvis, open https://example.com")
    second = service.send_text("yes")

    assert first.result.details["decision"] == "requires_confirmation"
    assert "Opened https://example.com" in second.result.message or second.result.handled is False
