#!/usr/bin/env python3
"""Print live microphone peaks to help tune clap wake detection."""

from __future__ import annotations

import sys
import time
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings


def main() -> None:
    try:
        import numpy as np
        import sounddevice as sd
    except ImportError as exc:
        raise SystemExit("Install voice dependencies first: pip install -r requirements.txt") from exc

    threshold = settings.wake_clap_threshold
    last_print = 0.0
    print("Listening for microphone peaks. Press Ctrl+C to stop.")
    print(f"Current clap threshold: {threshold}")
    print("Clap twice and watch whether the peak rises above the threshold.")

    def callback(indata, frames_count, time_info, status) -> None:
        nonlocal last_print
        peak = float(np.max(np.abs(indata)))
        now = time.monotonic()
        if peak >= threshold or now - last_print > 0.5:
            marker = "CLAP?" if peak >= threshold else ""
            print(f"peak={peak:.3f} {marker}", flush=True)
            last_print = now

    try:
        with sd.InputStream(
            samplerate=settings.voice_sample_rate,
            channels=settings.voice_channels,
            callback=callback,
        ):
            while True:
                sd.sleep(100)
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
