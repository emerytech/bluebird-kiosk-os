// Kiosk-only recovery view. Never execute or insert cloud markup.
(() => {
  const stage = document.querySelector('main');
  const modal = document.getElementById('lw-incident-modal');
  const base = location.pathname;
  let board = {}, pageIndex = 0, started = 0, ticks = [];

  function image(id) {
    const src = board.assets[id] || '';
    return /^data:image\/(png|jpeg|webp);base64,[a-zA-Z0-9+/]+=*$/.test(src) ? src : '';
  }

  function showPage() {
    stage.replaceChildren();
    ticks = [];
    started = performance.now();
    const page = board.pages?.[pageIndex];
    stage.style.backgroundColor = board.night ? '#000' : page?.color || '#091932';
    stage.style.backgroundImage = page?.background ? 'url("' + image(page.background) + '")' : 'none';
    if (!page) {
      if (!board.night) stage.textContent = 'Beacon Board · Waiting for content';
      return;
    }
    for (const item of page.items) {
      const zone = document.createElement('section');
      const [left, top, width, height] = item.rect.map(n => (n * 100) + '%');
      Object.assign(zone.style, {left, top, width, height, zIndex: item.z});
      stage.append(zone);
      if (item.kind === 'announcement') {
        for (const [tag, value] of [['h1', item.title], ['p', item.text]]) {
          if (!value) continue;
          const node = document.createElement(tag);
          node.textContent = value;
          zone.append(node);
        }
        for (let size = 3; size > 0.7 && zone.scrollHeight > zone.clientHeight; size -= 0.2)
          zone.style.fontSize = size + 'vw';
      } else if (item.kind === 'clock') {
        const fmt = new Intl.DateTimeFormat([], {hour:'numeric', minute:'2-digit', timeZone:board.timezone || undefined});
        ticks.push(() => { zone.textContent = fmt.format(new Date()); });
      } else if (item.images?.length) {
        const photo = document.createElement('img');
        zone.append(photo);
        let last;
        ticks.push(elapsed => {
          const id = item.images[Math.floor(elapsed / item.seconds) % item.images.length];
          if (last !== id) photo.src = image(id);
          last = id;
        });
      }
    }
    ticks.forEach(tick => tick(0));
  }

  setInterval(() => {
    const elapsed = (performance.now() - started) / 1000;
    if (board.pages?.length > 1 && elapsed >= board.pages[pageIndex].seconds) {
      pageIndex = (pageIndex + 1) % board.pages.length;
      showPage();
    } else ticks.forEach(tick => tick(elapsed));
  }, 1000);

  async function refresh() {
    try {
      const r = await fetch(base + '/snapshot?version=' + (board.version || ''), {cache:'no-store'});
      if (r.ok) {
        const next = await r.json();
        if (!next.unchanged) {
          board = next;
          pageIndex = 0;
          showPage();
        }
      }
    } finally { setTimeout(refresh, 3000); }
  }

  async function reconnect() {
    try {
      if (modal.classList.contains('lw-inc-on')) return;
      const r = await fetch(base + '/reconnect', {cache:'no-store', headers:{'X-BlueBird-Display':'1'}});
      const target = r.ok && (await r.json()).target;
      if (target && !modal.classList.contains('lw-inc-on')) location.replace(target);
    } finally { setTimeout(reconnect, 5000); }
  }
  refresh();
  reconnect();
})();
