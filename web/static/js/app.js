/* Anti-Theft - dashboard client */

const socket = io();
let lastEventCount = 0;
let armedSince = null;
let sensorCount = '-';
let faceEnrolled = false;

// ---------------- live connection ----------------
socket.on('connect', () => document.getElementById('connDot').classList.add('live'));
socket.on('disconnect', () => document.getElementById('connDot').classList.remove('live'));
socket.on('status', renderStatus);
socket.on('event', (evt) => { prependEvent(evt); });

// ---------------- status rendering ----------------
function renderStatus(s) {
  const ring = document.getElementById('statusRing');
  const label = document.getElementById('statusLabel');
  const sub = document.getElementById('statusSub');
  const armBtn = document.getElementById('armBtn');
  const disarmRow = document.getElementById('disarmRow');

  ring.classList.remove('armed', 'arming', 'alarm');

  if (s.alarm_active) {
    ring.classList.add('alarm');
    label.textContent = 'ALARM!';
    sub.textContent = s.alarm_reason || 'Intrusion';
    showAlarm(true, s.alarm_reason);
  } else {
    showAlarm(false);
    if (s.arming) {
      ring.classList.add('arming');
      label.textContent = 'STARTING…';
      sub.textContent = 'Step away now';
    } else if (s.armed) {
      ring.classList.add('armed');
      label.textContent = 'SIREN ON';
      sub.textContent = 'Laptop protected';
    } else {
      label.textContent = 'SIREN OFF';
      sub.textContent = 'Tap to turn on';
    }
  }

  // arm/disarm controls
  if (s.armed || s.arming) {
    armBtn.classList.add('hidden');
    disarmRow.classList.remove('hidden');
  } else {
    armBtn.classList.remove('hidden');
    disarmRow.classList.add('hidden');
  }

  // battery
  if (s.battery) {
    const pct = s.battery.percent;
    document.getElementById('battPct').textContent = pct === null ? 'N/A' : pct + '%';
    const fill = document.getElementById('battFill');
    fill.style.width = (pct === null ? 0 : pct) + '%';
    fill.style.background = pct !== null && pct < 20 ? 'var(--danger)' : 'var(--aqua)';
    const plugged = s.battery.plugged;
    document.getElementById('battState').textContent =
      plugged === null ? 'No battery sensor' : (plugged ? '⚡ Charging / plugged in' : '🔋 On battery');
  }

  // events (full snapshot)
  if (Array.isArray(s.events)) {
    renderEvents(s.events);
  }

  // top stat strip
  const sa = document.getElementById('statArmed');
  if (sa) {
    sa.textContent = s.alarm_active ? 'ALARM' : s.arming ? 'Starting' : s.armed ? 'Siren ON' : 'Siren OFF';
    sa.style.color = s.alarm_active ? 'var(--danger)' : s.armed ? 'var(--aqua)' : 'var(--text)';
  }
  if (document.getElementById('statBatt') && s.battery)
    document.getElementById('statBatt').textContent = s.battery.percent === null ? 'N/A' : s.battery.percent + '%';
  if (document.getElementById('statSensors'))
    document.getElementById('statSensors').textContent = sensorCount;
  if ((s.armed || s.arming) && !armedSince) armedSince = Date.now();
  if (!s.armed && !s.arming) armedSince = null;
}

function tickUptime() {
  const el = document.getElementById('statUptime');
  if (!el) return;
  if (!armedSince) { el.textContent = '-'; return; }
  let sec = Math.floor((Date.now() - armedSince) / 1000);
  const h = Math.floor(sec / 3600); sec %= 3600;
  const m = Math.floor(sec / 60); sec %= 60;
  el.textContent = (h ? h + 'h ' : '') + (m ? m + 'm ' : '') + sec + 's';
}
setInterval(tickUptime, 1000);

function renderEvents(events) {
  const list = document.getElementById('logList');
  list.innerHTML = '';
  events.forEach(e => list.appendChild(eventNode(e)));
  document.getElementById('logCount').textContent = events.length;
  lastEventCount = events.length;
}

function prependEvent(e) {
  const list = document.getElementById('logList');
  list.insertBefore(eventNode(e), list.firstChild);
  document.getElementById('logCount').textContent = ++lastEventCount;
}

function eventNode(e) {
  const li = document.createElement('li');
  li.className = e.level || 'info';
  li.innerHTML = `<span class="log-time">${e.time}</span><span class="log-msg">${escapeHtml(e.message)}</span>`;
  return li;
}

function escapeHtml(s) {
  return String(s).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
}

// ---------------- alarm overlay ----------------
function showAlarm(show, reason) {
  const o = document.getElementById('alarmOverlay');
  if (show) {
    const wasHidden = o.classList.contains('hidden');
    o.classList.remove('hidden');
    if (reason) document.getElementById('alarmReason').textContent = reason;
    // The moment the siren goes off, put the cursor in the PIN box. Focusing it
    // immediately pauses ALL detection (see wirePinEntry), so the owner can type
    // the PIN without their own keystrokes/mouse re-triggering the alarm - and
    // they can start typing straight away without reaching for the field.
    if (wasHidden) {
      const pin = document.getElementById('overlayPin');
      if (pin) setTimeout(() => pin.focus(), 50);
    }
  } else {
    o.classList.add('hidden');
  }
}

// ---------------- actions ----------------
async function post(url, body) {
  const res = await fetch(url, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {})
  });
  return { ok: res.ok, data: await res.json().catch(() => ({})) };
}

async function arm() {
  document.getElementById('armErr').textContent = '';
  await post('/api/arm');
}

async function disarm() {
  const pin = document.getElementById('disarmPin').value.trim();
  const { data } = await post('/api/disarm', { pin });
  document.getElementById('armErr').textContent = data.ok ? '' : (data.error || 'Error');
  if (data.ok) document.getElementById('disarmPin').value = '';
}

async function disarmFromOverlay() {
  const pin = document.getElementById('overlayPin').value.trim();
  const { data } = await post('/api/disarm', { pin });
  document.getElementById('overlayErr').textContent = data.ok ? '' : (data.error || 'Error');
  if (data.ok) document.getElementById('overlayPin').value = '';
}

async function enrollFace() {
  const btn = document.getElementById('enrollBtn');
  const err = document.getElementById('faceErr');
  const pin = document.getElementById('enrollPin').value.trim();
  err.textContent = 'Look at the camera…';
  btn.disabled = true;
  const { data } = await post('/api/enroll', { pin });
  btn.disabled = false;
  if (data.ok) {
    err.textContent = `Enrolled ✓ (${data.samples} samples)`;
    document.getElementById('enrollPin').value = '';
    loadConfig();
  } else {
    err.textContent = data.error || 'Enrollment failed';
  }
}

// map a 1..10 sensitivity level <-> accelerometer threshold (g)
const LVL_MIN = 1, LVL_MAX = 10, THR_MIN = 0.02, THR_MAX = 0.30;
function levelToThreshold(lvl) {
  return +(THR_MAX - (lvl - LVL_MIN) * (THR_MAX - THR_MIN) / (LVL_MAX - LVL_MIN)).toFixed(3);
}
function thresholdToLevel(thr) {
  return Math.round(LVL_MIN + (THR_MAX - thr) * (LVL_MAX - LVL_MIN) / (THR_MAX - THR_MIN));
}
function sensitivityWord(lvl) {
  return lvl >= 9 ? 'very high' : lvl >= 7 ? 'high' : lvl >= 4 ? 'medium' : 'low';
}

// sound: level 1..10 <-> RMS threshold (0.04 sensitive .. 0.40 loud-only)
const SND_MIN = 0.04, SND_MAX = 0.40;
function levelToSound(lvl) {
  return +(SND_MAX - (lvl - LVL_MIN) * (SND_MAX - SND_MIN) / (LVL_MAX - LVL_MIN)).toFixed(3);
}
function soundToLevel(thr) {
  return Math.round(LVL_MIN + (SND_MAX - thr) * (LVL_MAX - LVL_MIN) / (SND_MAX - SND_MIN));
}

const motionSlider = document.getElementById('motionSlider');
if (motionSlider) {
  motionSlider.addEventListener('input', () => {
    document.getElementById('motionVal').textContent = sensitivityWord(+motionSlider.value);
  });
}
const soundSlider = document.getElementById('soundSlider');
if (soundSlider) {
  soundSlider.addEventListener('input', () => {
    document.getElementById('soundVal').textContent = sensitivityWord(+soundSlider.value);
  });
}

async function saveSettings() {
  const dets = {};
  document.querySelectorAll('#toggles input[data-det]').forEach(cb => dets[cb.dataset.det] = cb.checked);
  const pin = document.getElementById('settingsPin').value.trim();
  const body = { detectors: dets, pin };
  if (motionSlider) body.motion_threshold = levelToThreshold(+motionSlider.value);
  if (soundSlider) body.sound_threshold = levelToSound(+soundSlider.value);
  const { data } = await post('/api/settings', body);
  document.getElementById('settingsErr').textContent = data.ok ? 'Saved ✓' : (data.error || 'Error');
  if (data.ok) document.getElementById('settingsPin').value = '';
}

// while typing the PIN, tell the server to FULLY pause detection so our own
// keyboard/mouse can't re-trigger the siren before we finish disarming.
function wirePinEntry(el) {
  if (!el) return;
  // re-assert the pause on focus AND on every keystroke, so it can never lapse
  // part-way through typing the PIN (a single focus event could be missed).
  const hold = () => post('/api/pin_entry', { active: true });
  el.addEventListener('focus', hold);
  el.addEventListener('keydown', hold);
  el.addEventListener('input', hold);
  el.addEventListener('blur', () => post('/api/pin_entry', { active: false }));
}
['overlayPin', 'disarmPin', 'settingsPin', 'enrollPin', 'curPin', 'newPin', 'disconnectPin']
  .forEach(id => wirePinEntry(document.getElementById(id)));

// Press Enter in a PIN box to submit it - no need to reach for the button while
// the siren is wailing. (The keystroke itself is ignored, detection is paused.)
function onEnter(id, fn) {
  const el = document.getElementById(id);
  if (el) el.addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); fn(); }
  });
}
onEnter('overlayPin', disarmFromOverlay);
onEnter('disarmPin', disarm);

async function disconnectServer() {
  const pin = document.getElementById('disconnectPin').value.trim();
  const err = document.getElementById('disconnectErr');
  err.textContent = '';
  const { data } = await post('/api/disconnect', { pin });
  if (data.ok) {
    document.body.innerHTML =
      '<div style="display:grid;place-items:center;height:100vh;text-align:center;font-family:Sora,sans-serif;color:#84a8a8">' +
      '<div><h1 style="color:#22e3c4">Anti-Theft stopped</h1>' +
      '<p>The background app has been closed.<br>To start again, double-click <b>AntiTheft.exe</b>.</p></div></div>';
  } else {
    err.textContent = data.error || 'Could not disconnect';
  }
}

async function changePin() {
  const current_pin = document.getElementById('curPin').value.trim();
  const new_pin = document.getElementById('newPin').value.trim();
  const { data } = await post('/api/change_pin', { current_pin, new_pin });
  document.getElementById('pinErr').textContent = data.ok ? 'PIN updated ✓' : (data.error || 'Error');
  if (data.ok) { document.getElementById('curPin').value = ''; document.getElementById('newPin').value = ''; }
}

// ---------------- theme ----------------
document.getElementById('themeToggle').addEventListener('click', () => {
  const html = document.documentElement;
  const next = html.dataset.theme === 'dark' ? 'light' : 'dark';
  html.dataset.theme = next;
  post('/api/settings', { theme: next, pin: 'theme-only' }); // theme allowed; ignored if pin wrong
});

// ---------------- load config (detectors + face status) ----------------
async function loadConfig() {
  const res = await fetch('/api/config');
  const cfg = await res.json();
  if (cfg.detectors) {
    document.querySelectorAll('#toggles input[data-det]').forEach(cb => {
      cb.checked = cfg.detectors[cb.dataset.det] !== false;
    });
    sensorCount = Object.values(cfg.detectors).filter(Boolean).length + ' / ' +
      Object.keys(cfg.detectors).length;
    if (document.getElementById('statSensors'))
      document.getElementById('statSensors').textContent = sensorCount;
  }
  if (motionSlider && typeof cfg.motion_threshold === 'number') {
    const lvl = Math.max(LVL_MIN, Math.min(LVL_MAX, thresholdToLevel(cfg.motion_threshold)));
    motionSlider.value = lvl;
    document.getElementById('motionVal').textContent = sensitivityWord(lvl);
  }
  if (soundSlider && typeof cfg.sound_threshold === 'number') {
    const lvl = Math.max(LVL_MIN, Math.min(LVL_MAX, soundToLevel(cfg.sound_threshold)));
    soundSlider.value = lvl;
    document.getElementById('soundVal').textContent = sensitivityWord(lvl);
  }
  faceEnrolled = !!cfg.face_enrolled;
  applyOverlayMode();
  const badge = document.getElementById('faceBadge');
  const state = document.getElementById('faceState');
  const dot = document.getElementById('faceDot');
  const btn = document.getElementById('enrollBtn');
  if (!cfg.face_available) {
    badge.textContent = 'N/A';
    state.textContent = 'Camera unavailable';
    if (dot) dot.style.background = 'var(--muted)';
    if (btn) btn.disabled = true;
  } else if (cfg.face_enrolled) {
    badge.textContent = 'Active';
    state.textContent = 'Face enrolled';
    if (dot) dot.style.background = 'var(--aqua)';
  } else {
    badge.textContent = 'Off';
    state.textContent = 'Not enrolled';
    if (dot) dot.style.background = 'var(--warn)';
  }
}

// show the camera/face line in the alarm overlay only if a face is enrolled
function applyOverlayMode() {
  const faceLine = document.getElementById('overlayFaceLine');
  const pinLine = document.getElementById('overlayPinLine');
  if (faceLine) faceLine.style.display = faceEnrolled ? '' : 'none';
  if (pinLine) pinLine.textContent = faceEnrolled
    ? 'Or enter your secret PIN to turn the siren off.'
    : 'Enter your secret PIN to turn the siren off.';
}

// ---------------- evidence count badge ----------------
async function refreshEvidenceCount() {
  try {
    const res = await fetch('/api/evidence');
    const data = await res.json();
    const n = (data.items || []).length;
    const el = document.getElementById('evidenceCount');
    if (el) {
      el.textContent = n;
      el.classList.toggle('hidden', n === 0);
    }
  } catch (e) { /* ignore */ }
}
// new evidence is logged as an event, so refresh the count when one arrives
socket.on('event', (evt) => {
  if (evt && typeof evt.message === 'string' && evt.message.indexOf('Evidence') !== -1)
    refreshEvidenceCount();
});

// ---------------- keep the log card the same height as the settings card ----------------
// CSS grid auto-rows grow with the log content, so pin the log card's height to the
// adjacent settings card and let the inner list scroll instead of stretching the card.
function syncLogHeight() {
  const log = document.querySelector('.log-card');
  const settings = document.querySelector('.settings-card');
  if (!log || !settings) return;
  if (window.innerWidth <= 1050) { log.style.height = ''; return; } // stacked: let CSS cap it
  log.style.height = '';                       // measure natural row height first
  log.style.height = settings.offsetHeight + 'px';
}
window.addEventListener('resize', syncLogHeight);
if (window.ResizeObserver) {
  const sc = document.querySelector('.settings-card');
  if (sc) new ResizeObserver(syncLogHeight).observe(sc);
}

// ---------------- init ----------------
loadConfig();
refreshEvidenceCount();
fetch('/api/status').then(r => r.json()).then(renderStatus);
syncLogHeight();
