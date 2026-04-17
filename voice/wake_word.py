"""Simple clap-based wake detector."""

from __future__ import annotations

import time
import logging
from dataclasses import dataclass

from app.config import Settings
from voice.errors import VoiceError


@dataclass
class WakeWordDetector:
    """Detect two sharp claps from microphone amplitude peaks."""

    settings: Settings

    def wait_for_wake_word(self) -> None:
        """Block until a double-clap pattern is detected."""
        try:
            import numpy as np
            import sounddevice as sd
        except ImportError as exc:
            raise VoiceError(
                "Wake mode needs sounddevice and numpy. Run pip install -r requirements.txt."
            ) from exc

        detected = False
        last_clap = 0.0
        clap_count = 0
        min_gap = self.settings.wake_min_clap_gap_ms / 1000
        max_gap = self.settings.wake_max_clap_gap_ms / 1000
        logger = logging.getLogger(__name__)
        logger.info(
            "wake detector listening threshold=%s min_gap_ms=%s max_gap_ms=%s",
            self.settings.wake_clap_threshold,
            self.settings.wake_min_clap_gap_ms,
            self.settings.wake_max_clap_gap_ms,
        )

        def callback(indata, frames_count, time_info, status) -> None:
            nonlocal detected, last_clap, clap_count
            if detected:
                return

            if status:
                logger.debug("wake detector audio status=%s", status)

            peak = float(np.max(np.abs(indata)))
            if peak < self.settings.wake_clap_threshold:
                return

            now = time.monotonic()
            gap = now - last_clap if last_clap else 0.0
            if not last_clap or gap > max_gap:
                clap_count = 1
                logger.info("wake detector heard first clap peak=%.3f", peak)
            elif gap >= min_gap:
                clap_count += 1
                logger.info(
                    "wake detector heard clap %s peak=%.3f gap_ms=%s",
                    clap_count,
                    peak,
                    int(gap * 1000),
                )
            else:
                return

            last_clap = now
            if clap_count >= 2:
                detected = True
                logger.info("wake detector double clap detected")

        try:
            with sd.InputStream(
                samplerate=self.settings.voice_sample_rate,
                channels=self.settings.voice_channels,
                callback=callback,
            ):
                while not detected:
                    sd.sleep(50)
        except Exception as exc:
            raise VoiceError(f"Wake mode could not listen to the microphone: {exc}") from exc
