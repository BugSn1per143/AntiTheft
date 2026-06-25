"""Anti-Theft Guardian - laptop anti-theft security tool.

Run (visible window, for setup/enrollment):   python app.py
Run hidden in the background (real use):       python setup_anti_Theft.py

Starts the detection engine + the control dashboard. While armed, any tampering
raises a siren. The siren stops only when the owner's face is recognized by the
webcam (or, as a backup, the secret PIN is entered).
"""

import os
import socket
import sys
import time

from guardian import config

# Make sure the data dir exists and that printing never crashes us - under
# pythonw.exe (background, no console) sys.stdout is None, so log to a file.
config._ensure_dir()
_LOG_PATH = os.path.join(config.DATA_DIR, "guardian.log")
if sys.stdout is None:
    _logfh = open(_LOG_PATH, "a", encoding="utf-8", buffering=1)
    sys.stdout = _logfh
    sys.stderr = _logfh
else:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from guardian import autostart, evidence, face
from guardian.alarm import Alarm
from guardian.detector import Detector
from guardian.server import create_app
from guardian.state import GuardianState

HOST = "0.0.0.0"
PORT = 5000


def _local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _port_in_use(port=PORT):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def _open_dashboard():
    import threading
    import webbrowser
    threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()


def _frozen_bootstrap():
    """When running as the packaged AntiTheft.exe: open the dashboard in the browser
    and run the server in THIS process (so Task Manager shows the real name
    'AntiTheft.exe'). No copying, hiding or auto-start - a clean, trusted app.
    Returns True if another instance is already running (so we should just exit)."""
    if _port_in_use():
        _open_dashboard()   # already running -> just bring up the dashboard
        return True
    _open_dashboard()
    return False            # run the guardian server in this process


def main():
    if getattr(sys, "frozen", False):
        if _frozen_bootstrap():
            return 0
        # real product: relaunch automatically after a (forced) reboot so the
        # protection - and the stored evidence - comes back on its own.
        autostart.enable()
    elif _port_in_use():
        # Running from source: a guardian is already listening on this port.
        # Starting a second one would let Werkzeug's SO_REUSEADDR bind it too, and
        # then HTTP requests round-robin between the two instances - so disarm hits
        # one copy while the other keeps wailing ("Turn OFF" looks broken). Refuse
        # to start a duplicate; just open the dashboard for the running one.
        print(f"Anti-Theft is already running at http://127.0.0.1:{PORT} - "
              "not starting a second copy.")
        _open_dashboard()
        return 0

    state = GuardianState()
    alarm = Alarm()

    def on_alarm(detector_key, reason):
        """The instant an intrusion raises the siren, grab photo evidence from
        every camera - the front (live) guard frame plus any extra/rear webcam -
        so the owner can see who touched the laptop, from whichever side. Each
        photo is filed with the time and which sensor tripped."""
        try:
            shots = []
            front = face_watcher.save_snapshot("front")
            if front:
                shots.append((front, "front"))
            for path in face.capture_extra_cameras(exclude=face_watcher.cam_index):
                shots.append((path, "rear"))
            for path, cam in shots:
                evidence.register(path, detector_key, reason, camera=cam)
            if shots:
                state.log_event("info", f"📸 Captured {len(shots)} intruder photo(s) - saved to Evidence")
        except Exception:
            pass

    detector = Detector(state, alarm, config, on_alarm=on_alarm)

    def auto_disarm():
        """Called from the face watcher when the owner is recognized."""
        # clear armed FIRST so no detector can re-raise the siren mid-disarm
        state.set_armed(False, arming=False)
        config.update(armed_state=False)
        state.suppress_detection(3)
        face_watcher.stop()
        alarm.silence()
        state.set_alarm(False, None)
        state.log_event("info", "✅ Owner face recognized - auto-disarmed")

    _last_presence_shot = [0.0]

    def on_camera_motion(reason):
        detector.fire("camera_presence", reason)
        # If the siren is already wailing and someone keeps moving in view, it is
        # almost certainly the thief trying to silence it - keep grabbing fresh
        # evidence (throttled), unless the owner is the one handling the PIN.
        if (state.alarm_active and not state.detection_suppressed()
                and config.load().get("detectors", {}).get("camera_presence")):
            now = time.time()
            if now - _last_presence_shot[0] > 4.0:
                _last_presence_shot[0] = now
                try:
                    path = face_watcher.save_snapshot("front")
                    if path:
                        evidence.register(path, "camera_presence", reason)
                        state.log_event("info", "📸 Captured intruder photo - saved to Evidence")
                except Exception:
                    pass

    face_watcher = face.FaceWatcher(on_owner=auto_disarm,
                                    on_motion=on_camera_motion,
                                    log=state.log_event)

    app, socketio = create_app(state, alarm, face_watcher)

    detector.start()
    state.log_event("info", "Anti-Theft Guardian started")

    # If the laptop was armed when it was last shut down (e.g. a thief forced a
    # power-off while the siren wailed), resume protection immediately on boot -
    # no grace, no waiting for the owner. The stored evidence is already on disk.
    if config.load().get("armed_state"):
        state.set_armed(True, arming=False)
        # only wake the webcam guard if it has a job (presence on, or a face enrolled)
        if config.load().get("detectors", {}).get("camera_presence") or face.is_enrolled():
            face_watcher.start()
        state.log_event("warn", "🛡 Resumed ARMED after restart - protection is back on")

    lan = _local_ip()
    print(f"""
============================================================
              Anti-Theft Guardian
============================================================
  Dashboard (this laptop) : http://127.0.0.1:{PORT}
  Dashboard (phone/LAN)   : http://{lan}:{PORT}
============================================================
""")
    if not config.is_pin_set():
        print(">> First run: open the dashboard to set your PIN and enroll your face.\n")

    try:
        socketio.run(app, host=HOST, port=PORT, allow_unsafe_werkzeug=True)
    except KeyboardInterrupt:
        pass
    finally:
        detector.stop()
        face_watcher.stop()
        alarm.silence()


if __name__ == "__main__":
    sys.exit(main())
