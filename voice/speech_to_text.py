"""Speech-to-text adapters."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from voice.errors import VoiceError


class SpeechToText:
    """Transcribe recorded audio with OpenAI when configured."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def transcribe(self, audio_path: Path) -> str:
        key = (self.settings.openai_api_key or "").strip()
        if not key or key == "sk-your-key-here":
            raise VoiceError("Voice transcription needs OPENAI_API_KEY in your environment.")

        try:
            from openai import OpenAI
        except ImportError as exc:
            raise VoiceError(
                "Voice transcription needs the openai package. Run pip install -r requirements.txt."
            ) from exc

        try:
            client = OpenAI(api_key=key)
            with audio_path.open("rb") as audio_file:
                result = client.audio.transcriptions.create(
                    model=self.settings.voice_transcription_model,
                    file=audio_file,
                )
        except Exception as exc:
            raise VoiceError(f"I could not transcribe the audio: {exc}") from exc

        text = getattr(result, "text", "") or ""
        text = text.strip()
        if not text:
            raise VoiceError("I could not hear a command in that recording.")
        return text
