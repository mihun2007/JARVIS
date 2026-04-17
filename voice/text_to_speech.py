"""Text-to-speech adapters."""

from __future__ import annotations

import platform
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from openai import OpenAI

from app.config import Settings
from voice.errors import VoiceError


class TextToSpeech:
    """Speak text with the local macOS speech engine."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or Settings()
        self.lock_path = Path.home() / ".jarvis-assistant-tts.lock"

    def speak(self, text: str) -> None:
        clean_text = self._clean_for_speech(text)
        if not clean_text:
            return

        if platform.system() != "Darwin":
            raise VoiceError("Text-to-speech is currently implemented for macOS only.")

        if self._should_use_openai():
            try:
                self._speak_with_openai(clean_text)
                return
            except Exception as exc:
                if self.settings.tts_provider.strip().lower() == "openai":
                    raise VoiceError(f"OpenAI text-to-speech failed: {exc}") from exc

        self._speak_with_macos(clean_text)

    def _should_use_openai(self) -> bool:
        provider = self.settings.tts_provider.strip().lower()
        has_key = bool((self.settings.openai_api_key or "").strip().startswith("sk-"))
        return provider in {"auto", "openai"} and has_key

    def _speak_with_openai(self, clean_text: str) -> None:
        audio_dir = self.settings.data_dir / "tts"
        audio_dir.mkdir(parents=True, exist_ok=True)
        client = OpenAI(api_key=self.settings.openai_api_key)
        response = client.audio.speech.create(
            model=self.settings.openai_tts_model,
            voice=self.settings.openai_tts_voice,
            input=clean_text,
            instructions=self.settings.openai_tts_instructions,
            response_format="mp3",
        )
        with tempfile.NamedTemporaryFile(
            suffix=".mp3",
            dir=audio_dir,
            delete=False,
        ) as file:
            audio_path = Path(file.name)
            file.write(response.read())

        try:
            self._play_audio(audio_path)
        finally:
            audio_path.unlink(missing_ok=True)

    def _play_audio(self, audio_path: Path) -> None:
        try:
            with self._speech_lock():
                completed = subprocess.run(
                    ["afplay", str(audio_path)],
                    capture_output=True,
                    check=False,
                    text=True,
                    timeout=60,
                )
        except subprocess.TimeoutExpired as exc:
            raise VoiceError("Playing the generated speech took too long.") from exc
        except OSError as exc:
            raise VoiceError(f"I could not play generated speech: {exc}") from exc

        if completed.returncode != 0:
            error = completed.stderr.strip() or completed.stdout.strip()
            raise VoiceError(f"I could not play generated speech: {error}")

    def _speak_with_macos(self, clean_text: str) -> None:
        command = [
            "say",
            "-v",
            self.settings.tts_voice,
            "-r",
            str(self.settings.tts_rate),
            clean_text,
        ]
        try:
            with self._speech_lock():
                completed = subprocess.run(
                    command,
                    capture_output=True,
                    check=False,
                    text=True,
                    timeout=60,
                )
        except subprocess.TimeoutExpired as exc:
            raise VoiceError("Speaking the response took too long.") from exc
        except OSError as exc:
            raise VoiceError(f"I could not use macOS text-to-speech: {exc}") from exc

        if completed.returncode != 0:
            error = completed.stderr.strip() or completed.stdout.strip()
            raise VoiceError(f"I could not speak the response: {error}")

    def _clean_for_speech(self, text: str) -> str:
        text = re.sub(r"^Route:.*$", "", text, flags=re.MULTILINE)
        text = re.sub(r"^Category:.*$", "", text, flags=re.MULTILINE)
        text = re.sub(r"^Details:.*$", "", text, flags=re.MULTILINE)
        text = re.sub(r"^- .*$", "", text, flags=re.MULTILINE)
        text = text.replace("Assistant:", "").strip()
        return " ".join(text.split())

    def _speech_lock(self):
        return _FileLock(self.lock_path)


class _FileLock:
    """Small interprocess lock so multiple JARVIS UIs do not speak at once."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.file = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = self.path.open("w", encoding="utf-8")
        if platform.system() == "Darwin":
            import fcntl

            fcntl.flock(self.file.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        if self.file is not None:
            if platform.system() == "Darwin":
                import fcntl

                fcntl.flock(self.file.fileno(), fcntl.LOCK_UN)
            self.file.close()
