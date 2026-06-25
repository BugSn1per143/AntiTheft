/* Anti-Theft - evidence page */

function escapeHtml(s) {
  return String(s).replace(/[&<>"]/g, c =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}

async function post(url, body) {
  const res = await fetch(url, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {})
  });
  return { ok: res.ok, data: await res.json().catch(() => ({})) };
}

async function loadEvidence() {
  const res = await fetch('/api/evidence');
  const data = await res.json();
  const items = data.items || [];
  const grid = document.getElementById('evGrid');
  const empty = document.getElementById('evEmpty');
  document.getElementById('evCount').textContent = items.length;
  grid.innerHTML = '';
  if (!items.length) {
    empty.classList.remove('hidden');
    return;
  }
  empty.classList.add('hidden');
  items.forEach(it => grid.appendChild(card(it)));
}

function card(it) {
  const el = document.createElement('div');
  el.className = 'card ev-card';
  const camLabel = it.camera === 'rear' ? 'Rear camera' : 'Front camera';
  el.innerHTML = `
    <div class="ev-photo">
      <img src="/evidence/img/${encodeURIComponent(it.file)}" alt="Intruder"
           loading="lazy" onclick="openLightbox(this.src)">
      <span class="ev-cam">${escapeHtml(camLabel)}</span>
    </div>
    <div class="ev-meta">
      <div class="ev-sensor">🎯 ${escapeHtml(it.sensor || it.detector || 'Sensor')}</div>
      <div class="ev-time">🕒 ${escapeHtml(it.time || '')}</div>
      <div class="ev-reason muted">${escapeHtml(it.reason || '')}</div>
    </div>
    <button class="btn btn-ghost btn-sm ev-del" data-id="${escapeHtml(it.id)}">🗑 Delete</button>`;
  el.querySelector('.ev-del').addEventListener('click', () => deleteOne(it.id));
  return el;
}

async function deleteOne(id) {
  const pin = document.getElementById('evPin').value.trim();
  const err = document.getElementById('evErr');
  err.textContent = '';
  if (!pin) { err.textContent = 'Enter your PIN to delete.'; return; }
  const { data } = await post('/api/evidence/delete', { id, pin });
  if (data.ok) { loadEvidence(); }
  else { err.textContent = data.error || 'Could not delete'; }
}

async function clearAll() {
  const pin = document.getElementById('evPin').value.trim();
  const err = document.getElementById('evErr');
  err.textContent = '';
  if (!pin) { err.textContent = 'Enter your PIN to delete.'; return; }
  if (!confirm('Delete ALL evidence photos? This cannot be undone.')) return;
  const { data } = await post('/api/evidence/clear', { pin });
  if (data.ok) { document.getElementById('evPin').value = ''; loadEvidence(); }
  else { err.textContent = data.error || 'Could not clear'; }
}

// ---------------- lightbox ----------------
function openLightbox(src) {
  document.getElementById('lightboxImg').src = src;
  document.getElementById('lightbox').classList.remove('hidden');
}
function closeLightbox() {
  document.getElementById('lightbox').classList.add('hidden');
}

// ---------------- theme ----------------
document.getElementById('themeToggle').addEventListener('click', () => {
  const html = document.documentElement;
  const next = html.dataset.theme === 'dark' ? 'light' : 'dark';
  html.dataset.theme = next;
  post('/api/settings', { theme: next, pin: 'theme-only' });
});

// ---------------- init ----------------
loadEvidence();
setInterval(loadEvidence, 5000);
