(() => {
  const box = document.querySelector('#log-results');
  if (!box) return;
  const notice = document.querySelector('#log-notice');
  const auto = document.querySelector('#log-auto');
  const menu = document.querySelector('#columns');
  const key = 'qa.columns.' + document.body.dataset.operator;
  const labels = [...box.querySelectorAll('th')].map(th => th.textContent.replace(/[↑↓]/g,'').trim());
  const hidden = new Set();
  try {
    for (const i of JSON.parse(localStorage.getItem(key) || '[]')) if (i !== 2) hidden.add(i);
  } catch {}
  function columns() {
    for (const row of box.querySelectorAll('tr')) {
      if (row.cells.length === labels.length)
        [...row.cells].forEach((cell,i) => cell.hidden = hidden.has(i));
    }
  }
  labels.forEach((text,i) => {
    const label = document.createElement('label');
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.checked = !hidden.has(i);
    input.disabled = i === 2;
    input.onchange = () => {
      if (input.checked) hidden.delete(i); else hidden.add(i);
      columns();
      try { localStorage.setItem(key,JSON.stringify([...hidden])); } catch {}
    };
    label.append(input,' ',text);
    menu.append(label);
  });
  columns();
  box.addEventListener('click', event => {
    const button = event.target.closest('.row-detail');
    if (!button) return;
    const row = button.closest('tr');
    const open = button.getAttribute('aria-expanded') === 'true';
    button.setAttribute('aria-expanded',String(!open));
    if (open) return row.nextElementSibling.remove();
    const detail = document.createElement('tr');
    const cell = detail.insertCell();
    cell.colSpan = labels.length;
    const list = document.createElement('div');
    list.className = 'contact-info';
    [...row.cells].forEach((item,i) => {
      const field = document.createElement('span');
      field.textContent = labels[i] + ' · ' + item.textContent.trim();
      list.append(field);
    });
    if (row.dataset.grid) {
      const locator = document.createElement('span');
      locator.textContent = 'Locator · ' + row.dataset.grid;
      list.append(locator);
    }
    cell.append(list);
    row.after(detail);
  });
  const url = new URL(location.href);
  url.searchParams.set('log_revision','1');
  function paused() {
    return document.hidden || !auto.checked || box.contains(document.activeElement) ||
      box.querySelector('[aria-expanded=true]') || document.querySelector('dialog[open]');
  }
  async function refresh() {
    if (paused()) return;
    const check = await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(10000)});
    if (!check.ok || check.redirected) throw Error();
    const {count,latest} = await check.json();
    if (box.dataset.revision === count+'-'+(latest || 0)) { notice.textContent=''; return; }
    const response = await fetch(location.href,{cache:'no-store',signal:AbortSignal.timeout(20000)});
    if (!response.ok || response.redirected) throw Error();
    const doc = new DOMParser().parseFromString(await response.text(),'text/html');
    const next = doc.querySelector('#log-results');
    if (!next) throw Error();
    if (paused()) return;
    const scroll = box.querySelector('.qso-scroll');
    const {scrollLeft,scrollTop} = scroll;
    const anchor = [...scroll.querySelectorAll('[data-row]')].find(row =>
      row.getBoundingClientRect().top >= Math.max(0,scroll.getBoundingClientRect().top));
    const top = anchor?.getBoundingClientRect().top;
    box.replaceChildren(...next.childNodes);
    box.dataset.revision = next.dataset.revision;
    columns();
    const table = box.querySelector('.qso-scroll');
    table.scrollLeft = scrollLeft;
    table.scrollTop = scrollTop;
    const match = anchor && table.querySelector('[data-row="'+anchor.dataset.row+'"]');
    if (match && (scrollTop || table.getBoundingClientRect().top < 0))
      table.scrollTop += match.getBoundingClientRect().top - top;
    notice.textContent = '✓ ' + new Date().toLocaleTimeString();
  }
  async function tick() {
    try { await refresh(); }
    catch { notice.textContent = notice.dataset.error; }
    finally { setTimeout(tick,15000); }
  }
  setTimeout(tick,15000);
})();
