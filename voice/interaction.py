"""One-shot voice interaction flow."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from voice.audio_recorder import AudioRecorder
from voice.errors import VoiceError
from voice.speech_to_text import SpeechToText
from voice.text_to_speech import TextToSpeech


@dataclass(frozen=True)
class VoiceTurn:
    """Result of one push-to-talk capture."""

    transcript: str
    audio_path: Path


class VoiceInteraction:
    """Coordinate recording, transcription, and speech output."""

    def __init__(
        self,
        recorder: AudioRecorder,
        speech_to_text: SpeechToText,
        text_to_speech: TextToSpeech,
    ) -> None:
        self.recorder = recorder
        self.speech_to_text = speech_to_text
        self.text_to_speech = text_to_speech

    def listen_once(self) -> VoiceTurn:
        audio_path = self.recorder.record_until_enter()
        transcript = self.speech_to_text.transcribe(audio_path)
        return VoiceTurn(transcript=transcript, audio_path=audio_path)

    def listen_for_seconds(self, seconds: int) -> VoiceTurn:
        audio_path = self.recorder.record_for_seconds(seconds)
        transcript = self.speech_to_text.transcribe(audio_path)
        return VoiceTurn(transcript=transcript, audio_path=audio_path)

    def speak(self, text: str) -> None:
        self.text_to_speech.speak(text)

    def describe_failure(self, exc: Exception) -> str:
        if isinstance(exc, VoiceError):
            return str(exc)
        return f"Voice mode failed: {exc}"
