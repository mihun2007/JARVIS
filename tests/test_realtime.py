import json
import threading
import urllib.request

from app.config import Settings
from app.state import AppState
from brain.tools_schema import get_realtime_tool_schemas
from brain.router import CommandRouter
from memory.store import MemoryStore
from ui.web_ui import WebUI
from voice.realtime_server import RealtimeSessionServer, RealtimeUnavailableError


def test_realtime_server_unavailable_without_real_key(tmp_path):
    settings = Settings(
        data_dir=tmp_path,
        openai_api_key="sk-your-key-here",
        realtime_enabled=True,
    )
    server = RealtimeSessionServer(settings)

    assert server.is_available() is False
    try:
        server.create_client_secret()
    except RealtimeUnavailableError as exc:
        assert "Realtime is unavailable" in str(exc)
    else:
        raise AssertionError("Expected RealtimeUnavailableError")


def test_realtime_tool_schemas_do_not_include_strict():
    schemas = get_realtime_tool_schemas()

    assert schemas
    assert all("strict" not in schema for schema in schemas)


def test_web_ui_uses_session_bound_realtime_endpoint():
    from ui.web_ui import HTML

    assert 'fetch("https://api.openai.com/v1/realtime/calls"' in HTML
    assert "api.openai.com/v1/realtime/calls?model=" not in HTML
    assert "api.openai.com/v1/realtime?model=" not in HTML


def test_web_state_reports_realtime_unavailable(tmp_path):
    state = AppState(
        settings=Settings(
            data_dir=tmp_path,
            openai_api_key="sk-your-key-here",
            use_openai=False,
        ),
        memory=MemoryStore(tmp_path / "memory.sqlite3"),
    )
    ui = WebUI(build_service_for_state(state))
    handler = ui._make_handler()
    server = ui._create_server("127.0.0.1", 0, handler)
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    host, port = server.server_address

    with urllib.request.urlopen(f"http://{host}:{port}/api/state", timeout=3) as response:
        payload = json.loads(response.read().decode("utf-8"))

    server.server_close()
    assert payload["realtime_available"] is False
    assert "startup_greeting" in payload
    assert "Mihail" in payload["startup_greeting"]


def build_service_for_state(state):
    from app.assistant_service import AssistantService

    return AssistantService(router=CommandRouter(state), state=state, voice=None)
