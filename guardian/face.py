"""Face recognition - enroll the owner and watch the webcam to auto-disarm.

Uses OpenCV's LBPH recognizer (from opencv-contrib) + a Haar cascade for detection.
No compiler / dlib needed. The owner enrolls their face once; while the guardian is
armed a background watcher looks for the owner and disarms automatically - so the
owner never has to type the PIN (which would itself trigger the input alarm).
"""

import os
import threading
import time

import numpy as np

from . import config, evidence

MODEL_PATH = os.path.join(config.DATA_DIR, "face_model.yml")
# intruder photos land in the evidence store (which owns pruning + metadata)
CAPTURES_DIR = evidence.EVIDENCE_DIR

# how sure we must be (LBPH: lower distance = better match) and for how many frames
CONFIDENCE_THRESHOLD = 70.0
REQUIRED_HITS = 3
FACE_SIZE = (200, 200)

_camera_lock = threading.Lock()   # only one consumer of the webcam at a time


def _cv2():
    import cv2
    return cv2


def _cascade(cv2):
    path = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
    return cv2.CascadeClassifier(path)


def open_camera_indexed():
    """Open the first working webcam, trying several backends and indices.

    Surface / Windows Hello machines often expose multiple camera devices, so a
    plain VideoCapture(0) may fail. Returns (VideoCapture, index) or (None, None).
    """
    cv2 = _cv2()
    attempts = [
        (0, cv2.CAP_MSMF), (0, cv2.CAP_DSHOW), (0, None),
        (1, cv2.CAP_MSMF), (1, cv2.CAP_DSHOW), (1, None),
        (2, cv2.CAP_DSHOW),
    ]
    for index, backend in attempts:
        try:
            cap = cv2.VideoCapture(index) if backend is None else cv2.VideoCapture(index, backend)
            if cap.isOpened() and cap.read()[0]:
                return cap, index
            cap.release()
        except Exception:
            continue
    return None, None


def open_camera():
    """Open the first working webcam. Returns an opened VideoCapture or None."""
    cap, _ = open_camera_indexed()
    return cap


def _save_frame(cv2, frame, tag):
    """Write one BGR frame into the evidence folder (metadata + pruning are added
    by evidence.register, called by the alarm handler). Returns the saved path."""
    try:
        os.makedirs(CAPTURES_DIR, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = os.path.join(CAPTURES_DIR, f"intruder-{stamp}-{tag}.jpg")
        if cv2.imwrite(path, frame):
            return path
    except Exception:
        pass
    return None


def capture_extra_cameras(exclude=None, tag="back", max_index=4):
    """Grab one frame from every OTHER working camera (e.g. a rear / second
    webcam) and save it. The primary front camera is usually already held by the
    FaceWatcher, so it is excluded here and snapped separately.

    Returns the list of saved photo paths. Best-effort: laptops with a single
    camera simply get nothing here - honest about the hardware, no crash."""
    cv2 = _cv2()
    saved = []
    for index in range(0, max_index + 1):
        if index == exclude:
            continue
        cap = None
        try:
            cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
            if cap.isOpened():
                ok, frame = cap.read()
                if ok and frame is not None:
                    p = _save_frame(cv2, frame, f"{tag}{index}")
                    if p:
                        saved.append(p)
        except Exception:
            pass
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
    return saved


def is_enrolled():
    return os.path.exists(MODEL_PATH)


def available():
    """True if OpenCV with the face module is importable."""
    try:
        cv2 = _cv2()
        return hasattr(cv2, "face")
    except Exception:
        return False


def enroll(samples=40, max_seconds=20):
    """Capture the owner's face from the webcam and train the recognizer.

    Returns the number of samples captured (0 means failure / no face found).
    """
    cv2 = _cv2()
    config._ensure_dir()
    cascade = _cascade(cv2)

    with _camera_lock:
        cap = open_camera()
        if cap is None:
            return 0

        faces, labels = [], []
        start = time.time()
        try:
            while len(faces) < samples and (time.time() - start) < max_seconds:
                ok, frame = cap.read()
                if not ok:
                    continue
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                detected = cascade.detectMultiScale(gray, 1.2, 5, minSize=(80, 80))
                if len(detected):
                    # use the largest face in view
                    x, y, w, h = max(detected, key=lambda r: r[2] * r[3])
                    roi = cv2.resize(gray[y:y + h, x:x + w], FACE_SIZE)
                    faces.append(roi)
                    labels.append(1)
                    time.sleep(0.08)
        finally:
            cap.release()

    if len(faces) < 8:
        return 0

    recognizer = cv2.face.LBPHFaceRecognizer_create()
    recognizer.train(faces, np.array(labels))
    recognizer.write(MODEL_PATH)
    return len(faces)


def clear_enrollment():
    try:
        os.remove(MODEL_PATH)
    except OSError:
        pass


class FaceWatcher:
    """Background webcam guard.

    While running it does two jobs every frame:
      1. PRESENCE: detects movement in the camera's view (someone approaching from
         the front) and calls on_motion() - like a proximity guard.
      2. FACE UNLOCK: if the owner's enrolled face is recognized, calls on_owner()
         to auto-disarm (so the owner approaching cancels the alarm).
    Presence works even without an enrolled face; only auto-unlock needs enrollment.
    """

    # fraction of the frame that must change between frames to count as movement
    MOTION_RATIO = 0.02
    MOTION_HITS = 2

    def __init__(self, on_owner, on_motion=lambda *_: None, log=lambda *_: None):
        self.on_owner = on_owner
        self.on_motion = on_motion
        self.log = log
        self._thread = None
        self._stop = threading.Event()
        self._frame_lock = threading.Lock()
        self._last_frame = None       # most recent BGR frame, for snapshots
        self.cam_index = None         # which camera index the guard opened

    def save_snapshot(self, tag="front"):
        """Save the most recent camera frame as intruder evidence (front camera).
        Returns the saved path, or None if the guard has no live frame."""
        with self._frame_lock:
            frame = None if self._last_frame is None else self._last_frame.copy()
        if frame is None:
            return None
        return _save_frame(_cv2(), frame, tag)

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.running:
            return True
        if not available():
            self.log("warn", "Camera guard unavailable (OpenCV missing)")
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="camera-guard", daemon=True)
        self._thread.start()
        if is_enrolled():
            self.log("info", "👁 Camera guard active - presence detection + face auto-unlock")
        else:
            self.log("info", "👁 Camera guard active - presence detection (enroll a face for auto-unlock)")
        return True

    def stop(self):
        self._stop.set()

    def _loop(self):
        cv2 = _cv2()
        cascade = _cascade(cv2)
        recognizer = None
        if is_enrolled():
            try:
                recognizer = cv2.face.LBPHFaceRecognizer_create()
                recognizer.read(MODEL_PATH)
            except Exception:
                recognizer = None

        with _camera_lock:
            cap, index = open_camera_indexed()
            if cap is None:
                self.log("warn", "Webcam not available for camera guard")
                return
            self.cam_index = index
            # cap the capture resolution + frame rate: less data per frame and fewer
            # frames per second = much less CPU/heat (Surface cameras default to
            # 1280x720 @ 30fps, which is wasteful for guarding). Buffer of 1 means we
            # always grab the latest frame instead of churning through stale ones.
            try:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                cap.set(cv2.CAP_PROP_FPS, 10)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            except Exception:
                pass

            face_hits = 0
            motion_hits = 0
            prev = None
            try:
                while not self._stop.is_set():
                    ok, frame = cap.read()
                    if not ok:
                        self._stop.wait(0.3)
                        continue
                    with self._frame_lock:
                        self._last_frame = frame
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    # Haar detection + motion-diff cost scales with pixel count, so do
                    # them on a downscaled (~320px wide) copy - this is the main thing
                    # that keeps the CPU (and the fan) calm while the guard runs.
                    fh, fw = gray.shape[:2]
                    scale = 320.0 / fw if fw > 320 else 1.0
                    small = cv2.resize(gray, (0, 0), fx=scale, fy=scale) if scale < 1.0 else gray
                    blur = cv2.GaussianBlur(small, (21, 21), 0)

                    # --- face recognition (auto-unlock for the owner) ---
                    owner_seen = False
                    if recognizer is not None:
                        detected = cascade.detectMultiScale(small, 1.2, 5, minSize=(40, 40))
                        inv = 1.0 / scale
                        for (x, y, w, h) in detected:
                            # map the box back to full-res for a sharp ROI -> better match
                            X, Y, W, H = int(x * inv), int(y * inv), int(w * inv), int(h * inv)
                            roi = cv2.resize(gray[Y:Y + H, X:X + W], FACE_SIZE)
                            label, dist = recognizer.predict(roi)
                            if label == 1 and dist < CONFIDENCE_THRESHOLD:
                                owner_seen = True
                                break
                    face_hits = face_hits + 1 if owner_seen else 0
                    if face_hits >= REQUIRED_HITS:
                        self.on_owner()
                        break

                    # --- presence / movement in view ---
                    if prev is not None and not owner_seen:
                        delta = cv2.absdiff(prev, blur)
                        thresh = cv2.threshold(delta, 25, 255, cv2.THRESH_BINARY)[1]
                        ratio = float((thresh > 0).sum()) / thresh.size
                        if ratio > self.MOTION_RATIO:
                            motion_hits += 1
                            if motion_hits >= self.MOTION_HITS:
                                self.on_motion("Movement detected near the laptop (camera)")
                                motion_hits = 0
                        else:
                            motion_hits = 0
                    prev = blur
                    # ~2 processed frames/sec: plenty for presence + face unlock,
                    # and noticeably lighter on the CPU than running flat out.
                    self._stop.wait(0.5)
            finally:
                cap.release()
                self.cam_index = None
