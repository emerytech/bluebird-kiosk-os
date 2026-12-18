// First-boot wizard — explicit per-step navigation.
// Each step has its own primary "Continue →" button. WiFi connections happen
// in-place on Step 1 but no longer auto-advance; the user clicks Continue
// when they're satisfied with the network state.

const stepEls = document.querySelectorAll('.step');
const progressDots = document.querySelectorAll('.dot-step');
const chosen = { ssid: '', slug: '', tenant: '', pin: '' };
let currentStep = 0;

// ── Navigation ──────────────────────────────────────────────────────────────

function showStep(idx) {
  stepEls.forEach((el) => {
    el.classList.toggle('active', Number(el.dataset.step) === idx);
  });
  progressDots.forEach((d) => {
    const n = Number(d.dataset.progressStep);
    d.classList.toggle('done', n < idx);
    d.classList.toggle('current', n === idx);
  });
  currentStep = idx;
  // Per-step entry behavior.
  if (idx === 1) loadNetwork();
  if (idx === 2) startPair();
}

// ── License code formatting ─────────────────────────────────────────────────

function normalizeLicenseCode(raw) {
  // Strip whitespace + dashes, upper-case, then re-insert dashes every 4
  // chars after the BB prefix. Idempotent for already-formatted codes.
  const cleaned = String(raw || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  if (!cleaned) return '';
  let body = cleaned;
  if (body.startsWith('BB')) body = body.slice(2);
  const parts = [];
  for (let i = 0; i < body.length && parts.length < 3; i += 4) {
    parts.push(body.slice(i, i + 4));
  }
  return parts.length ? `BB-${parts.join('-')}` : 'BB';
}

// ── Toast ───────────────────────────────────────────────────────────────────

function toast(msg, kind = 'success') {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.className = `toast show ${kind}`;
  setTimeout(() => (t.className = 'toast'), 2500);
}

// ── Step 1: Network ─────────────────────────────────────────────────────────

async function loadNetwork() {
  const list = document.getElementById('wifi-list');
  const summary = document.getElementById('net-summary');
  list.innerHTML = '<div class="muted">Scanning…</div>';
  summary.innerHTML = '<span class="muted">Checking network status…</span>';

  let r;
  try {
    r = await fetch('/firstboot/wifi/scan').then((r) => r.json());
  } catch (e) {
    summary.innerHTML = '<span class="status-error">Network scan failed.</span>';
    list.innerHTML = '';
    return;
  }

  const status = r.status || {};
  const networks = Array.isArray(r.networks) ? r.networks : [];

  // Case 1: Ethernet/LAN is connected — the dominant message is "you're online".
  // Don't lead with WiFi clutter; only offer it as an optional toggle.
  if (status.ethernet) {
    summary.innerHTML = `
      <span class="status-ok">✓ Connected to LAN</span>
      <span class="muted"> via Ethernet (${escapeHTML(status.ethernet)})</span>
    `;
    if (networks.length) {
      list.innerHTML = `<button id="net-show-wifi" class="ghost">Use WiFi instead (${networks.length} network${networks.length === 1 ? '' : 's'} nearby)</button>`;
      document.getElementById('net-show-wifi').addEventListener('click', () => {
        renderWifiList(list, networks);
      });
    } else {
      list.innerHTML = '';
    }
    return;
  }

  // Case 2: Already on WiFi.
  if (status.wifi) {
    summary.innerHTML = `
      <span class="status-ok">✓ Connected to WiFi</span>
      <span class="muted"> — ${escapeHTML(status.wifi)}</span>
    `;
    renderWifiList(list, networks);
    return;
  }

  // Case 3: Not connected to anything.
  if (!networks.length) {
    summary.innerHTML = '<span class="status-warn">Not connected.</span> <span class="muted">Plug in an Ethernet cable, or check that this device has a working WiFi adapter.</span>';
    list.innerHTML = '';
    return;
  }
  summary.innerHTML = '<span class="status-warn">Not connected.</span> <span class="muted">Pick a WiFi network below, or plug in an Ethernet cable.</span>';
  renderWifiList(list, networks);
}

function renderWifiList(list, networks) {
  list.innerHTML = '';
  for (const n of networks) {
    const row = document.createElement('div');
    row.className = 'wifi-row';
    row.innerHTML = `
      <div>
        <div class="ssid"></div>
        <div class="meta"></div>
      </div>
      <button class="ghost">Connect</button>
    `;
    row.querySelector('.ssid').textContent = n.ssid;
    const sec = n.security || 'open';
    row.querySelector('.meta').textContent = `${n.signal}% · ${sec}`;
    row.querySelector('button').addEventListener('click', () => connectWifi(n));
    list.appendChild(row);
  }
}

// In-page WiFi-password modal — native prompt() is blocked by Chromium
// --kiosk, so we render the input ourselves and feed it via the on-screen
// keyboard widget defined in osk.js.
function askWifiPassword(network) {
  return new Promise((resolve) => {
    const modal = document.getElementById('wifi-modal');
    const input = document.getElementById('wifi-password-input');
    const show = document.getElementById('wifi-password-show');
    const sub = document.getElementById('wifi-modal-sub');
    const hint = document.getElementById('wifi-modal-hint');
    const btnOk = document.getElementById('btn-wifi-connect');
    const btnCancel = document.getElementById('btn-wifi-cancel');

    input.value = '';
    input.type = 'password';
    show.checked = false;
    hint.textContent = '';
    sub.textContent = `Network: ${network.ssid}`;
    modal.style.display = 'flex';
    // Defer focus so the OSK observer has a chance to bind the input.
    setTimeout(() => { input.focus(); }, 30);

    function cleanup() {
      window.BBOSK?.hide();
      modal.style.display = 'none';
      btnOk.removeEventListener('click', onOk);
      btnCancel.removeEventListener('click', onCancel);
      show.removeEventListener('change', onShow);
      input.removeEventListener('keydown', onKey);
    }
    function onOk() {
      const v = input.value;
      if (!v) { hint.textContent = 'Password is required.'; return; }
      cleanup();
      resolve(v);
    }
    function onCancel() { cleanup(); resolve(null); }
    function onShow() { input.type = show.checked ? 'text' : 'password'; }
    function onKey(e) {
      if (e.key === 'Enter') { e.preventDefault(); onOk(); }
      else if (e.key === 'Escape') { e.preventDefault(); onCancel(); }
    }

    btnOk.addEventListener('click', onOk);
    btnCancel.addEventListener('click', onCancel);
    show.addEventListener('change', onShow);
    input.addEventListener('keydown', onKey);
  });
}

async function connectWifi(network) {
  let password = '';
  if (network.security) {
    password = await askWifiPassword(network);
    if (!password) return;
  }
  toast(`Connecting to ${network.ssid}…`);
  let r;
  try {
    r = await fetch('/firstboot/wifi/connect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ssid: network.ssid, password }),
    }).then((r) => r.json());
  } catch (e) {
    toast(`Network error: ${e}`, 'error');
    return;
  }
  if (r.ok) {
    chosen.ssid = network.ssid;
    toast('Connected.', 'success');
    loadNetwork();   // refresh summary, do NOT advance
  } else {
    toast(`Failed: ${r.message}`, 'error');
  }
}

// ── Step 2: License code ────────────────────────────────────────────────────

async function redeemLicense() {
  window.BBOSK?.hide();
  const input = document.getElementById('license-input');
  const hint = document.getElementById('license-hint');
  const code = normalizeLicenseCode(input.value);
  input.value = code;
  hint.textContent = '';
  if (code.length < 8) {
    hint.textContent = 'Please enter the full license code.';
    return;
  }
  hint.textContent = 'Verifying…';
  let resp;
  try {
    resp = await fetch('/firstboot/license/redeem', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code }),
    });
  } catch (e) {
    hint.textContent = `Network error: ${e}`;
    return;
  }
  let body = {};
  try { body = await resp.json(); } catch (e) { body = {}; }
  if (!resp.ok) {
    hint.textContent = body.detail || `Server rejected code (HTTP ${resp.status}).`;
    return;
  }
  chosen.slug = body.slug || '';
  chosen.tenant = body.tenant_name || '';
  hint.innerHTML = `<span class="status-ok">✓ Linked to ${escapeHTML(chosen.tenant || chosen.slug)}</span>`;
  setTimeout(() => showStep(3), 600);
}

// ── Step 3: PIN ─────────────────────────────────────────────────────────────

function buildNumpad(targetInputId) {
  const input = document.getElementById(targetInputId);
  const dots = document.getElementById(targetInputId + '-dots');
  const refresh = () => {
    if (!dots) return;
    const v = input.value;
    dots.querySelectorAll('.pin-dot').forEach((d, i) => {
      d.classList.toggle('filled', i < v.length);
    });
  };
  document.querySelectorAll(`[data-numpad="${targetInputId}"] button`).forEach((b) => {
    b.addEventListener('click', () => {
      const k = b.dataset.key;
      if (k === 'back') input.value = input.value.slice(0, -1);
      else if (k === 'clear') input.value = '';
      else if (/^\d$/.test(k) && input.value.length < 6) input.value += k;
      refresh();
    });
  });
  refresh();
}

async function finalize() {
  const p1 = document.getElementById('pin-1').value;
  const p2 = document.getElementById('pin-2').value;
  if (p1.length !== 6 || p2.length !== 6) {
    toast('PIN must be 6 digits.', 'error');
    return;
  }
  if (p1 !== p2) {
    toast('PINs do not match.', 'error');
    return;
  }
  chosen.pin = p1;
  let r;
  try {
    r = await fetch('/firstboot/finalize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pin: chosen.pin }),
    });
  } catch (e) {
    toast(`Network error: ${e}`, 'error');
    return;
  }
  if (!r.ok) {
    const detail = await r.json().catch(() => ({}));
    toast(`Setup failed: ${detail.detail || r.status}`, 'error');
    return;
  }
  showStep(4);
  setTimeout(() => {
    fetch('/admin/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pin: chosen.pin }),
    })
      .then((r) => r.json())
      .then((body) => {
        if (!body || !body.session_token) return;
        return fetch('/admin/system/reboot', {
          method: 'POST',
          headers: { 'X-Admin-Session': body.session_token },
        });
      })
      .catch(() => {});
  }, 3000);
}

// ── Utility ─────────────────────────────────────────────────────────────────

function escapeHTML(s) {
  return String(s).replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])
  );
}

// ── Wiring ──────────────────────────────────────────────────────────────────

document.getElementById('btn-start').addEventListener('click', () => showStep(1));
document.getElementById('btn-network-continue').addEventListener('click', () => showStep(2));
document.getElementById('btn-license').addEventListener('click', redeemLicense);
document.getElementById('btn-license-back').addEventListener('click', startPair);
document.getElementById('btn-finalize').addEventListener('click', finalize);


const licenseInput = document.getElementById('license-input');
licenseInput.addEventListener('input', (e) => {
  const formatted = normalizeLicenseCode(e.target.value);
  if (formatted !== e.target.value) {
    e.target.value = formatted;
  }
});
licenseInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') { e.preventDefault(); redeemLicense(); }
});

buildNumpad('pin-1');
buildNumpad('pin-2');
const byId = id => document.getElementById(id);
let cycle = 0, attempt = '', timer;
function stopPair() { cycle++; clearTimeout(timer); }
async function pairCall(action, id) {
  const res = await fetch('/firstboot/pair/' + action, {method: 'POST', headers: {'X-Setup-Attempt':attempt}});
  const result = await res.json();
  if (id !== cycle) return;
  if (!res.ok) throw Error(result.detail || 'Pairing unavailable.');
  return result;
}
function failure(err, id) {
  if (id !== cycle) return;
  byId('pair-status').textContent = err.message || 'Try a new code.';
  byId('new-code').hidden = false;
}
async function startPair() {
  stopPair();
  const id = cycle;
  byId('manual-form').hidden = true;
  byId('scan').hidden = false;
  byId('confirm').hidden = byId('qr').hidden = true;
  byId('new-code').hidden = false;
  byId('pair-code').textContent = '';
  byId('pair-status').textContent = 'Getting your code…';
  try {
    const r = await pairCall('start', id);
    if (!r) return;
    attempt = r.attempt;
    byId('qr').src = 'data:image/png;base64,' + r.qr;
    byId('qr').hidden = false;
    byId('pair-code').textContent = r.code.slice(0,4) + '-' + r.code.slice(4);
    byId('pair-status').textContent = 'Waiting for approval · Valid for 10 minutes';
    async function check() {
      try {
        const linking = await pairCall('status', id);
        if (!linking) return;
        if (linking.state === 'waiting') { timer = setTimeout(check, 4000); return; }
        byId('pair-status').textContent = 'Link to ' + linking.tenant_name + ' (' + linking.slug + ')? Only confirm your own campus.';
        byId('confirm').hidden = false;
      } catch (err) { failure(err, id); }
    }
    timer = setTimeout(check, 4000);
  } catch (err) { failure(err, id); }
}
byId('back-net').onclick = () => {stopPair(); showStep(1);};
byId('new-code').onclick = startPair;
byId('manual').onclick = () => {
  stopPair(); byId('scan').hidden = true; byId('manual-form').hidden = false; licenseInput.focus();
};
byId('confirm').onclick = async () => {
  const id = cycle;
  const buttons = ['confirm','new-code','manual','back-net'];
  buttons.forEach(key => byId(key).disabled = true);
  try {
    const result = await pairCall('confirm', id);
    if (result && result.slug) { stopPair(); showStep(3); }
  } catch (err) { failure(err, id); }
  finally { buttons.forEach(key => byId(key).disabled = false); }
};
showStep(document.body.dataset.linked === 'yes' ? 3 : 0);
