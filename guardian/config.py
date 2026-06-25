"""Configuration + secure PIN storage for Anti-Theft Guardian.

Stores config in a JSON file next to the package data directory. The PIN is never
stored in plain text - only a salted SHA-256 hash is kept.
"""

import hashlib
import json
import os
import secrets
import threading

# data directory lives under the user profile so it survives reinstalls
DATA_DIR = os.path.join(os.path.expanduser("~"), ".anti-theft")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")

_lock = threading.RLock()

DEFAULT_CONFIG = {
    "pin_hash": None,          # salted hash of the disarm PIN
    "pin_salt": None,
    "detectors": {
        "charger": True,        # alarm when charger / AC power is removed
        "input": True,          # alarm on mouse / keyboard / button activity
        "usb": True,            # alarm when a USB device is plugged / unplugged
        "lid": True,            # alarm when the laptop lid is closed / opened
        "shutdown": True,       # alarm + block on shutdown / power-off attempt
        "motion": True,         # alarm when the laptop is moved / touched (vibration)
        "camera_presence": True,  # alarm on movement seen by the webcam (someone near)
        "sound": False,         # alarm on loud noise near the laptop (microphone)
    },
    "armed_state": False,       # last armed state - resumed after a reboot/crash
    "arm_grace_seconds": 5,     # countdown before arming actually engages
    "motion_threshold": 0.08,   # accelerometer delta (g) to count as a touch/move
    "sound_threshold": 0.18,    # microphone RMS level to count as a nearby noise
    "siren_volume": 1.0,        # 0.0 - 1.0
    "theme": "dark",            # dark | light
}


def _ensure_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def load():
    """Load config from disk, filling in any missing defaults."""
    with _lock:
        _ensure_dir()
        cfg = dict(DEFAULT_CONFIG)
        cfg["detectors"] = dict(DEFAULT_CONFIG["detectors"])
        if os.path.exists(CONFIG_PATH):
            try:
                with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
                    stored = json.load(fh)
                for key, val in stored.items():
                    if key == "detectors" and isinstance(val, dict):
                        cfg["detectors"].update(val)
                    else:
                        cfg[key] = val
            except (ValueError, OSError):
                # corrupt config - fall back to defaults rather than crash
                pass
        return cfg


def save(cfg):
    """Persist config to disk atomically."""
    with _lock:
        _ensure_dir()
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2)
        os.replace(tmp, CONFIG_PATH)


def is_pin_set():
    cfg = load()
    return bool(cfg.get("pin_hash") and cfg.get("pin_salt"))


def _hash_pin(pin, salt):
    return hashlib.sha256((salt + str(pin)).encode("utf-8")).hexdigest()


def set_pin(pin):
    """Set or replace the disarm PIN. Returns False if the PIN is invalid."""
    pin = str(pin).strip()
    if not pin.isdigit() or not (4 <= len(pin) <= 10):
        return False
    with _lock:
        cfg = load()
        salt = secrets.token_hex(16)
        cfg["pin_salt"] = salt
        cfg["pin_hash"] = _hash_pin(pin, salt)
        save(cfg)
    return True


def verify_pin(pin):
    """Constant-time-ish verification of the disarm PIN."""
    cfg = load()
    if not cfg.get("pin_hash") or not cfg.get("pin_salt"):
        return False
    candidate = _hash_pin(str(pin).strip(), cfg["pin_salt"])
    return secrets.compare_digest(candidate, cfg["pin_hash"])


def update(**fields):
    """Update top-level config fields (e.g. theme, siren_volume)."""
    with _lock:
        cfg = load()
        for key, val in fields.items():
            if key == "detectors" and isinstance(val, dict):
                cfg["detectors"].update(val)
            else:
                cfg[key] = val
        save(cfg)
        return cfg
