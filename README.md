# 🛡 Anti-Theft - Smart Laptop Guardian

**A Windows anti-theft alarm for laptops, with a live web dashboard.**

Arm it before you step away from your laptop in a café, library, classroom or office.
While **armed**, any sign of tampering - touching it, moving it, removing the charger,
opening the lid, plugging in a USB, or trying to shut it down - instantly raises a loud
wailing **siren**. The siren only stops when **your face is recognised by the webcam**
(hands-free) or when your secret **PIN** is entered. It also **photographs the intruder**
and **survives a forced power-off**.

---

## ⬇️ Download (ready-to-run)

No Python, no install, just grab the single file and double-click it:

### **➡️ [Download AntiTheft.exe (latest release)](https://github.com/BugSn1per143/AntiTheft-Release/releases/latest)**

1. Open the link, download **`AntiTheft.exe`** under *Assets*.
2. Double-click it and the dashboard opens in your browser automatically.
3. Create your PIN, *(optionally)* enroll your face, press **Turn ON Siren**, and step away.

> The exe is **self-signed**, so on other PCs Windows SmartScreen may say "unknown
> publisher", click **More info → Run anyway**. This is normal for a free, non-commercial
> tool. (The `run.bat` in the source needs Python installed, so for everyday use prefer the
> `.exe` above.)

---

## 1. What it does (at a glance)

| | |
| --- | --- |
| 🔔 **Loud siren** | An oscillating two-tone alarm loops until the owner turns it off. |
| 👁 **Face unlock** | Look at the camera and the siren stops automatically - no typing. |
| 🔑 **PIN backup** | A secret PIN turns the siren off (stored only as a salted hash). |
| 📸 **Evidence** | Snaps photos of whoever is at the laptop and saves them with time + reason. |
| ♻️ **Power-off proof** | If a thief force-restarts the laptop, protection auto-resumes on boot. |
| 📱 **Phone control** | Watch status and turn the siren off from your phone on the same Wi-Fi. |
| 🖥 **Live dashboard** | A clean dark/aqua web dashboard with real-time status and an activity log. |

---

## 2. How it detects tampering

While armed, eight independent sensors watch the laptop. Each one can be turned **on or
off** from the dashboard, and you only need a few that suit you:

| Detection | How it works |
| --- | --- |
| **Touch / move the laptop** (like a car alarm) | Accelerometer - detects any bump, lift or movement of the body |
| **Someone comes near** (movement in front) | Webcam presence / motion detection |
| **Noise nearby** (any direction) | Microphone loudness (off by default) |
| **Charger / power cable removed** | Battery power-state monitor |
| **Mouse / keyboard / button activity** | Global input listeners |
| **USB device plugged / unplugged** | Windows device-change events |
| **Laptop lid opened / closed** | Windows power-setting notifications |
| **Shutdown / power-off attempt** | Intercepted **and blocked** until disarmed |

> ### "Can it sense someone *before* they touch it?"
> Being honest about the hardware: a laptop has **no 360° proximity sensor** (phones do,
> laptops don't), so detecting someone standing behind or beside it without contact isn't
> physically possible. Anti-Theft gets as close as the hardware allows by combining
> **three senses**:
> - **Accelerometer** - any touch/lift/move of the body (a car-alarm-style shock sensor).
> - **Webcam presence** - movement seen in front, where a thief reaches in. Your enrolled
>   face cancels it instead of alarming.
> - **Microphone** - a loud noise from any direction (optional, off by default).
>
> The **Touch** and **Noise** sensitivity are adjustable with sliders on the dashboard.

---

## 3. Security & anti-tamper

This is built so a thief **can't simply switch the protection off**:

- **Turning the siren off needs the owner** - either the enrolled **face** or the **PIN**.
- **The PIN is never stored in plain text** - only a salted SHA-256 hash is kept.
- **Disabling any sensor, enrolling a new face, or stopping the app all require the PIN**,
  so an intruder can't quietly weaken the protection.
- **Evidence can't be erased without the PIN** - deleting photos is PIN-protected.
- **Survives a forced power-off** - if someone holds the power button while the siren
  wails, the app **auto-relaunches at the next Windows logon and resumes the armed state**,
  with all earlier evidence still on disk.
- **Software shutdown is blocked** while armed (Windows shows the app is preventing
  shutdown until it's disarmed).

---

## 4. Evidence - see who touched your laptop

The instant the siren is raised, Anti-Theft saves a **snapshot from the front webcam**
(plus any second/rear camera, best-effort). If the intruder keeps moving in view - for
example reaching in to silence the siren - **more photos are grabbed** automatically.

Every photo is filed on a dedicated **Evidence** page with the **time** and **which
sensor tripped**. The files are stored in `%USERPROFILE%\.anti-theft\evidence\`, so they
**survive a reboot** and stay until *you* delete them (deleting needs the PIN).

---

## 5. How to use it (end users)

Just the one file - **`AntiTheft.exe`**. Double-click it:

1. **It opens the dashboard** in your browser automatically and keeps running quietly in
   the background (visible as `AntiTheft.exe` in Task Manager).
2. **Create your secret PIN.**
3. *(Optional)* Click **Enroll My Face** and look at the camera. If the camera won't open,
   allow it in **Settings → Privacy → Camera → Let desktop apps access your camera**. With
   a face added, your **face *or* PIN** turns the siren off.
4. **Press “Turn ON Siren” and step away.** A 5-second countdown lets you move back first.
5. **To turn the siren off:** look at the camera, or type your **PIN** and press Enter
   (you can also do this from your phone on the same Wi-Fi).
6. **To stop the app completely:** click **Disconnect Server** on the dashboard. To start
   again, just double-click `AntiTheft.exe`.

A short how-to guide is also shown right on the dashboard.

---

## 6. How it's built (tech overview)

| Layer | Technology |
| --- | --- |
| **Language** | Python 3.11 |
| **Web dashboard** | Flask + Socket.IO (real-time updates), HTML/CSS/JS (dark + aqua theme) |
| **Face recognition** | OpenCV LBPH recognizer + Haar cascade (no GPU/compiler needed) |
| **Accelerometer** | Windows Sensors API via `winsdk` |
| **Microphone** | `sounddevice` (RMS loudness) |
| **USB / lid / shutdown** | Native Win32 messages via `pywin32` / `ctypes` |
| **Siren** | A two-tone WAV generated with NumPy, looped through `winsound` |
| **Packaging** | PyInstaller → a single `AntiTheft.exe` |

**Architecture (modules in `guardian/`):**

- `app.py` - entry point; wires everything together and starts the server.
- `detector.py` - the detection engine; one background thread per sensor.
- `face.py` - face enrollment + the webcam guard (presence + auto-unlock).
- `alarm.py` - siren generation and playback.
- `state.py` - thread-safe shared state, pushed live to the dashboard.
- `config.py` - settings + salted PIN hashing (in `%USERPROFILE%\.anti-theft\`).
- `evidence.py` - intruder photo store with metadata + pruning.
- `autostart.py` - re-launch after a reboot (per-user registry `Run` key).
- `server.py` - Flask/Socket.IO routes and the dashboard API.
- `web/` - the dashboard (templates, CSS, JS) and the Evidence page.

---

## 7. Build / run from source (developers)

```powershell
pip install -r requirements.txt
python generate_logo.py                           # generate the logo + .ico
python app.py                                      # run from source → http://127.0.0.1:5000
pyinstaller --clean --noconfirm antitheft.spec     # build dist\AntiTheft.exe
```

---

## 8. Honest limits

- **Face unlock & webcam presence need a working webcam** with camera access enabled. If
  the camera isn't available, the **PIN** still turns the siren off.
- **No 360° proximity sensor exists on laptops** - “someone comes near” is approximated by
  webcam (front) + microphone (noise) + accelerometer (touch/move).
- **A hardware power-cut can't be stopped by software.** The *software* shutdown is
  blocked, but holding the power button can't be. Anti-Theft's answer is to **relaunch and
  re-arm at the next logon** with the evidence already saved - so a hard power-off destroys
  neither the protection nor the proof.
- A skilled thief could end `AntiTheft.exe` from Task Manager. For full protection, also
  set a **Windows login password** and a **BIOS/UEFI password**.
- The packaged exe is **self-signed**, so on *other* PCs Windows SmartScreen may warn about
  an unknown publisher (no warning on your own machine). Removing that warning everywhere
  requires a paid CA / EV code-signing certificate.

---

## 9. Privacy

All your data - settings, the salted PIN hash, the face model and the evidence photos -
stays **only on your own laptop**, in `%USERPROFILE%\.anti-theft\`. Nothing is uploaded
anywhere; the dashboard is served locally and is reachable only on your own Wi-Fi.

---

*Anti-Theft is a defensive personal-security tool. Use it only on your own device.*
