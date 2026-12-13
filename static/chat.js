(() => {
  const tab = document.querySelector('[data-chat-state]');
  if (!tab) return;
  const panel = document.querySelector('[data-chat-panel]');
  const log = panel?.querySelector('[data-chat-log]');
  const status = panel?.querySelector('[data-chat-status]');
  const form = panel?.querySelector('form');
  const badge = tab.querySelector('[data-chat-count]');
  const open = () => panel && !document.hidden;
  let cursor = log?.lastElementChild?.dataset.id || 'latest';
  let source;
  let syncing = false;
  let pending = false;
  let marked = 0;

  function append(message) {
    const row = document.createElement('article');
    const author = document.createElement('strong');
    const time = document.createElement('time');
    const content = document.createElement('p');
    author.textContent = message.author;
    time.textContent = new Date(message.time).toISOString().slice(0, 16).replace('T', ' ') + ' UTC';
    content.textContent = message.content;
    content.style.whiteSpace = 'pre-wrap';
    if (message.author === panel.dataset.operator) row.classList.add('self');
    row.append(author, content, time);
    log.append(row);
    cursor = message.id;
  }

  async function sync() {
    if (document.hidden) return;
    if (syncing) { pending = true; return; }
    syncing = true;
    try {
      const url = new URL(tab.dataset.chatState, location.href);
      if (open()) url.searchParams.set('after', cursor);
      const response = await fetch(url);
      if (!response.ok) throw new Error();
      const state = await response.json();
      badge.textContent = state.total ? String(state.total) : '';
      badge.title = state.total + ' mensajes sin leer';
      document.querySelectorAll('[data-room-count]').forEach(node => {
        node.textContent = state.counts[node.dataset.roomCount] || '';
      });
      if (state.mqtt && !source && window.EventSource) {
        source = new EventSource(tab.dataset.chatEvents);
        source.onmessage = sync;
      }
      if (open() && state.messages) {
        const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
        for (const message of state.messages) append(message);
        if (atEnd) log.scrollTop = log.scrollHeight;
        if (cursor === 'latest') cursor = 0;
        status.textContent = log.childElementCount ? '' : 'Todavía no hay mensajes.';
        if (state.more) pending = true;
        else if (Number(cursor) > marked && state.unread) {
          const body = new FormData();
          body.set('last', cursor);
          body.set('csrfmiddlewaretoken', form.elements.csrfmiddlewaretoken.value);
          const ack = await fetch(tab.dataset.chatRead, {method: 'POST', body});
          if (ack.ok) { marked = Number(cursor); pending = true; }
        }
      }
    } catch {
      if (status) status.textContent = 'Reconectando con el chat…';
    } finally {
      syncing = false;
      if (pending) { pending = false; sync(); }
    }
  }

  form?.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('button');
    if (button.disabled) return;
    button.disabled = true;
    try {
      const result = await fetch(form.action, {
        method: 'POST', body: new FormData(form), headers: {Accept: 'application/json'}
      });
      if (result.status !== 201) throw new Error();
      form.elements.content.value = '';
      await sync();
    } catch {
      status.textContent = 'No se pudo confirmar el envío. Comprueba el historial antes de reintentar.';
    } finally { button.disabled = false; }
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) { source?.close(); source = null; }
    else sync();
  });
  if (log) log.scrollTop = log.scrollHeight;
  window.addEventListener('online', sync);
  window.setInterval(sync, 10000);
  sync();
})();
