from app.config import Settings
from app.state import AppState
from brain.orchestrator import OpenAIOrchestrator
from brain.router_types import Intent, IntentCategory
from memory.store import MemoryStore
from tools.result import ToolResult


class FakeClient:
    is_configured = True

    def __init__(self):
        self.calls = []

    def create_response(self, input_items, tools, previous_response_id=None):
        self.calls.append(
            {
                "input_items": input_items,
                "tools": tools,
                "previous_response_id": previous_response_id,
            }
        )
        if previous_response_id is None:
            return {
                "id": "resp_1",
                "output": [
                    {
                        "type": "function_call",
                        "name": "open_app",
                        "call_id": "call_1",
                        "arguments": '{"app_name": "Spotify"}',
                    }
                ],
            }
        return {
            "id": "resp_2",
            "output_text": "Opened Spotify.",
            "output": [],
        }


def test_orchestrator_runs_tool_loop(tmp_path):
    state = AppState(
        settings=Settings(data_dir=tmp_path, openai_api_key="test-key"),
        memory=MemoryStore(tmp_path / "memory.sqlite3"),
    )
    client = FakeClient()

    orchestrator = OpenAIOrchestrator(
        state=state,
        client=client,
        tool_handlers={
            "open_app": lambda app_name: ToolResult(
                True,
                f"Opened {app_name}.",
                {"app": app_name},
            )
        },
    )

    result = orchestrator.respond("Jarvis, open Spotify")

    assert result.intent == Intent.OPEN_APP
    assert result.category == IntentCategory.LOCAL_ACTION
    assert result.message == "Opened Spotify."
    assert client.calls[1]["previous_response_id"] == "resp_1"
    assert client.calls[1]["input_items"][0]["type"] == "function_call_output"
    assert "Opened Spotify" in client.calls[1]["input_items"][0]["output"]
