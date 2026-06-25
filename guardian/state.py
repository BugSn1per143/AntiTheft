"""Shared, thread-safe application state for the Guardian.

Holds armed/alarm status, the rolling event log and the latest sensor snapshot.
Other modules register a listener to be notified (e.g. to push over WebSocket).
"""

import threading
import time
from collections import deque


class GuardianState:
    def __init__(self, max_events=200):
        self._lock = threading.RLock()
        self.armed = False
        self.arming = False          # in the arm grace countdown
        self.alarm_active = False
        self.alarm_reason = None
        self.battery = {"percent": None, "plugged": None}
        self.events = deque(maxlen=max_events)
        self._listeners = []
        # While the owner is handling the siren (typing the PIN / looking at the
        # camera) EVERY detector must pause - otherwise touching the laptop to type,
        # or the keystrokes themselves, would instantly re-raise the siren.
        self._suppressed_until = 0.0

    def suppress_detection(self, seconds=60):
        """Pause ALL detectors for a short window (owner is entering the PIN)."""
        with self._lock:
            self._suppressed_until = time.time() + max(0, float(seconds))

    def clear_suppression(self):
        with self._lock:
            self._suppressed_until = 0.0

    def detection_suppressed(self):
        return time.time() < self._suppressed_until

    # backward-compatible aliases (older call sites used "input" wording)
    def suppress_input(self, seconds=60):
        self.suppress_detection(seconds)

    def clear_input_suppression(self):
        self.clear_suppression()

    def input_suppressed(self):
        return self.detection_suppressed()

    def add_listener(self, fn):
        with self._lock:
            self._listeners.append(fn)

    def _notify(self, kind, payload):
        for fn in list(self._listeners):
            try:
                fn(kind, payload)
            except Exception:
                pass

    def snapshot(self):
        with self._lock:
            return {
                "armed": self.armed,
                "arming": self.arming,
                "alarm_active": self.alarm_active,
                "alarm_reason": self.alarm_reason,
                "battery": dict(self.battery),
                "events": list(self.events),
            }

    def log_event(self, level, message):
        evt = {
            "time": time.strftime("%H:%M:%S"),
            "ts": time.time(),
            "level": level,      # info | warn | alarm
            "message": message,
        }
        with self._lock:
            self.events.appendleft(evt)
        self._notify("event", evt)
        return evt

    def set_armed(self, value, arming=False):
        with self._lock:
            self.armed = value
            self.arming = arming
        self._notify("status", self.snapshot())

    def set_alarm(self, active, reason=None):
        with self._lock:
            # Only push a status update when something actually changed. While the
            # siren wails, every keystroke / mouse move / motion sample calls this
            # with the SAME (active, reason); broadcasting the full snapshot each
            # time floods Socket.IO and lags the dashboard. Dedupe on (active, reason).
            changed = (self.alarm_active != active or self.alarm_reason != reason)
            self.alarm_active = active
            self.alarm_reason = reason
        if changed:
            self._notify("status", self.snapshot())

    def set_battery(self, percent, plugged):
        with self._lock:
            changed = (self.battery["plugged"] != plugged or
                       self.battery["percent"] != percent)
            self.battery = {"percent": percent, "plugged": plugged}
        if changed:
            self._notify("status", self.snapshot())
