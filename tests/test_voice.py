from app.assistant_service import AssistantService
from app.config import Settings
from app.state import AppState
from brain.router import CommandRouter
from brain.router_types import Intent, IntentCategory, RouteResult
from memory.store import MemoryStore
from ui.console_ui import ConsoleUI
from voice.background_wake import BackgroundWakeListener
from voice.text_to_speech import TextToSpeech


def test_tts_cleans_structured_response_for_speech():
    tts = TextToSpeech()

    cleaned = tts._clean_for_speech(
        "\n".join(
            [
                "Route: open_app",
                "Category: local_action",
                "Assistant: Opened Spotify.",
                "Details:",
                "- App: Spotify",
            ]
        )
    )

    assert cleaned == "Opened Spotify."


def test_tts_uses_configured_voice_and_rate(monkeypatch):
    calls = []
    tts = TextToSpeech(Settings(tts_voice="Daniel", tts_rate=185))

    monkeypatch.setattr("voice.text_to_speech.platform.system", lambda: "Darwin")
    monkeypatch.setattr(tts, "_speech_lock", lambda: _NullLock())

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return type("Completed", (), {"returncode": 0, "stderr": "", "stdout": ""})()

    monkeypatch.setattr("voice.text_to_speech.subprocess.run", fake_run)

    tts.speak("Salut, Mihail.")

    assert calls[0][0][:5] == ["say", "-v", "Daniel", "-r", "185"]


def test_tts_uses_openai_when_available(monkeypatch, tmp_path):
    calls = []
    played = []
    tts = TextToSpeech(
        Settings(
            data_dir=tmp_path,
            openai_api_key="sk-test",
            tts_provider="auto",
            openai_tts_model="gpt-4o-mini-tts",
            openai_tts_voice="echo",
            openai_tts_instructions="Vorbește natural.",
        )
    )

    class FakeSpeech:
        def create(self, **kwargs):
            calls.append(kwargs)
            return type("Audio", (), {"read": lambda self: b"mp3"})()

    class FakeClient:
        def __init__(self, api_key):
            self.api_key = api_key
            self.audio = type("AudioResource", (), {"speech": FakeSpeech()})()

    monkeypatch.setattr("voice.text_to_speech.platform.system", lambda: "Darwin")
    monkeypatch.setattr("voice.text_to_speech.OpenAI", FakeClient)
    monkeypatch.setattr(tts, "_play_audio", lambda path: played.append(path))

    tts.speak("Salut, Mihail.")

    assert calls[0]["model"] == "gpt-4o-mini-tts"
    assert calls[0]["voice"] == "echo"
    assert calls[0]["instructions"] == "Vorbește natural."
    assert played


class _NullLock:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return None


def test_voice_turn_disabled_falls_back_to_text(capsys, tmp_path):
    state = AppState(
        settings=Settings(data_dir=tmp_path, voice_enabled=False, use_openai=False),
        memory=MemoryStore(tmp_path / "memory.sqlite3"),
    )
    service = AssistantService(router=CommandRouter(state), state=state, voice=None)
    ui = ConsoleUI(service=service)

    ui._run_voice_turn()

    captured = capsys.readouterr()
    assert "Modul vocal este oprit" in captured.out


class FakeDetector:
    def __init__(self):
        self.called = False

    def wait_for_wake_word(self):
        self.called = True


def test_wake_listener_does_not_start_when_voice_disabled(tmp_path):
    messages = []
    detector = FakeDetector()
    state = AppState(
        settings=Settings(
            data_dir=tmp_path,
            voice_enabled=False,
            wake_enabled=True,
            use_openai=False,
        ),
        memory=MemoryStore(tmp_path / "memory.sqlite3"),
    )
    service = AssistantService(router=CommandRouter(state), state=state, voice=None)
    listener = BackgroundWakeListener(service, detector, on_status=messages.append)

    listener.start()

    assert detector.called is False
    assert "voice mode este oprit" in messages[0]


class FakeVoice:
    def __init__(self):
        self.spoken = []

    def speak(self, text):
        self.spoken.append(text)

    def describe_failure(self, exc):
        return str(exc)


class FakeService:
    def __init__(self, settings):
        self.state = type("State", (), {"settings": settings})()
        self.voice = FakeVoice()
        self.last_result = None

    def startup_greeting(self):
        return "Bună ziua, Mihail. Sunt online."

    def listen_for_seconds(self, seconds):
        self.listened_seconds = seconds
        result = RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.UNSUPPORTED,
            message="Am executat comanda.",
        )
        self.last_result = result
        return type("Turn", (), {"user_text": "test", "result": result})()

    def speak_last(self):
        self.voice.speak(self.last_result.message)

    def describe_voice_failure(self, exc):
        return str(exc)


def test_wake_listener_greets_and_processes_voice_turn(tmp_path):
    messages = []
    settings = Settings(
        data_dir=tmp_path,
        voice_enabled=True,
        wake_enabled=True,
        wake_command_seconds=7,
    )
    service = FakeService(settings)
    listener = BackgroundWakeListener(service, FakeDetector(), on_status=messages.append)

    listener._handle_wake()

    assert service.listened_seconds == 7
    assert any("Te ascult" in message for message in messages)
    assert "Am executat comanda." in service.voice.spoken[-1]


def test_wake_listener_cycles_acknowledgements(tmp_path):
    settings = Settings(
        data_dir=tmp_path,
        voice_enabled=True,
        wake_enabled=True,
        wake_command_seconds=7,
    )
    service = FakeService(settings)
    listener = BackgroundWakeListener(service, FakeDetector())

    first = listener._next_acknowledgement()
    second = listener._next_acknowledgement()

    assert first != second


def test_wake_listener_can_delegate_wake_without_speaking(tmp_path):
    settings = Settings(
        data_dir=tmp_path,
        voice_enabled=True,
        wake_enabled=True,
        wake_command_seconds=7,
    )
    service = FakeService(settings)
    wake_calls = []
    listener = BackgroundWakeListener(
        service,
        FakeDetector(),
        on_wake=lambda: wake_calls.append("wake"),
    )

    listener._handle_wake()

    assert wake_calls == ["wake"]
    assert service.voice.spoken == []
