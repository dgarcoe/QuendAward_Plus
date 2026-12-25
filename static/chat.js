(() => {
  const tab = document.querySelector('[data-chat-state]');
  if (!tab) return;
  const panel = document.querySelector('[data-chat-panel]');
  const log = panel?.querySelector('[data-chat-log]');
  const status = panel?.querySelector('[data-chat-status]');
  const form = panel?.querySelector('form');
  const badge = tab.querySelector('[data-chat-count]');
  let previousTotal, audio;
  if (document.body?.dataset?.sound === '1' && window.AudioContext) {
    const enable = () => {
      try {
        audio ??= new AudioContext();
        if (audio.state === 'suspended') audio.resume().catch(() => {});
      } catch {}
    };
    document.addEventListener('pointerdown', enable);
    document.addEventListener('keydown', enable);
  }
  function notify(total) {
    const increased = total > previousTotal;
    previousTotal = total;
    if (!increased || audio?.state !== 'running') return;
    const oscillator = audio.createOscillator(), gain = audio.createGain();
    oscillator.frequency.value = 740;
    gain.gain.setValueAtTime(0.04, audio.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.0001, audio.currentTime + 0.13);
    oscillator.connect(gain).connect(audio.destination);
    oscillator.start();
    oscillator.stop(audio.currentTime + 0.14);
  }
  const open = () => panel && !document.hidden;
  let cursor = log?.lastElementChild?.dataset.id || 'latest';
  let source;
  let stopped = false;
  let syncing = false;
  let pending = false;
  let marked = 0;

  const preview = panel?.querySelector('[data-quote-preview]');
  const removeForm = panel?.querySelector('[data-remove-form]');
  function clearQuote() {
    form.elements.reply_to.value = '';
    preview.hidden = true;
    preview.querySelector('span').textContent = '';
  }
  preview?.querySelector('button').addEventListener('click', clearQuote);
  log?.addEventListener('click', event => {
    const row = event.target.closest('article[data-id]');
    if (!row) return;
    if (event.target.closest('[data-reply]')) {
      form.elements.reply_to.value = row.dataset.id;
      preview.querySelector('span').textContent = row.querySelector('strong').textContent +
        ' · ' + row.querySelector('p').textContent;
      preview.hidden = false;
      form.elements.content.focus();
    } else if (removeForm && event.target.closest('[data-remove]')) {
      removeForm.elements.message.value = row.dataset.id;
      removeForm.requestSubmit();
    }
  });

  function action(row, name, label) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'chat-action';
    button.dataset[name] = '';
    button.textContent = label;
    row.append(button);
  }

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
    row.dataset.id = message.id;
    if (message.system) row.classList.add('chat-event');
    row.append(author);
    if (message.quote) {
      const quote = document.createElement('blockquote');
      quote.textContent = message.quote.author + ' · ' + message.quote.text;
      row.append(quote);
    }
    row.append(content, time);
    action(row, 'reply', window.qaTranslate('Responder'));
    if (removeForm) action(row, 'remove', window.qaTranslate('Eliminar'));
    log.append(row);
    cursor = message.id;
  }

  async function sync() {
    if (stopped || document.hidden) return;
    if (syncing) { pending = true; return; }
    syncing = true;
    try {
      const url = new URL(tab.dataset.chatState, location.href);
      if (open()) url.searchParams.set('after', cursor);
      const response = await fetch(url, { signal: AbortSignal.timeout?.(10000) });
      if (response.redirected || [401, 403, 404].includes(response.status)) {
        stopped = true;
        source?.close();
        window.clearInterval(timer);
        if (status) status.textContent = window.qaTranslate('La sesión o el acceso ha cambiado. Recarga la página para continuar.');
        return;
      }
      if (!response.ok) throw new Error();
      const state = await response.json();
      if (document.hidden) return;
      notify(state.total);
      badge.textContent = state.total ? String(state.total) : '';
      badge.title = state.total + window.qaTranslate(' mensajes sin leer');
      document.querySelectorAll('[data-room-count]').forEach(node => {
        node.textContent = state.counts[node.dataset.roomCount] || '';
      });
      if (state.mqtt && !source && window.EventSource) {
        source = new EventSource(tab.dataset.chatEvents);
        source.onmessage = sync;
      }
      if (open() && state.messages) {
        if (state.revision !== panel.dataset.revision) {
          panel.dataset.revision = state.revision;
          log.replaceChildren();
          clearQuote();
          cursor = 'latest';
          pending = true;
          return;
        }
        const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
        for (const message of state.messages) append(message);
        if (atEnd) log.scrollTop = log.scrollHeight;
        if (cursor === 'latest') cursor = 0;
        status.textContent = log.childElementCount ? '' : window.qaTranslate('Todavía no hay mensajes.');
        if (state.more) pending = true;
        else if (Number(cursor) > marked && state.unread) {
          const body = new FormData();
          body.set('last', cursor);
          body.set('csrfmiddlewaretoken', form.elements.csrfmiddlewaretoken.value);
          const ack = await fetch(tab.dataset.chatRead, {method: 'POST', body, signal: AbortSignal.timeout?.(10000)});
          if (ack.ok) { marked = Number(cursor); pending = true; }
        }
      }
    } catch {
      if (status) status.textContent = window.qaTranslate('Reconectando con el chat…');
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
      if (result.status === 404 && form.elements.reply_to.value) {
        clearQuote();
        status.textContent = window.qaTranslate('El mensaje citado ya no está disponible. Tu respuesta sigue en el editor.');
        return;
      }
      if (result.status !== 201) throw new Error();
      clearQuote();
      form.elements.content.value = '';
      await sync();
    } catch {
      status.textContent = window.qaTranslate('No se pudo confirmar el envío. Comprueba el historial antes de reintentar.');
    } finally { button.disabled = false; }
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) { source?.close(); source = null; }
    else sync();
  });
  if (log) log.scrollTop = log.scrollHeight;
  window.addEventListener('online', sync);
  // MQTT signals new messages immediately. Keep a slower reconciliation
  // while connected and use the normal fallback during reconnections.
  let ticks = 0;
  const timer = window.setInterval(() => {
    if (source?.readyState === 1 && ++ticks < 3) return;
    ticks = 0;
    sync();
  }, 10000);
  sync();
})();
