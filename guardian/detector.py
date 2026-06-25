"""Detection engine.

Runs several monitors in background threads. Each monitor only raises the alarm
while the guardian is *armed* and past its arm grace period:

  * charger   -> AC power removed            (psutil polling)
  * input     -> mouse / keyboard / button   (pynput listeners)
  * usb       -> device plugged / unplugged  (WM_DEVICECHANGE)
  * lid       -> laptop lid closed / opened  (power setting notification)
  * shutdown  -> shutdown / power-off attempt (WM_QUERYENDSESSION, also blocked)

All Windows-specific calls are wrapped so a missing API never crashes the app.
"""

import ctypes
import threading
import time
from ctypes import wintypes

import psutil

# ---- Win32 message constants -------------------------------------------------
WM_DEVICECHANGE = 0x0219
DBT_DEVICEARRIVAL = 0x8000
DBT_DEVICEREMOVECOMPLETE = 0x8004

WM_POWERBROADCAST = 0x0218
PBT_POWERSETTINGCHANGE = 0x8013
PBT_APMSUSPEND = 0x0004        # system is about to sleep / power down

WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016

# GUID_LIDSWITCH_STATE_CHANGE
GUID_LIDSWITCH = "{BA3E0F4D-B817-4094-A2D1-D56379E6A0F3}"


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid_from_string(s):
    g = _GUID()
    ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(s), ctypes.byref(g))
    return g


class POWERBROADCAST_SETTING(ctypes.Structure):
    _fields_ = [
        ("PowerSetting", _GUID),
        ("DataLength", wintypes.DWORD),
        ("Data", ctypes.c_ubyte * 4),
    ]


class Detector:
    def __init__(self, state, alarm, config_module, on_alarm=None):
        self.state = state
        self.alarm = alarm
        self.config = config_module
        # called once, the moment a fresh intrusion raises the siren - used to
        # snap intruder photos from every camera. Must never raise.
        self.on_alarm = on_alarm
        self._threads = []
        self._stop = threading.Event()
        self._last_plugged = None
        self._hwnd = None
        # cache the detector on/off map so we are not hitting the disk on every
        # keystroke / mouse move (which is also where a one-off corrupt read could
        # momentarily fall back to "all on"). Refreshed ~1x/second.
        self._det_cache = {}
        self._det_cache_ts = 0.0
        self._det_lock = threading.Lock()

    # -- arming helpers --------------------------------------------------------
    def _detectors(self):
        now = time.time()
        with self._det_lock:
            if now - self._det_cache_ts > 1.0:
                try:
                    self._det_cache = dict(self.config.load().get("detectors", {}))
                    self._det_cache_ts = now
                except Exception:
                    pass
            return self._det_cache

    def _enabled(self, detector_key):
        """A detector fires ONLY when its toggle is explicitly on. Unknown/missing
        keys default to OFF so an 'off' feature can never sneak a siren through."""
        return self._detectors().get(detector_key, False) is True

    def _active(self):
        """True only when armed and past the grace countdown."""
        return self.state.armed and not self.state.arming

    def fire(self, detector_key, reason):
        """Raise the alarm for a given detector if it is enabled and armed."""
        if not self._active():
            return
        # the owner is dealing with the siren (entering the PIN / showing their
        # face) - pause EVERY detector so typing or touching the laptop cannot
        # re-trigger the siren until they are done.
        if self.state.detection_suppressed():
            return
        # an OFF feature must do nothing at all
        if not self._enabled(detector_key):
            return
        fresh = not self.state.alarm_active
        if fresh:
            self.state.log_event("alarm", f"⚠ INTRUSION: {reason}")
        self.state.set_alarm(True, reason)
        self.alarm.trigger(reason)
        if fresh and self.on_alarm:
            try:
                self.on_alarm(detector_key, reason)
            except Exception:
                pass

    # -- lifecycle -------------------------------------------------------------
    def start(self):
        self._spawn(self._charger_monitor, "charger-monitor")
        self._spawn(self._input_monitor, "input-monitor")
        self._spawn(self._motion_monitor, "motion-monitor")
        self._spawn(self._sound_monitor, "sound-monitor")
        self._spawn(self._message_window, "win-message-loop")

    def _spawn(self, target, name):
        t = threading.Thread(target=target, name=name, daemon=True)
        t.start()
        self._threads.append(t)

    def stop(self):
        self._stop.set()

    # -- charger ---------------------------------------------------------------
    def _charger_monitor(self):
        while not self._stop.is_set():
            try:
                batt = psutil.sensors_battery()
                if batt is not None:
                    self.state.set_battery(round(batt.percent), batt.power_plugged)
                    if self._last_plugged is None:
                        self._last_plugged = batt.power_plugged
                    elif self._last_plugged and not batt.power_plugged:
                        self.fire("charger", "Charger / power cable removed")
                    self._last_plugged = batt.power_plugged
            except Exception:
                pass
            self._stop.wait(1.0)

    # -- input (mouse / keyboard / buttons) ------------------------------------
    def _input_monitor(self):
        try:
            from pynput import keyboard, mouse
        except Exception:
            self.state.log_event("warn", "Input monitoring unavailable (pynput)")
            return

        def on_key(*_):
            self.fire("input", "Keyboard / button activity detected")

        def on_click(*_):
            self.fire("input", "Mouse button activity detected")

        def on_move(*_):
            self.fire("input", "Mouse movement detected")

        def on_scroll(*_):
            self.fire("input", "Mouse scroll detected")

        kb = keyboard.Listener(on_press=on_key)
        ms = mouse.Listener(on_click=on_click, on_move=on_move, on_scroll=on_scroll)
        kb.start()
        ms.start()
        while not self._stop.is_set():
            self._stop.wait(1.0)
        kb.stop()
        ms.stop()

    # -- motion / vibration (accelerometer) -- like a car alarm shock sensor ---
    def _motion_threshold(self):
        return float(self.config.load().get("motion_threshold", 0.08))

    def _motion_monitor(self):
        try:
            from winsdk.windows.devices.sensors import Accelerometer
        except Exception:
            self.state.log_event("warn", "Motion sensor unavailable (winsdk missing)")
            return
        try:
            acc = Accelerometer.get_default()
        except Exception:
            acc = None
        if acc is None:
            self.state.log_event("warn", "No accelerometer on this device - motion detection off")
            return
        try:
            acc.report_interval = max(acc.minimum_report_interval, 100)  # ms
        except Exception:
            pass

        prev = None
        self.state.log_event("info", "Motion sensor active (touch / move detection ready)")
        while not self._stop.is_set():
            try:
                r = acc.get_current_reading()
                if r is not None:
                    cur = (r.acceleration_x, r.acceleration_y, r.acceleration_z)
                    if prev is not None:
                        # sudden change in the acceleration vector = bump / move / touch
                        delta = sum((a - b) ** 2 for a, b in zip(cur, prev)) ** 0.5
                        if delta > self._motion_threshold():
                            self.fire("motion", "Laptop moved / touched (vibration detected)")
                    prev = cur
            except Exception:
                pass
            self._stop.wait(0.15)

    # -- microphone sound (omnidirectional noise near the laptop) --------------
    def _sound_threshold(self):
        return float(self.config.load().get("sound_threshold", 0.12))

    def _sound_monitor(self):
        try:
            import numpy as np
            import sounddevice as sd
        except Exception:
            return  # sounddevice optional

        stream = None
        announced = False
        try:
            while not self._stop.is_set():
                enabled = self._enabled("sound")
                if not enabled:
                    if stream is not None:
                        stream.stop(); stream.close(); stream = None
                    self._stop.wait(2.0)
                    continue
                if stream is None:
                    try:
                        stream = sd.InputStream(samplerate=16000, channels=1, blocksize=1600)
                        stream.start()
                        if not announced:
                            self.state.log_event("info", "🎤 Microphone guard active (noise detection)")
                            announced = True
                    except Exception:
                        self.state.log_event("warn", "Microphone not available - sound detection off")
                        self._stop.wait(5.0)
                        continue
                try:
                    data, _ = stream.read(1600)
                    rms = float(np.sqrt(np.mean(np.square(data))))
                    if rms > self._sound_threshold():
                        self.fire("sound", "Loud noise detected near the laptop (microphone)")
                except Exception:
                    pass
                self._stop.wait(0.03)
        finally:
            if stream is not None:
                try:
                    stream.stop(); stream.close()
                except Exception:
                    pass

    # -- Windows message window (usb / lid / shutdown) -------------------------
    def _message_window(self):
        try:
            import win32api
            import win32con
            import win32gui
        except Exception:
            self.state.log_event("warn", "USB/lid/shutdown monitoring unavailable (pywin32)")
            return

        def wnd_proc(hwnd, msg, wparam, lparam):
            try:
                if msg == WM_DEVICECHANGE:
                    if wparam == DBT_DEVICEARRIVAL:
                        self.fire("usb", "USB device connected")
                    elif wparam == DBT_DEVICEREMOVECOMPLETE:
                        self.fire("usb", "USB device removed")
                elif msg == WM_POWERBROADCAST and wparam == PBT_POWERSETTINGCHANGE:
                    self._handle_power_setting(lparam)
                elif msg == WM_POWERBROADCAST and wparam == PBT_APMSUSPEND:
                    # power button / lid set to sleep, or "Sleep" pressed - treat a
                    # sleep attempt as a power-off attempt and wail before we suspend
                    self.fire("shutdown", "Sleep / power-off attempt")
                elif msg == WM_QUERYENDSESSION:
                    if self._active():
                        self.fire("shutdown", "Shutdown / power-off attempt blocked")
                        self._block_shutdown(hwnd)
                        return 0  # tell Windows to cancel the shutdown
                    return 1
                elif msg == WM_ENDSESSION:
                    return 0
                elif msg == win32con.WM_DESTROY:
                    win32gui.PostQuitMessage(0)
                    return 0
            except Exception:
                pass
            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

        wc = win32gui.WNDCLASS()
        wc.lpszClassName = "AntiTheftGuardian"
        wc.lpfnWndProc = wnd_proc
        hinst = win32api.GetModuleHandle(None)
        wc.hInstance = hinst
        try:
            class_atom = win32gui.RegisterClass(wc)
        except Exception:
            class_atom = wc.lpszClassName

        self._hwnd = win32gui.CreateWindow(
            class_atom, "Anti-Theft Guardian", 0, 0, 0, 0, 0, 0, 0, hinst, None
        )

        self._register_lid_notification(self._hwnd)
        win32gui.PumpMessages()

    def _register_lid_notification(self, hwnd):
        try:
            guid = _guid_from_string(GUID_LIDSWITCH)
            # DEVICE_NOTIFY_WINDOW_HANDLE = 0
            ctypes.windll.user32.RegisterPowerSettingNotification(
                wintypes.HANDLE(hwnd), ctypes.byref(guid), 0
            )
        except Exception:
            pass

    def _handle_power_setting(self, lparam):
        try:
            setting = ctypes.cast(
                lparam, ctypes.POINTER(POWERBROADCAST_SETTING)
            ).contents
            lid_guid = _guid_from_string(GUID_LIDSWITCH)
            if bytes(setting.PowerSetting.Data4) == bytes(lid_guid.Data4) and \
               setting.PowerSetting.Data1 == lid_guid.Data1:
                state = setting.Data[0]  # 0 = closed, 1 = open
                if state == 0:
                    self.fire("lid", "Laptop lid closed")
                else:
                    self.fire("lid", "Laptop lid opened")
        except Exception:
            pass

    def _block_shutdown(self, hwnd):
        try:
            reason = "Anti-Theft Guardian is armed. Enter PIN to disarm before shutdown."
            ctypes.windll.user32.ShutdownBlockReasonCreate(
                wintypes.HANDLE(hwnd), ctypes.c_wchar_p(reason)
            )
        except Exception:
            pass
