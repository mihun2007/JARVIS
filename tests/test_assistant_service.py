from app.assistant_service import AssistantService
from app.config import Settings
from app.state import AppState
from brain.router import CommandRouter
from memory.store import MemoryStore
from safety.tool_executor import PendingAction
from screen.analyzer import ScreenAnalysisError


def test_assistant_service_records_chat_history(tmp_path):
    state = AppState(
        settings=Settings(data_dir=tmp_path, use_openai=False),
        memory=MemoryStore(tmp_path / "memory.sqlite3"),
    )
    service = AssistantService(router=CommandRouter(state), state=state, voice=None)

    turn = service.send_text("status")

    assert "JARVIS local status" in turn.result.message
    assert service.history[0].role == "user"
    assert service.history[1].role == "assistant"
    assert service.last_result == turn.result


def test_startup_greeting_is_romanian_and_named(tmp_path):
    state = AppState(
        settings=Settings(data_dir=tmp_path, user_name="Mihail", use_openai=False),
        memory=MemoryStore(tmp_path / "memory.sqlite3"),
    )
    service = AssistantService(router=CommandRouter(state), state=state, voice=None)

    greeting = service.startup_greeting()

    assert "Mihail" in greeting
    assert greeting.startswith(("Bună dimineața", "Bună ziua", "Bună seara", "Bună noaptea"))


class FakeScreenAnalyzer:
    def analyze(self, user_question):
        return f"Analiză ecran: {user_question}"


class FailingScreenAnalyzer:
    def analyze(self, user_question):
        raise ScreenAnalysisError("Nu pot captura ecranul.")


def test_screen_question_uses_screen_analyzer(tmp_path):
    state = AppState(
        settings=Settings(data_dir=tmp_path, use_openai=False),
        memory=MemoryStore(tmp_path / "memory.sqlite3"),
    )
    service = AssistantService(
        router=CommandRouter(state),
        state=state,
        voice=None,
        screen_analyzer=FakeScreenAnalyzer(),
    )

    turn = service.send_text("Jarvis, ce vezi pe ecran?")

    assert "Analiză ecran" in turn.result.message
    assert turn.result.details["mode"] == "screen_analysis"


def test_screen_question_reports_capture_error(tmp_path):
    state = AppState(
        settings=Settings(data_dir=tmp_path, use_openai=False),
        memory=MemoryStore(tmp_path / "memory.sqlite3"),
    )
    service = AssistantService(
        router=CommandRouter(state),
        state=state,
        voice=None,
        screen_analyzer=FailingScreenAnalyzer(),
    )

    turn = service.send_text("Jarvis, cum rezolv asta?")

    assert turn.result.handled is False
    assert "Nu pot captura ecranul" in turn.result.message


def test_confirmation_does_not_loop_for_unknown_workflow(tmp_path):
    policy_path = tmp_path / "permissions.json"
    policy_path.write_text(
        '{"safe_tools": ["run_workflow"], "confirmation_required": ["run_workflow"], "confirmation_exemptions": {}, "blocked_tools": []}',
        encoding="utf-8",
    )
    state = AppState(
        settings=Settings(
            data_dir=tmp_path,
            use_openai=False,
            permission_policy_path=policy_path,
        ),
        memory=MemoryStore(tmp_path / "memory.sqlite3"),
    )
    service = AssistantService(router=CommandRouter(state), state=state, voice=None)
    service.pending_action = PendingAction(
        user_request="Realtime voice request",
        tool_name="run_workflow",
        arguments={"name": "trading_mode"},
    )

    turn = service.send_text("yes")

    assert turn.result.handled is False
    assert "Nu cunosc workflow-ul 'trading mode'" in turn.result.message
    assert service.pending_action is None
