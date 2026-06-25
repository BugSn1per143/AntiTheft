"""Flask + Socket.IO dashboard server.

Serves the control dashboard, exposes a small JSON/WebSocket API to arm, disarm
(PIN protected), silence the siren (PIN protected), enroll a face and change
settings. Pushes live status + event updates to connected clients.
"""

import os
import sys

from flask import (Flask, jsonify, redirect, render_template, request,
                   send_from_directory, url_for)
from flask_socketio import SocketIO

from . import autostart, config, evidence, face


def _web_root():
    """Locate the web/ folder both in dev and inside a PyInstaller bundle."""
    if getattr(sys, "frozen", False):
        return os.path.join(sys._MEIPASS, "web")
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, "..", "web")


def create_app(state, alarm, face_watcher):
    web = _web_root()
    app = Flask(
        __name__,
        template_folder=os.path.join(web, "templates"),
        static_folder=os.path.join(web, "static"),
    )
    app.config["SECRET_KEY"] = os.urandom(24)
    socketio = SocketIO(app, async_mode="threading", cors_allowed_origins="*")

    # push state changes to all clients
    def on_state_change(kind, payload):
        socketio.emit(kind, payload)

    state.add_listener(on_state_change)

    def _should_watch_camera():
        """The webcam guard is only worth running when it actually has a job:
        either presence detection is enabled, or a face is enrolled (auto-unlock).
        With both off there is no reason to keep the camera (and its light) on."""
        cfg = config.load()
        return bool(cfg.get("detectors", {}).get("camera_presence")) or face.is_enrolled()

    # ---------------- pages ----------------
    @app.route("/")
    def index():
        if not config.is_pin_set():
            return redirect(url_for("setup"))
        cfg = config.load()
        return render_template("index.html", theme=cfg.get("theme", "dark"))

    @app.route("/setup")
    def setup():
        if config.is_pin_set():
            return redirect(url_for("index"))
        return render_template("setup.html")

    @app.route("/evidence")
    def evidence_page():
        if not config.is_pin_set():
            return redirect(url_for("setup"))
        cfg = config.load()
        return render_template("evidence.html", theme=cfg.get("theme", "dark"))

    # ---------------- api ----------------
    @app.route("/api/status")
    def api_status():
        return jsonify(state.snapshot())

    @app.route("/api/config")
    def api_config():
        cfg = config.load()
        # never leak the hash/salt to the client
        safe = {k: v for k, v in cfg.items() if k not in ("pin_hash", "pin_salt")}
        safe["pin_set"] = config.is_pin_set()
        safe["face_enrolled"] = face.is_enrolled()
        safe["face_available"] = face.available()
        return jsonify(safe)

    @app.route("/api/enroll", methods=["POST"])
    def api_enroll():
        # require PIN once set, so a thief cannot enroll their own face
        data = request.get_json(force=True, silent=True) or {}
        if config.is_pin_set() and not config.verify_pin(data.get("pin", "")):
            return jsonify({"ok": False, "error": "Incorrect PIN"}), 403
        if not face.available():
            return jsonify({"ok": False, "error": "OpenCV face module not available"}), 500
        if state.armed:
            return jsonify({"ok": False, "error": "Disarm before enrolling"}), 400
        state.log_event("info", "Face enrollment started - look at the camera")
        count = face.enroll()
        if count:
            state.log_event("info", f"✅ Face enrolled ({count} samples)")
            return jsonify({"ok": True, "samples": count})
        state.log_event("warn", "Face enrollment failed - no face detected")
        return jsonify({"ok": False, "error": "No face detected. Face the camera in good light."}), 400

    @app.route("/api/setup_pin", methods=["POST"])
    def api_setup_pin():
        if config.is_pin_set():
            return jsonify({"ok": False, "error": "PIN already set"}), 400
        data = request.get_json(force=True, silent=True) or {}
        if config.set_pin(data.get("pin", "")):
            state.log_event("info", "Disarm PIN configured")
            return jsonify({"ok": True})
        return jsonify({"ok": False, "error": "PIN must be 4-10 digits"}), 400

    @app.route("/api/arm", methods=["POST"])
    def api_arm():
        cfg = config.load()
        grace = int(cfg.get("arm_grace_seconds", 5))
        state.set_armed(True, arming=grace > 0)
        config.update(armed_state=True)   # so a reboot resumes protection
        state.log_event("warn", f"Arming in {grace}s - step away from the laptop")

        if grace > 0:
            def finish():
                # The owner may have disarmed (correct PIN) during the countdown -
                # if so, arming is already cleared and we must NOT re-arm behind them.
                if not state.arming:
                    return
                state.set_armed(True, arming=False)
                state.log_event("warn", "🛡 Guardian ARMED - laptop is now protected")
                if _should_watch_camera():
                    face_watcher.start()
            socketio.start_background_task(_delayed, socketio, grace, finish)
        else:
            state.log_event("warn", "🛡 Guardian ARMED - laptop is now protected")
            if _should_watch_camera():
                face_watcher.start()
        return jsonify({"ok": True})

    @app.route("/api/disarm", methods=["POST"])
    def api_disarm():
        data = request.get_json(force=True, silent=True) or {}
        if not config.verify_pin(data.get("pin", "")):
            state.log_event("warn", "❌ Wrong PIN entered for disarm")
            return jsonify({"ok": False, "error": "Incorrect PIN"}), 403
        # Clear the armed flag FIRST. Detectors only fire while armed, so once this
        # is off no in-flight keystroke/mouse can re-raise the siren in the split
        # second between silencing it and disarming - that race is what made the
        # "Turn OFF" button sometimes do nothing until a second/third click.
        state.set_armed(False, arming=False)
        config.update(armed_state=False)   # stay off after a reboot too
        state.suppress_detection(3)        # belt-and-suspenders: ignore the disarm click itself
        face_watcher.stop()
        alarm.silence()
        state.set_alarm(False, None)
        state.log_event("info", "✅ Guardian DISARMED - detection fully OFF until you turn it on again")
        return jsonify({"ok": True})

    @app.route("/api/disconnect", methods=["POST"])
    def api_disconnect():
        """Fully stop the background app (PIN protected). User restarts via the exe."""
        import os
        import threading as _t
        data = request.get_json(force=True, silent=True) or {}
        if config.is_pin_set() and not config.verify_pin(data.get("pin", "")):
            return jsonify({"ok": False, "error": "Incorrect PIN"}), 403
        face_watcher.stop()
        alarm.silence()
        # owner stopped the app on purpose - don't relaunch it on the next reboot
        autostart.disable()
        state.log_event("info", "🔌 Server disconnected by owner - shutting down")
        # let the HTTP response flush, then terminate the whole process
        _t.Timer(0.6, lambda: os._exit(0)).start()
        return jsonify({"ok": True})

    @app.route("/api/pin_entry", methods=["POST"])
    def api_pin_entry():
        """Owner is interacting with the PIN box - pause EVERY detector so that
        typing the PIN, or touching the laptop to do so, cannot re-raise the siren."""
        data = request.get_json(force=True, silent=True) or {}
        if data.get("active"):
            state.suppress_detection(60)
        else:
            state.clear_suppression()
        return jsonify({"ok": True})

    @app.route("/api/silence", methods=["POST"])
    def api_silence():
        """Stop only the siren but keep the guardian armed (PIN required)."""
        data = request.get_json(force=True, silent=True) or {}
        if not config.verify_pin(data.get("pin", "")):
            state.log_event("warn", "❌ Wrong PIN entered to silence siren")
            return jsonify({"ok": False, "error": "Incorrect PIN"}), 403
        # pause detectors BEFORE silencing so an in-flight keystroke/mouse (or the
        # owner's hands leaving the laptop) can't instantly re-trigger the siren
        # while it stays armed.
        grace = int(config.load().get("arm_grace_seconds", 5))
        state.suppress_detection(max(grace, 3))
        alarm.silence()
        state.set_alarm(False, None)
        state.log_event("info", "🔇 Siren silenced (still armed)")
        return jsonify({"ok": True})

    @app.route("/api/settings", methods=["POST"])
    def api_settings():
        data = request.get_json(force=True, silent=True) or {}
        # a theme-only change is harmless and never needs the PIN
        sensitive = ("detectors" in data or "arm_grace_seconds" in data or
                     "siren_volume" in data or "motion_threshold" in data or
                     "sound_threshold" in data)
        # changing detection settings requires the PIN, to stop a thief disabling it
        if sensitive and config.is_pin_set() and not config.verify_pin(data.get("pin", "")):
            return jsonify({"ok": False, "error": "Incorrect PIN"}), 403
        fields = {}
        if "detectors" in data and isinstance(data["detectors"], dict):
            fields["detectors"] = data["detectors"]
        for key in ("theme", "arm_grace_seconds", "siren_volume",
                    "motion_threshold", "sound_threshold"):
            if key in data:
                fields[key] = data[key]
        cfg = config.update(**fields)
        if "siren_volume" in fields:
            alarm.regenerate(cfg.get("siren_volume", 1.0))
        state.log_event("info", "Settings updated")
        safe = {k: v for k, v in cfg.items() if k not in ("pin_hash", "pin_salt")}
        return jsonify({"ok": True, "config": safe})

    @app.route("/api/change_pin", methods=["POST"])
    def api_change_pin():
        data = request.get_json(force=True, silent=True) or {}
        if not config.verify_pin(data.get("current_pin", "")):
            return jsonify({"ok": False, "error": "Current PIN incorrect"}), 403
        if config.set_pin(data.get("new_pin", "")):
            state.log_event("info", "Disarm PIN changed")
            return jsonify({"ok": True})
        return jsonify({"ok": False, "error": "New PIN must be 4-10 digits"}), 400

    # ---------------- evidence ----------------
    @app.route("/api/evidence")
    def api_evidence():
        return jsonify({"items": evidence.list_entries()})

    @app.route("/evidence/img/<path:fname>")
    def evidence_img(fname):
        path = evidence.image_path(fname)
        if not path:
            return jsonify({"ok": False, "error": "Not found"}), 404
        return send_from_directory(evidence.EVIDENCE_DIR, os.path.basename(path))

    @app.route("/api/evidence/delete", methods=["POST"])
    def api_evidence_delete():
        # deleting evidence is destroying proof - a thief must not be able to do it
        data = request.get_json(force=True, silent=True) or {}
        if not config.verify_pin(data.get("pin", "")):
            return jsonify({"ok": False, "error": "Incorrect PIN"}), 403
        ok = evidence.delete(data.get("id", ""))
        if ok:
            state.log_event("info", "🗑 Evidence photo deleted by owner")
        return jsonify({"ok": ok})

    @app.route("/api/evidence/clear", methods=["POST"])
    def api_evidence_clear():
        data = request.get_json(force=True, silent=True) or {}
        if not config.verify_pin(data.get("pin", "")):
            return jsonify({"ok": False, "error": "Incorrect PIN"}), 403
        evidence.clear()
        state.log_event("info", "🗑 All evidence cleared by owner")
        return jsonify({"ok": True})

    @socketio.on("connect")
    def on_connect():
        socketio.emit("status", state.snapshot())

    return app, socketio


def _delayed(socketio, seconds, fn):
    socketio.sleep(seconds)
    fn()
