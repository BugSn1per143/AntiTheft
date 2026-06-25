"""Siren alarm engine.

Generates a loud, oscillating two-tone "police" style siren WAV on first use and
loops it through the default audio device. The siren keeps playing until it is
explicitly silenced (which the rest of the app only allows with a correct PIN).
"""

import os
import struct
import threading
import wave

import numpy as np

from . import config

SIREN_PATH = os.path.join(config.DATA_DIR, "siren.wav")

SAMPLE_RATE = 44100


def _generate_siren(path, volume=1.0, seconds=4):
    """Create an oscillating two-tone siren and write it to a WAV file."""
    config._ensure_dir()
    t = np.linspace(0, seconds, int(SAMPLE_RATE * seconds), endpoint=False)

    # sweep the pitch up and down ~2 times per second -> classic wailing siren
    sweep = 2.0
    base = 700.0      # Hz
    span = 500.0      # Hz
    inst_freq = base + span * (0.5 * (1 + np.sin(2 * np.pi * sweep * t)))
    phase = 2 * np.pi * np.cumsum(inst_freq) / SAMPLE_RATE
    wave_data = np.sin(phase)

    # add a harsh harmonic so it sounds alarming rather than musical
    wave_data += 0.4 * np.sin(2 * phase)
    wave_data /= np.max(np.abs(wave_data))

    volume = max(0.0, min(1.0, float(volume)))
    samples = (wave_data * volume * 32767).astype(np.int16)

    with wave.open(path, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(samples.tobytes())


class Alarm:
    """Controls siren playback in a background thread."""

    def __init__(self):
        self._active = False
        self._lock = threading.Lock()
        self._reason = None
        self._winsound = None
        try:
            import winsound  # Windows only
            self._winsound = winsound
        except ImportError:
            self._winsound = None
        self._ensure_siren()

    def _ensure_siren(self):
        cfg = config.load()
        if not os.path.exists(SIREN_PATH):
            try:
                _generate_siren(SIREN_PATH, cfg.get("siren_volume", 1.0))
            except Exception:
                pass

    def regenerate(self, volume):
        """Rebuild the siren file at a new volume."""
        try:
            _generate_siren(SIREN_PATH, volume)
        except Exception:
            pass

    @property
    def active(self):
        return self._active

    @property
    def reason(self):
        return self._reason

    def trigger(self, reason="Unknown"):
        """Start the siren if not already wailing."""
        with self._lock:
            self._reason = reason
            if self._active:
                return
            self._active = True
            self._play_loop()

    def _play_loop(self):
        if not self._winsound or not os.path.exists(SIREN_PATH):
            # fallback: rapid system beeps in a thread
            threading.Thread(target=self._beep_fallback, daemon=True).start()
            return
        flags = (
            self._winsound.SND_FILENAME
            | self._winsound.SND_ASYNC
            | self._winsound.SND_LOOP
        )
        self._winsound.PlaySound(SIREN_PATH, flags)

    def _beep_fallback(self):
        import time
        while self._active and self._winsound:
            for freq in (900, 1300):
                if not self._active:
                    break
                try:
                    self._winsound.Beep(freq, 400)
                except RuntimeError:
                    time.sleep(0.4)

    def silence(self):
        """Stop the siren completely."""
        with self._lock:
            self._active = False
            self._reason = None
            if self._winsound:
                try:
                    self._winsound.PlaySound(None, self._winsound.SND_PURGE)
                except Exception:
                    pass
