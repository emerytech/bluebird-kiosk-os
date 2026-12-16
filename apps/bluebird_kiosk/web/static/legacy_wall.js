// Keep a single refresh loop. Never advance the visible layer on a failed load.
const SLIDE_MS = 6000;
const state = {media: [], current: null, due: 0};
const layers = [...document.querySelectorAll('.lw-img')];
const empty = document.getElementById('lw-empty');
const statusLabel = document.getElementById('lw-status');

function source(m) {
  return '/legacy-wall/media/' + m.id + '?v=' + encodeURIComponent(m.version || '') +
    (m.preview ? '&preview=1' : '');
}

function describe(i) {
  const item = state.media[i];
  document.getElementById('lw-caption').textContent = item ? item.caption || item.alt_text || '' : '';
  document.getElementById('lw-count').textContent = item ? (i + 1) + ' of ' + state.media.length : '';
}

async function refresh() {
  const response = await fetch('/legacy-wall/api/media', {cache:'no-store', signal:AbortSignal.timeout(4000)});
  if (!response.ok) throw Error('cache');
  const {media} = await response.json();
  if (!Array.isArray(media)) throw Error('list');
  state.media = media;
  statusLabel.textContent = media.length + ' cached photo' + (media.length === 1 ? '' : 's');
  statusLabel.classList.remove('warn');
  const current = media.findIndex(m => source(m) === state.current);
  // A revoked ID or old revision must never survive a successful refresh.
  for (const layer of layers) {
    if (!media.some(m => source(m) === layer.getAttribute('src'))) {
      layer.classList.remove('is-visible');
      layer.removeAttribute('src');
    }
  }
  describe(current);
  if (current < 0) {
    state.current = null;
    empty.classList.add('is-visible');
  } else if (performance.now() < state.due || media.length === 1) return;
  const incoming = layers.find(layer => !layer.classList.contains('is-visible'));
  // Bound attempts per pass so even a corrupt library keeps polling for changes.
  const start = current < 0 ? 0 : current + 1;
  const offset = state.retry || 0;
  for (let n = 0; n < Math.min(8,media.length); n++) {
    const i = (start + offset + n) % media.length;
    const url = source(media[i]);
    if (url === state.current) continue;
    incoming.src = url;
    try {
      await incoming.decode();
    } catch {
      incoming.removeAttribute('src');
      continue;
    }
    for (const layer of layers) layer.classList.toggle('is-visible', layer === incoming);
    empty.classList.remove('is-visible');
    state.current = url;
    state.due = performance.now() + SLIDE_MS;
    state.retry = 0;
    describe(i);
    return;
  }
  state.retry = media.length ? (offset + 8) % media.length : 0;
}

async function loop() {
  try {
    await refresh();
  } catch {
    // Transient local API failure isn't an authoritative empty inventory.
    statusLabel.textContent = 'Cache unavailable';
    statusLabel.classList.add('warn');
  }
  setTimeout(loop, 2000);
}
loop();
