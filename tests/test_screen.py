import subprocess
from pathlib import Path

from app.config import Settings
from screen.analyzer import ScreenAnalyzer
from screen.capture import ScreenCapture


def test_screen_capture_uses_macos_screencapture(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        output = Path(command[-1])
        output.write_bytes(b"png")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("screen.capture.platform.system", lambda: "Darwin")
    monkeypatch.setattr("screen.capture.subprocess.run", fake_run)

    path = ScreenCapture(Settings(screen_capture_dir=tmp_path / "screenshots")).capture()

    assert path.exists()
    assert calls[0][0] == "screencapture"


class FakeCapture:
    def __init__(self, path):
        self.path = path

    def capture(self):
        return self.path


class FakeClient:
    is_configured = True

    def __init__(self):
        self.calls = []

    def create_response(
        self,
        input_items,
        tools=None,
        previous_response_id=None,
        model=None,
        reasoning=None,
        max_output_tokens=None,
    ):
        self.calls.append(
            {
                "input_items": input_items,
                "tools": tools,
                "previous_response_id": previous_response_id,
                "model": model,
                "reasoning": reasoning,
                "max_output_tokens": max_output_tokens,
            }
        )
        return {"output_text": "Pe ecran văd o eroare. Apasă butonul Retry."}


def test_screen_analyzer_sends_input_image(tmp_path):
    screenshot = tmp_path / "screen.png"
    screenshot.write_bytes(b"fake image bytes")
    client = FakeClient()
    analyzer = ScreenAnalyzer(
        settings=Settings(
            openai_api_key="sk-test",
            screen_image_detail="original",
            screen_model="gpt-5.4",
            screen_reasoning_effort="xhigh",
            screen_max_output_tokens=1200,
        ),
        capture=FakeCapture(screenshot),
        client=client,
    )

    answer = analyzer.analyze("ce vezi?")
    content = client.calls[0]["input_items"][0]["content"]

    assert "Retry" in answer
    assert content[1]["type"] == "input_image"
    assert content[1]["image_url"].startswith("data:image/png;base64,")
    assert content[1]["detail"] == "original"
    assert client.calls[0]["model"] == "gpt-5.4"
    assert client.calls[0]["reasoning"] == {"effort": "xhigh"}
    assert client.calls[0]["max_output_tokens"] == 1200


def test_screen_prompt_prioritizes_visible_text(tmp_path):
    screenshot = tmp_path / "screen.png"
    screenshot.write_bytes(b"fake image bytes")
    analyzer = ScreenAnalyzer(
        settings=Settings(openai_api_key="sk-test"),
        capture=FakeCapture(screenshot),
        client=FakeClient(),
    )

    prompt = analyzer._build_prompt("ce masina este?")

    assert "Textul de pe ecran are prioritate" in prompt
    assert "Dacă pe ecran scrie Porsche, spune Porsche" in prompt
    assert "nu ghici" in prompt
