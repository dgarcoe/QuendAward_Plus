(() => {
  const root = document.body;
  const rail = document.querySelector('#rail');
  const shade = document.querySelector('.rail-shade');
  const dock = document.querySelector('.mobile-dock');
  const narrow = matchMedia('(max-width: 1050px)');
  const toggles = document.querySelectorAll('.rail-toggle');
  let trigger;
  for (const link of rail.querySelectorAll('.rail-links a')) {
    if (link.dataset.chatState || link === rail.querySelector('nav a') ||
        link.href.includes('/statistics/') || link.href.includes('/qsos/')) {
      const shortcut = link.cloneNode(true);
      for (const key of Object.keys(shortcut.dataset)) delete shortcut.dataset[key];
      const counter = shortcut.querySelector('[data-chat-count]');
      if (counter) {
        counter.removeAttribute('data-chat-count');
        const badge = link.querySelector('[data-chat-count]');
        new MutationObserver(() => { counter.textContent = badge.textContent; })
          .observe(badge, {childList:true, subtree:true, characterData:true});
      }
      if (link.href.includes('/qsos/')) shortcut.querySelector('span').textContent = 'QSOs';
      dock.insertBefore(shortcut, dock.lastElementChild);
    }
    link.title = link.textContent.trim();
  }
  function display(open) {
    root.classList.toggle('drawer', narrow.matches && open);
    root.classList.toggle('compact', !narrow.matches && !open);
    rail.inert = narrow.matches && !open;
    shade.hidden = !narrow.matches || !open;
    toggles.forEach(t => t.setAttribute('aria-expanded', String(open)));
    if (narrow.matches && open) rail.querySelector('a').focus();
    if (narrow.matches && !open) trigger?.focus();
  }
  function initial() {
    let compact = false;
    try { compact = localStorage.getItem('qa-compact') === '1'; } catch {}
    display(!narrow.matches && !compact);
  }
  toggles.forEach(t => t.onclick = () => {
    trigger = t;
    display(t.getAttribute('aria-expanded') !== 'true');
    if (!narrow.matches) {
      try { localStorage.setItem('qa-compact', root.classList.contains('compact') ? '1' : '0'); } catch {}
    }
  });
  shade.onclick = () => display(false);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !shade.hidden) display(false);
  });
  narrow.addEventListener('change', initial);
  initial();
  function tick() {
    const now = Date.now();
    document.querySelector('#utc-clock').textContent = new Date(now).toISOString().slice(11,19) + ' UTC';
    const timer = document.querySelector('#live-matrix [data-start]');
    if (timer) {
      const seconds = Math.max(0, Math.floor(now/1000) - Number(timer.dataset.start));
      timer.textContent = [Math.floor(seconds/3600), Math.floor(seconds/60)%60, seconds%60]
        .map(n => String(n).padStart(2,'0')).join(':');
    }
  }
  tick();
  setInterval(tick, 1000);
  document.querySelector('[data-open-dx]')?.addEventListener('click', () => {
    document.getElementById('dx-cluster').open = true;
  });
})();
