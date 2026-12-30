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
    for (const element of document.querySelectorAll('.station, main, .mobile-dock, footer')) {
      element.inert = narrow.matches && open;
    }
    if (narrow.matches && open) rail.querySelector('a').focus();
    if (narrow.matches && !open) trigger?.focus();
  }
  const preference = root.dataset?.collapsed || '0';
  const railKey = 'qa-rail-' + root.dataset?.operator;
  function initial() {
    let compact = preference === '1';
    try {
      if (location.hash === '#appearance') sessionStorage.removeItem(railKey);
      const saved = sessionStorage.getItem(railKey);
      if (saved?.startsWith(preference + ':')) compact = saved.endsWith('1');
    } catch {}
    display(!narrow.matches && !compact);
  }
  toggles.forEach(t => t.onclick = () => {
    trigger = t;
    display(t.getAttribute('aria-expanded') !== 'true');
    if (!narrow.matches) {
      try { sessionStorage.setItem(railKey, preference + ':' + (root.classList.contains('compact') ? '1' : '0')); } catch {}
    }
  });
  shade.onclick = () => display(false);
  rail.querySelector('[data-close-rail]').onclick = () => display(false);
  const account = document.querySelector('.account-menu');
  function closeOutside(event) {
    if (account?.open && !account.contains(event.target)) account.open = false;
  }
  document.addEventListener('click', closeOutside);
  document.addEventListener('focusin', closeOutside);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && account?.open) {
      account.open = false;
      account.querySelector('summary').focus();
    }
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
  const panel = document.getElementById('dx-cluster');
  const frequency = panel?.querySelector('input[name="frequency"]');
  if (frequency && !frequency.value) {
    let manual = false;
    frequency.addEventListener('input', () => { manual = true; });
    const prefill = () => {
      if (manual || !panel.open) return;
      const khz = Number(document.querySelector('#live-matrix [data-sync-khz]')?.dataset.syncKhz);
      frequency.value = khz > 0 && khz <= 999999.9 ? (Math.round(khz * 10) / 10).toFixed(1) : '';
    };
    panel.addEventListener('toggle', prefill);
    prefill();
  }
  document.querySelector('[data-open-dx]')?.addEventListener('click', () => {
    document.getElementById('dx-cluster').open = true;
  });
})();

// Keep all settings in one form so changing panels never discards edits.
(() => {
  const form = document.querySelector('.management-form');
  const nav = document.querySelector('.award-nav');
  if (!form || !nav) return;
  const fields = [...form.querySelectorAll('[data-field]')];
  const access = ['managers', 'members', 'is_restricted'];
  const plan = form.querySelector('#band-plan');
  const preview = document.querySelector('.award-image-preview');
  const links = [...nav.querySelectorAll('a')].slice(0, 3);
  const keys = ['general', 'operators', 'bands'];
  const sectionFor = field => access.includes(field.dataset.field) ? 'operators' : 'general';
  function show(key) {
    fields.forEach(field => { field.hidden = sectionFor(field) !== key; });
    plan.hidden = key !== 'bands';
    if (preview) preview.hidden = key !== 'general';
    links.forEach((link, index) => {
      link.classList.toggle('active', keys[index] === key);
      if (keys[index] === key) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
  }
  links.forEach((link, index) => link.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    history.replaceState(null, '', '#' + keys[index]);
    show(keys[index]);
  }));
  form.addEventListener('invalid', event => {
    const field = event.target.closest('[data-field]');
    if (field && field.hidden && !form.querySelector('[data-field]:not([hidden]) :invalid')) {
      show(sectionFor(field));
    }
  }, true);
  form.addEventListener('submit', () => {
    const current = links.findIndex(link => link.classList.contains('active'));
    form.action = links[0].href.split('#')[0] + '#' + keys[current];
  });
  const invalid = form.querySelector('.errorlist')?.closest('[data-field]');
  const hash = location.hash.slice(1);
  show(invalid ? sectionFor(invalid) : keys.includes(hash) ? hash : 'general');
})();

document.querySelector('[data-change-language]')?.addEventListener('change', event => {
  event.target.form.requestSubmit();
});
document.querySelector('[data-find-user]')?.addEventListener('input', event => {
  const filter = event.target.value.trim().toLocaleLowerCase();
  for (const row of document.querySelectorAll('#operators-list tbody tr')) {
    row.hidden = ![row.cells[0], row.cells[1]].some(cell =>
      cell.textContent.toLocaleLowerCase().includes(filter));
  }
});

for (const input of document.querySelectorAll('[data-filter-options]')) {
  const choices = input.parentElement.querySelectorAll('.operator-choices > div');
  if (choices.length < 2) continue;
  input.hidden = false;
  input.addEventListener('input', () => {
    const term = input.value.trim().toLocaleLowerCase();
    for (const choice of choices) choice.hidden = !choice.textContent.toLocaleLowerCase().includes(term);
  });
}

(() => {
  const settings = document.querySelector('.preferences');
  if (!settings) return;
  const panels = [...settings.querySelectorAll('section[id]')];
  const links = [...settings.querySelectorAll('.pref-links a')];
  // Use separate panel IDs so fragment navigation never scrolls past the tabs.
  for (const panel of panels) {
    panel.dataset.panel = panel.id;
    panel.id = 'pref-' + panel.id;
  }
  function show(key) {
    const current = panels.find(p => p.dataset.panel === key) || panels[0];
    for (const panel of panels) panel.hidden = panel !== current;
    for (const link of links) {
      const active = link.hash === '#' + current.dataset.panel;
      link.classList.toggle('active', active);
      link.setAttribute('aria-controls', 'pref-' + link.hash.slice(1));
      if (active) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
  }
  const invalid = panels.find(p => p.querySelector('.errorlist'));
  if (invalid) history.replaceState(history.state, '', '#' + invalid.dataset.panel);
  show(location.hash.slice(1));
  window.addEventListener('hashchange', () => show(location.hash.slice(1)));
})();
