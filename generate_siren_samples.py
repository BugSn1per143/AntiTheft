"""Generate a few different siren styles as WAV samples so the owner can listen
and pick a favourite. These write to ./siren_samples/ - play them, choose one,
and that style gets wired into guardian/alarm.py as the real siren.

Run:  python generate_siren_samples.py
"""

import os
import wave

import numpy as np

SAMPLE_RATE = 44100
SECONDS = 5
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "siren_samples")


def _write(name, wave_data, volume=0.9):
    """Normalise, apply volume and write a mono 16-bit WAV."""
    wave_data = wave_data / (np.max(np.abs(wave_data)) or 1.0)
    samples = (wave_data * max(0.0, min(1.0, volume)) * 32767).astype(np.int16)
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, name)
    with wave.open(path, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(samples.tobytes())
    print("wrote", path)


def _t():
    return np.linspace(0, SECONDS, int(SAMPLE_RATE * SECONDS), endpoint=False)


# 1) CURRENT - classic police two-tone wail (here for comparison)
def police():
    t = _t()
    inst = 700.0 + 500.0 * (0.5 * (1 + np.sin(2 * np.pi * 2.0 * t)))
    phase = 2 * np.pi * np.cumsum(inst) / SAMPLE_RATE
    w = np.sin(phase) + 0.4 * np.sin(2 * phase)
    return w


# 2) HACKER / SYSTEM-BREACH - dark dissonant drone + glitchy high stabs.
#    A deep growling sub-bass, a beating tritone pair (sounds "wrong"/menacing),
#    and a descending digital glitch every half second. Lightly distorted.
def hacker():
    t = _t()
    sub = np.sin(2 * np.pi * 55.0 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3.0 * t))   # growling bass
    # tritone beating pair -> tense, unresolved, "alarming"
    diss = np.sin(2 * np.pi * 220.0 * t) + np.sin(2 * np.pi * 311.1 * t)
    # descending glitch stab twice a second
    gl_rate = 2.0
    saw = (t * gl_rate) % 1.0
    glitch_freq = 1800.0 - 1400.0 * saw
    glitch = np.sign(np.sin(2 * np.pi * np.cumsum(glitch_freq) / SAMPLE_RATE)) * (saw < 0.5)
    w = 1.0 * sub + 0.7 * diss + 0.5 * glitch
    w = np.tanh(2.2 * w)          # soft distortion -> harsh, electronic
    return w


# 3) AIR-RAID KLAXON - slow ominous rising/falling wail (WWII siren).
def airraid():
    t = _t()
    inst = 480.0 + 320.0 * (0.5 * (1 + np.sin(2 * np.pi * 0.45 * t)))   # very slow sweep
    phase = 2 * np.pi * np.cumsum(inst) / SAMPLE_RATE
    w = np.sin(phase) + 0.5 * np.sin(2 * phase) + 0.25 * np.sin(3 * phase)
    return w


# 4) ATTACK ALARM - harsh, piercing fast warble + sub pulse. Very aggressive.
def attack():
    t = _t()
    warble = 900.0 + 600.0 * np.sign(np.sin(2 * np.pi * 7.0 * t))   # jumps between two pitches fast
    phase = 2 * np.pi * np.cumsum(warble) / SAMPLE_RATE
    square = np.sign(np.sin(phase))                                  # square wave = buzzy/harsh
    pulse = np.sin(2 * np.pi * 70.0 * t) * (np.sin(2 * np.pi * 7.0 * t) > 0)   # sub-bass throb
    w = 1.0 * square + 0.6 * pulse
    w = np.clip(w * 1.5, -1, 1)
    return w


# 5) HACKER MIXED - the CURRENT police wail with extra layers mixed on top:
#    fast "beep-beep" digital alerts + a low "tooq-tooq" knock pulse + a menacing
#    sub-bass drone and a descending glitch sweep. Movie "system under attack" vibe.
def _beep_layer(t, n, tone_hz=1250.0, period=1.0, offsets=(0.0, 0.20), length=0.09):
    """Short windowed beeps repeating every `period` seconds (clean, no clicks)."""
    out = np.zeros(n)
    tone = np.sin(2 * np.pi * tone_hz * t)
    L = int(length * SAMPLE_RATE)
    win = np.hanning(L)                      # fade in + out -> no click
    for cyc in np.arange(0, SECONDS, period):
        for off in offsets:
            s = int((cyc + off) * SAMPLE_RATE)
            e = min(s + L, n)
            if 0 <= s < n:
                out[s:e] += tone[s:e] * win[:e - s]
    return out


def _knock_layer(t, n, tone_hz=150.0, period=1.0, offsets=(0.0, 0.30), length=0.13):
    """Low percussive 'tooq tooq' knocks with a fast decay."""
    out = np.zeros(n)
    L = int(length * SAMPLE_RATE)
    local = np.arange(L) / SAMPLE_RATE
    env = np.exp(-local * 32.0)              # sharp attack, quick decay
    knock = np.sin(2 * np.pi * tone_hz * local) * env
    for cyc in np.arange(0, SECONDS, period):
        for off in offsets:
            s = int((cyc + off) * SAMPLE_RATE)
            e = min(s + L, n)
            if 0 <= s < n:
                out[s:e] += knock[:e - s]
    return out


def hacker_mixed():
    t = _t()
    n = len(t)

    # base = the current police two-tone wail (a touch tamed so layers cut through)
    inst = 700.0 + 500.0 * (0.5 * (1 + np.sin(2 * np.pi * 2.0 * t)))
    phase = 2 * np.pi * np.cumsum(inst) / SAMPLE_RATE
    base = (np.sin(phase) + 0.4 * np.sin(2 * phase)) * 0.55

    beeps = _beep_layer(t, n) * 0.8                          # beep-beep
    knocks = _knock_layer(t, n) * 0.9                        # tooq-tooq
    drone = np.sin(2 * np.pi * 55.0 * t) * 0.30             # menacing sub-bass

    # descending digital glitch sweep once per second -> "hacking" texture
    gsaw = (t * 1.0) % 1.0
    gfreq = 2000.0 - 1600.0 * gsaw
    glitch = np.sign(np.sin(2 * np.pi * np.cumsum(gfreq) / SAMPLE_RATE))
    glitch = glitch * (gsaw < 0.35) * 0.18

    w = base + beeps + knocks + drone + glitch
    w = np.tanh(1.6 * w)                                     # glue + slight harshness
    return w


if __name__ == "__main__":
    _write("1_police_current.wav", police())
    _write("2_hacker_breach.wav", hacker())
    _write("3_air_raid.wav", airraid())
    _write("4_attack_alarm.wav", attack())
    _write("5_hacker_mixed.wav", hacker_mixed())
    print("\nDone. Open the 'siren_samples' folder and play each one.")
