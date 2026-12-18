let sessionToken = null;

function toast(msg, kind = 'success') {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.className = `toast show ${kind}`;
  setTimeout(() => (t.className = 'toast'), 2500);
}

async function api(path, opts = {}) {
  opts.headers = opts.headers || {};
  opts.headers['Content-Type'] = 'application/json';
  if (sessionToken) opts.headers['X-Admin-Session'] = sessionToken;
  const r = await fetch(path, opts);
  if (r.status === 401) {
    showLogin();
    throw new Error('unauthorized');
  }
  return r;
}

// ── Shuffled-keypad PIN entry ───────────────────────────────────────────────
// Mirrors the cloud Legacy Wall kiosk PIN UX: 6 dots, 3-column grid, digits
// reshuffled on every open. Auto-submits at 6 chars. No text input means no
// Chromium autofill to fight.

let _pinVal = '';
let _pinSubmitting = false;

function pinShuffleGrid() {
  const grid = document.getElementById('pin-grid');
  if (!grid) return;
  const digits = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9];
  // Fisher–Yates shuffle.
  for (let i = digits.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [digits[i], digits[j]] = [digits[j], digits[i]];
  }
  let html = '';
  for (let k = 0; k < 10; k++) {
    const d = digits[k];
    if (k === 9) {
      // Bottom row: Cancel · last-digit · Backspace
      html += '<button class="pin-key action" data-act="cancel">Cancel</button>';
      html += `<button class="pin-key" data-digit="${d}">${d}</button>`;
      html += '<button class="pin-key action" data-act="back">⌫</button>';
    } else {
      html += `<button class="pin-key" data-digit="${d}">${d}</button>`;
    }
  }
  grid.innerHTML = html;
  grid.querySelectorAll('[data-digit]').forEach(b => {
    b.addEventListener('click', () => pinDigit(b.dataset.digit));
  });
  grid.querySelectorAll('[data-act="back"]').forEach(b => {
    b.addEventListener('click', pinBack);
  });
  grid.querySelectorAll('[data-act="cancel"]').forEach(b => {
    b.addEventListener('click', pinCancel);
  });
}

function pinUpdateDots() {
  for (let i = 0; i < 6; i++) {
    const dot = document.getElementById('pd-' + i);
    if (dot) dot.classList.toggle('filled', i < _pinVal.length);
  }
}

function pinClear() {
  _pinVal = '';
  _pinSubmitting = false;
  const err = document.getElementById('pin-err');
  if (err) err.textContent = '';
  pinUpdateDots();
  pinShuffleGrid();
}

function pinDigit(d) {
  if (_pinSubmitting || _pinVal.length >= 6) return;
  _pinVal += String(d);
  pinUpdateDots();
  if (_pinVal.length >= 6) {
    pinAutoSubmit();
  }
}

function pinBack() {
  if (_pinSubmitting) return;
  _pinVal = _pinVal.slice(0, -1);
  pinUpdateDots();
  const err = document.getElementById('pin-err');
  if (err) err.textContent = '';
}

function pinCancel() {
  pinClear();
}

async function pinAutoSubmit() {
  if (_pinSubmitting) return;
  _pinSubmitting = true;
  const err = document.getElementById('pin-err');
  if (err) err.textContent = '';
  try {
    const r = await fetch('/admin/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pin: _pinVal }),
    });
    const body = await r.json();
    if (!r.ok || !body.ok) {
      if (body.error === 'locked_out') {
        if (err) err.textContent = `Locked out for ${body.retry_after_seconds}s.`;
      } else {
        if (err) err.textContent = 'Invalid PIN.';
      }
      // Reshuffle on failure so the user can't lean on muscle memory.
      pinClear();
      return;
    }
    sessionToken = body.session_token;
    pinClear();
    showPanels();
  } catch (e) {
    if (err) err.textContent = 'Network error.';
    pinClear();
  }
}

function showLogin() {
  document.getElementById('login').style.display = 'block';
  document.getElementById('panels').style.display = 'none';
  pinClear();
}

// Re-shuffle whenever the page regains focus — covers the "user dismissed
// the admin overlay and reopened it" case so the keypad layout is fresh
// every time.
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') pinClear();
});
window.addEventListener('pageshow', pinClear);

function showPanels() {
  document.getElementById('login').style.display = 'none';
  document.getElementById('panels').style.display = 'block';
  loadNetwork();
}

function setTab(name) {
  document.querySelectorAll('.tabs button').forEach((b) =>
    b.classList.toggle('active', b.dataset.tab === name)
  );
  document.querySelectorAll('.pane').forEach((p) =>
    p.classList.toggle('active', p.dataset.tab === name)
  );
  if (name === 'network') loadNetwork();
  if (name === 'display') loadDisplay();
  if (name === 'printer') usbPanel('refresh');
  if (name === 'console') consoleLoad();
  if (name === 'kiosk') loadKiosk();
  if (name === 'system') pollUpdateStatus();
}

// Old login() / btn-login / login-pin removed — the shuffled keypad
// auto-submits via pinAutoSubmit() above.

// Touch-friendly WiFi password entry. Mirrors firstboot.js's askWifiPassword:
// an in-page modal (native prompt() is blocked under Chromium --kiosk) whose
// input carries data-osk so osk.js pops the on-screen keyboard on focus.
// Resolves to the password string, or null if the operator cancels.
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

async function loadNetwork() {
  const list = document.getElementById('net-list');
  list.innerHTML = 'Scanning…';
  let r;
  try {
    r = await api('/admin/network/status').then((r) => r.json());
  } catch (e) {
    list.innerHTML = '<div class="meta">Could not load network status.</div>';
    return;
  }
  const s = r.status || {};
  document.getElementById('net-status').textContent =
    `Ethernet: ${s.ethernet || '—'}   WiFi: ${s.wifi || '—'}   IP: ${s.ip || '—'}`;
  renderSaved(Array.isArray(r.saved) ? r.saved : []);
  list.innerHTML = '';
  const nets = Array.isArray(r.networks) ? r.networks : [];
  if (nets.length === 0) {
    // Two real failure modes: WiFi radio is off, or wpa_supplicant /
    // NetworkManager has no scan results yet. The Scan button retries
    // and `nmcli radio wifi on` is the manual fix the operator can
    // follow up with via Console if needed.
    list.innerHTML = '<div class="meta">No WiFi networks visible. ' +
                     'Tap Scan to retry, or use Join hidden network ' +
                     'below if the SSID isn\'t broadcast.</div>';
    return;
  }
  for (const n of nets) {
    const row = document.createElement('div');
    row.className = 'wifi-row';
    row.innerHTML = `
      <div><div class="ssid"></div><div class="meta"></div></div>
      <button class="secondary">Connect</button>
    `;
    row.querySelector('.ssid').textContent = n.ssid;
    row.querySelector('.meta').textContent =
      `${n.signal}% · ${n.security || 'open'}${n.in_use ? ' · connected' : ''}`;
    row.querySelector('button').addEventListener('click', async () => {
      // Secured network: ask via the in-page modal (native prompt() is blocked
      // by Chromium --kiosk, and only the modal's input gets the on-screen
      // keyboard via data-osk). Open networks connect with no password.
      let password = '';
      if (n.security) {
        password = await askWifiPassword(n);
        if (password === null) return;   // operator cancelled
      }
      const resp = await api('/admin/network/connect', {
        method: 'POST',
        body: JSON.stringify({ ssid: n.ssid, password }),
      }).then((r) => r.json());
      toast(resp.message || (resp.ok ? 'Connected' : 'Failed'), resp.ok ? 'success' : 'error');
      if (resp.ok) loadNetwork();
    });
    list.appendChild(row);
  }
}

async function connectHiddenNetwork() {
  const ssid = document.getElementById('hidden-ssid').value.trim();
  const password = document.getElementById('hidden-pass').value;
  if (!ssid) {
    toast('Enter an SSID first.', 'error');
    return;
  }
  const resp = await api('/admin/network/connect', {
    method: 'POST',
    body: JSON.stringify({ ssid, password }),
  }).then((r) => r.json());
  toast(resp.message || (resp.ok ? 'Connected' : 'Failed'), resp.ok ? 'success' : 'error');
  if (resp.ok) {
    document.getElementById('hidden-ssid').value = '';
    document.getElementById('hidden-pass').value = '';
    loadNetwork();
  }
}

// Saved networks the kiosk remembers + auto-joins. Each has a Forget button that
// deletes the NetworkManager profile (POST /admin/network/forget). A two-tap
// confirm guards the destructive delete — native confirm() is blocked under
// Chromium --kiosk, so the first tap arms (inline styles, no dependency on a
// CSS class) and a second tap within 4s forgets.
function renderSaved(saved) {
  const box = document.getElementById('saved-list');
  if (!box) return;
  box.innerHTML = '';
  if (!saved.length) {
    box.innerHTML = '<div class="meta">None saved.</div>';
    return;
  }
  for (const name of saved) {
    const row = document.createElement('div');
    row.className = 'wifi-row';
    row.innerHTML = '<div><div class="ssid"></div></div><button class="secondary">Forget</button>';
    row.querySelector('.ssid').textContent = name;
    const btn = row.querySelector('button');
    let armed = false;
    let timer = null;
    function disarm() {
      armed = false;
      btn.textContent = 'Forget';
      btn.style.background = '';
      btn.style.color = '';
    }
    btn.addEventListener('click', async () => {
      if (!armed) {
        armed = true;
        btn.textContent = 'Tap to confirm';
        btn.style.background = '#7f1d1d';
        btn.style.color = '#fff';
        timer = setTimeout(disarm, 4000);
        return;
      }
      clearTimeout(timer);
      btn.disabled = true;
      const resp = await api('/admin/network/forget', {
        method: 'POST',
        body: JSON.stringify({ ssid: name }),
      }).then((r) => r.json());
      toast(resp.message || (resp.ok ? 'Forgotten' : 'Failed'), resp.ok ? 'success' : 'error');
      loadNetwork();
    });
    box.appendChild(row);
  }
}

async function loadDisplay() {
  const sel = document.getElementById('disp-output');
  sel.innerHTML = '';
  const r = await api('/admin/display/outputs').then((r) => r.json());
  for (const o of r.outputs) {
    const opt = document.createElement('option');
    opt.value = o.name;
    opt.textContent = `${o.name} (${o.current_mode}, ${o.transform})`;
    sel.appendChild(opt);
  }
}

// Auto-revert countdown state — only one display change can be pending at a
// time. Cleared on confirm, manual revert, or successful timer expiry.
let _dispRevertTimer = null;
let _dispRevertSecondsLeft = 0;

function _dispRevertHide() {
  if (_dispRevertTimer) {
    clearInterval(_dispRevertTimer);
    _dispRevertTimer = null;
  }
  const banner = document.getElementById('disp-revert-banner');
  if (banner) banner.style.display = 'none';
  // Re-enable the Apply button so the next change is possible.
  const apply = document.getElementById('btn-disp-apply');
  if (apply) apply.disabled = false;
}

function _dispRevertShow(seconds) {
  const banner = document.getElementById('disp-revert-banner');
  const countdownEl = document.getElementById('disp-revert-countdown');
  if (!banner || !countdownEl) return;
  _dispRevertSecondsLeft = seconds;
  countdownEl.textContent = String(seconds);
  banner.style.display = 'block';
  // Disable Apply while the countdown is running — operator must
  // confirm or revert before changing again.
  const apply = document.getElementById('btn-disp-apply');
  if (apply) apply.disabled = true;
  if (_dispRevertTimer) clearInterval(_dispRevertTimer);
  _dispRevertTimer = setInterval(() => {
    _dispRevertSecondsLeft -= 1;
    countdownEl.textContent = String(Math.max(0, _dispRevertSecondsLeft));
    if (_dispRevertSecondsLeft <= 0) {
      // Server-side timer also fires; we just clean up the UI.
      _dispRevertHide();
      toast('Display changes reverted — no confirmation received.', 'error');
      loadDisplay();  // refresh the dropdowns to reflect reverted state
    }
  }, 1000);
}

async function applyDisplay() {
  const body = {
    output: document.getElementById('disp-output').value,
    transform: document.getElementById('disp-rotation').value || null,
    brightness: parseInt(document.getElementById('disp-brightness').value, 10) || null,
  };
  if (!body.transform) delete body.transform;
  if (!body.brightness) delete body.brightness;
  const r = await api('/admin/display/apply', {
    method: 'POST',
    body: JSON.stringify(body),
  }).then((r) => r.json());
  if (!r.ok) {
    toast(r.messages ? r.messages.join('; ') : 'Failed.', 'error');
    return;
  }
  // If the change is one the server will auto-revert (rotation / mode),
  // show the countdown banner. Brightness alone has no revert.
  if (r.revert_in_seconds && r.revert_in_seconds > 0) {
    _dispRevertShow(r.revert_in_seconds);
    toast('Display changed. Confirm within ' + r.revert_in_seconds + 's or it reverts.', 'success');
  } else {
    toast(r.messages ? r.messages.join('; ') : 'Applied.', 'success');
  }
}

async function confirmDisplay() {
  try { await api('/admin/display/confirm', { method: 'POST' }); } catch (e) {}
  _dispRevertHide();
  toast('Display changes kept.', 'success');
}

async function revertDisplayNow() {
  try { await api('/admin/display/revert-now', { method: 'POST' }); } catch (e) {}
  _dispRevertHide();
  toast('Reverted to previous display settings.', 'success');
  loadDisplay();
}

async function loadKiosk() {
  const r = await api('/admin/kiosk/state').then((r) => r.json());
  document.getElementById('k-slug').textContent = r.slug || '—';
  document.getElementById('k-url').textContent = r.url || '—';
  document.getElementById('k-device').textContent = r.device_id || '—';
  document.getElementById('k-version').textContent = r.version || '—';
}

async function restartKiosk() {
  const r = await api('/admin/kiosk/restart', { method: 'POST' }).then((r) => r.json());
  toast(r.message, r.ok ? 'success' : 'error');
}

async function returnToKiosk() {
  // Send the request without waiting on the response — the server will
  // close this Chromium process as part of the call, which kills the
  // socket before a response can come back. fetch().catch() swallows the
  // resulting network error so we don't show a confusing toast.
  const btn = document.getElementById('btn-return-to-kiosk');
  if (btn) {
    btn.disabled = true;
    btn.textContent = 'Returning to kiosk…';
  }
  try {
    await api('/admin/kiosk/return-to-kiosk', { method: 'POST' });
  } catch (e) {
    // Usually expected: the admin window is being torn down server-side and
    // the socket dies before the response. But a real failure (e.g. the
    // session expired → 401 → back to the PIN screen) leaves this window
    // open — restore the button so the action works after re-login.
    if (btn) {
      btn.disabled = false;
      btn.textContent = '↻ Return to Kiosk Display';
    }
  }
}

// Close ONLY the overlay window, via an endpoint that deliberately skips the
// PIN gate. The slideshow window is left alone (unlike Return to Kiosk,
// which also relaunches it — a recovery action that stays PIN-gated).
async function dismissOverlay() {
  try {
    await api('/admin/kiosk/dismiss-overlay', { method: 'POST' });
  } catch (e) {
    // Expected: this Chromium process is killed server-side mid-response.
  }
}

// Generic single-field text prompt via the in-page #text-modal (native prompt()
// is blocked under Chromium --kiosk). The input's data-osk mode is set per call
// so osk.js pops the right on-screen keyboard. Resolves the trimmed value, or
// null on cancel. opts.validate(v) returns an error string (block) or null (ok).
function askText(opts) {
  return new Promise((resolve) => {
    const modal = document.getElementById('text-modal');
    const titleEl = document.getElementById('text-modal-title');
    const labelEl = document.getElementById('text-modal-label');
    const input = document.getElementById('text-modal-input');
    const hint = document.getElementById('text-modal-hint');
    const btnOk = document.getElementById('btn-text-ok');
    const btnCancel = document.getElementById('btn-text-cancel');

    titleEl.textContent = opts.title || 'Edit';
    labelEl.textContent = opts.label || '';
    input.type = opts.type || 'text';
    input.value = opts.value || '';
    input.placeholder = opts.placeholder || '';
    input.maxLength = opts.maxLength || 128;
    if (opts.inputmode) input.setAttribute('inputmode', opts.inputmode);
    else input.removeAttribute('inputmode');
    input.dataset.osk = opts.oskMode || 'qwerty';
    hint.textContent = '';
    modal.style.display = 'flex';
    // Defer focus so the OSK observer has a chance to (re)read data-osk.
    setTimeout(() => { input.focus(); }, 30);

    function cleanup() {
      modal.style.display = 'none';
      btnOk.removeEventListener('click', onOk);
      btnCancel.removeEventListener('click', onCancel);
      input.removeEventListener('keydown', onKey);
    }
    function onOk() {
      const v = input.value.trim();
      const err = opts.validate ? opts.validate(v) : (v ? null : 'Required.');
      if (err) { hint.textContent = err; return; }
      cleanup();
      resolve(v);
    }
    function onCancel() { cleanup(); resolve(null); }
    function onKey(e) {
      if (e.key === 'Enter') { e.preventDefault(); onOk(); }
      else if (e.key === 'Escape') { e.preventDefault(); onCancel(); }
    }

    btnOk.addEventListener('click', onOk);
    btnCancel.addEventListener('click', onCancel);
    input.addEventListener('keydown', onKey);
  });
}

async function changeSlug() {
  const slug = await askText({
    title: 'Change school slug',
    label: 'New school slug',
    placeholder: 'e.g. northeast-nodaway',
    oskMode: 'qwerty',
    maxLength: 64,
  });
  if (!slug) return;
  const r = await api('/admin/kiosk/slug', {
    method: 'POST',
    body: JSON.stringify({ slug }),
  });
  if (r.ok) {
    toast('Slug updated. Restart the kiosk to apply.');
    loadKiosk();
  } else {
    const d = await r.json().catch(() => ({}));
    toast(`Failed: ${d.detail || r.status}`, 'error');
  }
}

async function rebootSystem() {
  if (!confirm('Reboot this kiosk now?')) return;
  await api('/admin/system/reboot', { method: 'POST' });
}

async function shutdownSystem() {
  if (!confirm('Shut down this kiosk?')) return;
  await api('/admin/system/shutdown', { method: 'POST' });
}

async function loadLogs() {
  const r = await api('/admin/system/logs?lines=200');
  document.getElementById('logs-output').textContent = await r.text();
}

async function changePin() {
  const newPin = await askText({
    title: 'Change admin PIN',
    label: 'New 6-digit PIN',
    placeholder: '6 digits',
    oskMode: 'alphanum',     // digits are the top row of this layout
    inputmode: 'numeric',
    maxLength: 6,
    validate: (v) => (/^\d{6}$/.test(v) ? null : 'Enter exactly 6 digits.'),
  });
  if (!newPin) return;
  const r = await api('/admin/system/change-pin', {
    method: 'POST',
    body: JSON.stringify({ new_pin: newPin }),
  });
  if (r.ok) toast('PIN updated.');
  else toast('PIN change failed.', 'error');
}

async function factoryReset() {
  if (!confirm('Factory reset will erase the school slug, PIN, and device ID. Continue?')) return;
  if (!confirm('Really? This kiosk will return to the first-boot wizard.')) return;
  await api('/admin/system/factory-reset', { method: 'POST' });
}

// ── Software updates ────────────────────────────────────────────────────────
//
let _updatePollTimer = null;
const updateLabels = {
  held: 'No release authorized for this kiosk',
  retry: 'Preparation stopped · previous application retained',
  staged: 'Downloaded and verified · awaiting approval',
  downloading: 'Verifying package', checking: 'Checking readiness',
  deferred: 'Waiting for safe maintenance conditions',
  installed: 'Application active', rolled_back: 'Previous version restored',
  quarantined: 'Failed package blocked', failed: 'Update failed',
  recovery_pending: 'Recovery pending · operator review needed',
};

async function checkForUpdates() {
  const btn = document.getElementById('btn-sys-update');
  btn.disabled = true;
  try {
    const r = await api('/admin/system/check-updates', {method: 'POST'});
    if (!r.ok || !(await r.json()).ok) throw new Error();
    clearTimeout(_updatePollTimer);
    _updatePollTimer = setTimeout(pollUpdateStatus, 1200);
  } catch {
    btn.disabled = false;
    toast('Could not start the update check.', 'error');
  }
}

async function pollUpdateStatus() {
  clearTimeout(_updatePollTimer);
  const btn = document.getElementById('btn-sys-update');
  const label = document.getElementById('update-state');
  try {
    const r = await api('/admin/system/update-status?lines=20');
    if (!r.ok) throw new Error();
    const body = await r.json();
    const update = body.rollout || {};
    const busy = ['active', 'activating', 'deactivating'].includes(body.state);
    label.textContent = updateLabels[update.phase] || 'Status unavailable';
    const short = value => (value || '—').slice(0, 12);
    document.getElementById('update-versions').textContent =
      'Application ' + short(update.installed) + ' · Target ' + short(update.target);
    const out = document.getElementById('update-output');
    out.style.display = body.state === 'failed' ? 'block' : 'none';
    out.textContent = body.log || '';
    btn.disabled = busy;
    if (busy) _updatePollTimer = setTimeout(pollUpdateStatus, 2000);
  } catch {
    label.textContent = 'Status unavailable · reopen settings to check again';
    btn.disabled = false;
  }
}

document.querySelectorAll('.tabs button').forEach((b) =>
  b.addEventListener('click', () => setTab(b.dataset.tab))
);
document.getElementById('btn-disp-apply').addEventListener('click', applyDisplay);
{
  const _bc = document.getElementById('btn-disp-confirm');
  if (_bc) _bc.addEventListener('click', confirmDisplay);
  const _br = document.getElementById('btn-disp-revert');
  if (_br) _br.addEventListener('click', revertDisplayNow);
}
document.getElementById('btn-kiosk-restart').addEventListener('click', restartKiosk);
document.getElementById('btn-return-to-kiosk').addEventListener('click', returnToKiosk);
// Top-bar ✕ close button — close the overlay window, available from
// every tab and even from the PIN screen (so a staff member who opened
// the overlay by accident can dismiss it without entering the PIN).
const btnCloseOverlay = document.getElementById('btn-close-overlay');
if (btnCloseOverlay) btnCloseOverlay.addEventListener('click', dismissOverlay);
document.getElementById('btn-kiosk-slug').addEventListener('click', changeSlug);
document.getElementById('btn-sys-reboot').addEventListener('click', rebootSystem);
document.getElementById('btn-sys-shutdown').addEventListener('click', shutdownSystem);
document.getElementById('btn-sys-logs').addEventListener('click', loadLogs);
document.getElementById('btn-sys-pin').addEventListener('click', changePin);
document.getElementById('btn-sys-reset').addEventListener('click', factoryReset);
document.getElementById('btn-sys-update').addEventListener('click', checkForUpdates);


// ── Console tab (allow-listed diagnostic runner) ────────────────────────────

async function consoleLoad() {
  const buttons = document.getElementById('console-buttons');
  const meta = document.getElementById('console-meta');
  buttons.innerHTML = '<span style="color:var(--bb-muted);font-size:0.85em;">Loading…</span>';
  try {
    const r = await api('/admin/system/diagnostics');
    const data = await r.json();
    const list = data.diagnostics || [];
    meta.textContent = list.length
      ? `${list.length} command${list.length === 1 ? '' : 's'} available`
      : 'No commands cached — tap Refresh to pull from BlueBird.';
    buttons.innerHTML = '';
    for (const d of list) {
      const btn = document.createElement('button');
      btn.className = 'secondary';
      btn.style.textAlign = 'left';
      btn.style.whiteSpace = 'normal';
      btn.innerHTML = `
        <div style="font-weight:600;">${escapeHTML(d.label)}</div>
        ${d.description ? `<div style="font-size:0.78em;color:var(--bb-muted);margin-top:2px;">${escapeHTML(d.description)}</div>` : ''}
      `;
      btn.addEventListener('click', () => consoleRun(d.id, btn));
      buttons.appendChild(btn);
    }
    if (!list.length) {
      const btn = document.createElement('button');
      btn.className = 'secondary';
      btn.textContent = 'Refresh from server';
      btn.addEventListener('click', consoleRefresh);
      buttons.appendChild(btn);
    }
  } catch (e) {
    meta.textContent = 'Load failed.';
    buttons.innerHTML = '';
  }
}

async function consoleRefresh() {
  const meta = document.getElementById('console-meta');
  meta.textContent = 'Refreshing…';
  try {
    const r = await api('/admin/system/diagnostics/refresh', { method: 'POST' });
    const data = await r.json();
    if (!data.ok) toast('Refresh failed — using cached list.', 'error');
  } catch (e) { /* fall through to load */ }
  consoleLoad();
}

async function consoleRun(diagId, btn) {
  const resBox = document.getElementById('console-result');
  const lbl = document.getElementById('console-result-label');
  const cmd = document.getElementById('console-result-cmd');
  const exit = document.getElementById('console-result-exit');
  const out = document.getElementById('console-result-output');
  resBox.style.display = 'block';
  lbl.textContent = 'Running…';
  exit.textContent = '';
  cmd.textContent = '';
  out.textContent = '';
  if (btn) btn.disabled = true;
  try {
    const r = await api('/admin/system/diagnostics/run', {
      method: 'POST',
      body: JSON.stringify({ diag_id: diagId }),
    });
    const d = await r.json();
    lbl.textContent = d.label || 'Result';
    cmd.textContent = '$ ' + (d.cmd || '');
    if (d.error) {
      exit.textContent = `error: ${d.error}`;
      exit.style.color = '#F87171';
      out.textContent = d.stderr || '';
    } else {
      const code = d.exit_code != null ? d.exit_code : '?';
      exit.textContent = `exit ${code}${d.timed_out ? ' · timed out' : ''}`;
      exit.style.color = code === 0 ? '' : '#FBBF24';
      const stdout = d.stdout || '';
      const stderr = d.stderr || '';
      out.textContent = stderr ? `${stdout}\n\n--- stderr ---\n${stderr}` : stdout || '(no output)';
    }
  } catch (e) {
    lbl.textContent = 'Error';
    exit.textContent = String(e);
    exit.style.color = '#F87171';
  } finally {
    if (btn) btn.disabled = false;
  }
}

function escapeHTML(s) {
  return String(s ?? '').replace(/[&<>"']/g, c =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

document.getElementById('btn-console-refresh').addEventListener('click', consoleRefresh);
document.getElementById('btn-net-scan').addEventListener('click', loadNetwork);
document.getElementById('btn-hidden-connect').addEventListener('click', connectHiddenNetwork);

// Set the default tab WITHOUT calling its loader yet — we don't know if
// we have a session token until we check the ?preauth= URL param below.
function _setTabNoLoad(name) {
  document.querySelectorAll('.tabs button').forEach((b) =>
    b.classList.toggle('active', b.dataset.tab === name)
  );
  document.querySelectorAll('.pane').forEach((p) =>
    p.classList.toggle('active', p.dataset.tab === name)
  );
}
_setTabNoLoad('network');

// If we were opened with ?preauth=<token>, skip the PIN screen. This is
// the path the cloud BlueBird admin uses — the operator already
// authenticated upstream and asking for the device PIN here is a third
// auth hop. We strip the token from the URL bar immediately so it isn't
// visible to anyone glancing at the window.
const _preauth = new URLSearchParams(window.location.search).get('preauth');
if (_preauth) {
  sessionToken = _preauth;
  try {
    history.replaceState({}, '', window.location.pathname);
  } catch (e) { /* ignore — pageshow flow doesn't always allow replaceState */ }
  showPanels();  // calls loadNetwork() with the token in place
} else {
  showLogin();
}


// USB setup uses only the local, PIN-authenticated admin session.
const usb = id => document.getElementById('usb-' + id);
function usbValidate() {
  const testOnly = usb('stock').value === '30327';
  usb('save').disabled = testOnly;
  usb('auto').disabled = testOnly;
  usb('test').disabled = !(usb('printer').value && usb('stock').value);
}
async function usbPanel(action) {
  const test = action === 'test';
  const opts = action === 'refresh' ? {} : {
    method: 'POST',
    body: JSON.stringify({queue: usb('printer').value, stock: usb('stock').value,
                          automatic: usb('auto').checked})
  };
  const controls = ['printer', 'stock', 'test', 'save', 'refresh', 'auto'];
  controls.forEach(id => { usb(id).disabled = true; });
  usb('status').textContent = test ? 'Waiting for the printer…' : 'Checking printer…';
  try {
    const response = await api('/admin/printer' + (test ? '/test' : ''), opts);
    const data = await response.json();
    if (!response.ok) {
      usb('status').textContent = typeof data.detail === 'string' ? data.detail : 'Check printer settings.';
      return;
    }
    if (test) {
      usb('status').textContent = 'Print service completed job ' + data.job + '. Check the printed label.';
      return;
    }
    const printer = usb('printer');
    printer.replaceChildren(new Option('Select a USB printer', ''));
    data.devices.forEach(d => printer.add(new Option(d.name + ' · ' + d.queue.slice(-4), d.queue)));
    printer.value = data.queue || (data.devices.length === 1 ? data.devices[0].queue : '');
    const stock = usb('stock');
    stock.replaceChildren(new Option('Select your label roll', ''));
    Object.entries(data.media).forEach(([code, name]) => stock.add(new Option(code + ' · ' + name, code)));
    stock.value = data.stock;
    usb('auto').checked = data.automatic;
    usb('mode').textContent = 'Automatic printing · ' + (data.automatic ? 'On in Visitor mode' : 'Off');
    usb('last').textContent = data.last || '';
    usb('status').textContent = (action === 'save' ? 'Settings saved. ' : '') + data.message;
  } catch {
    usb('status').textContent = test ? 'Status unknown. Check for a badge before retrying.' : 'Printer settings unavailable.';
  } finally {
    controls.forEach(id => { usb(id).disabled = false; });
    usbValidate();
  }
}
['printer','stock'].forEach(id => usb(id).addEventListener('change', usbValidate));
['refresh','test','save'].forEach(id => usb(id).addEventListener('click', () => usbPanel(id)));
