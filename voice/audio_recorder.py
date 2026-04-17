"""Push-to-talk audio recording."""

from __future__ import annotations

import tempfile
import threading
from pathlib import Path
from typing import List

from app.config import Settings
from voice.errors import VoiceError


class AudioRecorder:
    """Record microphone audio until the user presses Enter."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def record_until_enter(self) -> Path:
        """Record a WAV file with a simple press-to-stop flow."""
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise VoiceError(
                "Voice recording needs sounddevice and soundfile. Run pip install -r requirements.txt."
            ) from exc

        frames: List[object] = []
        def callback(indata, frames_count, time_info, status) -> None:
            if status:
                # Keep recording; sounddevice status is often a recoverable warning.
                pass
            frames.append(indata.copy())

        print("JARVIS: Recording. Press Enter to stop.")
        stopper = threading.Thread(target=input, daemon=True)
        stopper.start()

        try:
            with sd.InputStream(
                samplerate=self.settings.voice_sample_rate,
                channels=self.settings.voice_channels,
                callback=callback,
            ):
                while stopper.is_alive():
                    sd.sleep(100)
        except Exception as exc:
            raise VoiceError(f"I could not record from the microphone: {exc}") from exc
        if not frames:
            raise VoiceError("I did not capture any audio.")

        return self._write_frames(frames)

    def record_for_seconds(self, seconds: int) -> Path:
        """Record a fixed-duration WAV file for desktop push-to-talk."""
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise VoiceError(
                "Voice recording needs sounddevice and soundfile. Run pip install -r requirements.txt."
            ) from exc

        if seconds <= 0:
            raise VoiceError("Recording duration must be greater than zero.")

        try:
            audio = sd.rec(
                int(seconds * self.settings.voice_sample_rate),
                samplerate=self.settings.voice_sample_rate,
                channels=self.settings.voice_channels,
            )
            sd.wait()
        except Exception as exc:
            raise VoiceError(f"I could not record from the microphone: {exc}") from exc

        return self._write_audio(audio)

    def _write_frames(self, frames: List[object]) -> Path:
        try:
            import numpy as np
        except ImportError as exc:
            raise VoiceError("Voice recording needs numpy through sounddevice.") from exc

        return self._write_audio(np.concatenate(frames, axis=0))

    def _write_audio(self, audio: object) -> Path:
        try:
            import soundfile as sf
        except ImportError as exc:
            raise VoiceError(
                "Voice recording needs soundfile. Run pip install -r requirements.txt."
            ) from exc

        fd, name = tempfile.mkstemp(suffix=".wav")
        output_path = Path(name)
        try:
            import os

            os.close(fd)
        except OSError:
            pass

        try:
            sf.write(output_path, audio, self.settings.voice_sample_rate)
        except Exception as exc:
            raise VoiceError(f"I could not save the recording: {exc}") from exc

        return output_path
