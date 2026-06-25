"""Intruder evidence store - photos + metadata that survive a reboot.

Every photo the camera grabs during an intrusion is filed here together with
*when* it happened and *which sensor* tripped. The files live under the user
profile (`%USERPROFILE%\\.anti-theft\\evidence\\`), NOT in the repo, so a forced
power-off cannot erase them - when the laptop boots again the owner still finds
the thief's photos waiting. Nothing is deleted until the owner deletes it.
"""

import json
import os
import threading
import time

from . import config

EVIDENCE_DIR = os.path.join(config.DATA_DIR, "evidence")
INDEX_PATH = os.path.join(EVIDENCE_DIR, "index.json")
MAX_ITEMS = 100               # newest kept, oldest pruned so memory never fills

_lock = threading.RLock()

# friendly label for each detector key, shown on the evidence page
SENSOR_LABELS = {
    "charger": "Charger removed",
    "input": "Mouse / keyboard / button",
    "usb": "USB device change",
    "lid": "Lid open / close",
    "shutdown": "Shutdown / power-off attempt",
    "motion": "Movement / vibration",
    "camera_presence": "Someone near (camera)",
    "sound": "Loud noise (microphone)",
}


def _ensure_dir():
    os.makedirs(EVIDENCE_DIR, exist_ok=True)


def _load_index():
    if not os.path.exists(INDEX_PATH):
        return []
    try:
        with open(INDEX_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, list) else []
    except (ValueError, OSError):
        return []


def _save_index(items):
    _ensure_dir()
    tmp = INDEX_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(items, fh, indent=2)
    os.replace(tmp, INDEX_PATH)


def _prune(items):
    """Keep only the newest MAX_ITEMS, deleting the rest from disk + index."""
    if len(items) <= MAX_ITEMS:
        return items
    items.sort(key=lambda e: e.get("ts", 0))
    for old in items[:-MAX_ITEMS]:
        try:
            os.remove(os.path.join(EVIDENCE_DIR, old.get("file", "")))
        except OSError:
            pass
    return items[-MAX_ITEMS:]


def register(image_path, detector_key, reason, camera="front"):
    """Record one captured photo as evidence. `image_path` must already point at a
    file inside EVIDENCE_DIR (face._save_frame writes there). Returns the entry."""
    if not image_path:
        return None
    name = os.path.basename(image_path)
    entry = {
        "id": name,                                   # filename doubles as the id
        "file": name,
        "ts": time.time(),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "detector": detector_key,
        "sensor": SENSOR_LABELS.get(detector_key, detector_key),
        "reason": reason,
        "camera": camera,
    }
    with _lock:
        items = _load_index()
        items.append(entry)
        items = _prune(items)
        _save_index(items)
    return entry


def list_entries():
    """All evidence, newest first."""
    with _lock:
        items = _load_index()
    return sorted(items, key=lambda e: e.get("ts", 0), reverse=True)


def count():
    with _lock:
        return len(_load_index())


def image_path(entry_id):
    """Resolve an entry id to its file path, or None. Basename-only = no traversal."""
    name = os.path.basename(str(entry_id))
    path = os.path.join(EVIDENCE_DIR, name)
    return path if os.path.exists(path) else None


def delete(entry_id):
    """Remove a single piece of evidence (photo + index entry)."""
    with _lock:
        items = _load_index()
        kept = []
        removed = False
        for e in items:
            if e.get("id") == entry_id:
                removed = True
                try:
                    os.remove(os.path.join(EVIDENCE_DIR, e.get("file", "")))
                except OSError:
                    pass
            else:
                kept.append(e)
        if removed:
            _save_index(kept)
        return removed


def clear():
    """Delete every photo and empty the index."""
    with _lock:
        items = _load_index()
        for e in items:
            try:
                os.remove(os.path.join(EVIDENCE_DIR, e.get("file", "")))
            except OSError:
                pass
        _save_index([])
    return True
