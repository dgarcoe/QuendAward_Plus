(() => {
  if (!window.fetch || !window.crypto?.randomUUID || !window.AbortController || !window.AbortSignal?.prototype.throwIfAborted) return;
  const lang = document.documentElement.lang.split('-')[0];
  const labels = {
    es: ['Preparando la descarga…', 'Solicitudes en espera delante de ti', 'Eres el siguiente en la cola.',
      'Cola llena. Próximo intento en', 'Cancelar espera', 'Descarga preparada', 'Guardar archivo',
      'Se alcanzó el límite de descargas. Vuelve a intentarlo en', 'No se pudo descargar. Vuelve a intentarlo.', 'Espera cancelada.'],
    gl: ['Preparando a descarga…', 'Solicitudes en espera diante de ti', 'Es o seguinte na cola.',
      'Cola chea. Seguinte intento en', 'Cancelar a espera', 'Descarga preparada', 'Gardar ficheiro',
      'Acadouse o límite de descargas. Volve tentalo en', 'Non se puido descargar. Volve tentalo.', 'Espera cancelada.'],
    en: ['Preparing your download…', 'Requests waiting ahead of you', 'You are next in line.',
      'Queue full. Retrying in', 'Stop waiting', 'Download ready', 'Save file',
      'Rate limit reached. Try again in', 'Download failed. Please try again.', 'Waiting cancelled.']
  };
  const msg = labels[lang] || labels.en;
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

  for (const form of document.querySelectorAll('form[data-download-position]')) {
    const panel = document.createElement('div');
    panel.className = 'notice info';
    panel.hidden = true;
    const status = document.createElement('span');
    status.setAttribute('role', 'status');
    const cancel = document.createElement('button');
    cancel.type = 'button';
    cancel.className = 'secondary';
    cancel.textContent = msg[4];
    const link = document.createElement('a');
    link.textContent = msg[6];
    panel.append(status, ' ', cancel, link);
    form.after(panel);
    let active;
    form.addEventListener('submit', async event => {
      const button = event.submitter;
      if (!button || !['format', 'download'].includes(button.name)) return;
      event.preventDefault();
      if (active) return;
      const body = new FormData(form);
      body.set(button.name, button.value);
      const buttons = [...form.querySelectorAll('button:enabled')];
      const controller = new AbortController();
      const {signal} = controller;
      active = controller;
      buttons.forEach(b => b.disabled = true);
      cancel.onclick = () => controller.abort();
      cancel.hidden = panel.hidden = false;
      link.hidden = true;
      if (link.href) URL.revokeObjectURL(link.href);
      try {
        for (let attempt = 0; attempt < 4; attempt++) {
          signal.throwIfAborted();
          status.textContent = msg[0];
          const headers = {'X-Download-ID': crypto.randomUUID()};
          let timer, done = false;
          async function poll() {
            try {
              const res = await fetch(form.dataset.downloadPosition, {headers, signal, cache:'no-store'});
              if (!res.ok) return;
              const {ahead} = await res.json();
              if (!done && !signal.aborted) {
                status.textContent = ahead === null ? msg[0] : ahead === 0 ? msg[2] : msg[1] + ': ' + ahead;
              }
            } catch { /* Optional progress must never restart the POST. */ }
            if (!done && !signal.aborted) timer = setTimeout(poll, 1800);
          }
          timer = setTimeout(poll, 900);
          let response;
          try {
            response = await fetch(form.action, {method:'POST', headers, body, signal, redirect:'error'});
          } finally {
            done = true;
            clearTimeout(timer);
          }
          const delay = Math.max(1, Number(response.headers.get('Retry-After')) || 3);
          if (response.status === 429) {
            status.textContent = msg[7] + ' ' + delay + ' s.';
            return;
          }
          if (response.status === 503 && response.headers.get('X-Download-Queue') === 'busy' &&
              attempt < 3 && delay <= 30) {
            for (let left = Math.ceil(delay + Math.random()*2); left; left--) {
              signal.throwIfAborted();
              status.textContent = msg[3] + ' ' + left + ' s.';
              await sleep(1000);
            }
            continue;
          }
          const type = response.headers.get('Content-Type')?.split(';')[0];
          const pdf = button.name === 'download' || button.value === 'PDF';
          if (!response.ok || type !== (pdf ? 'application/pdf' : 'image/jpeg')) throw Error();
          const blob = await response.blob();
          signal.throwIfAborted();
          if (button.value === 'PREVIEW') {
            let image = panel.querySelector('img');
            if (!image) {
              image = document.createElement('img');
              image.className = 'card-proof';
              image.alt = button.textContent.trim();
              panel.append(image);
            }
            if (image.src) URL.revokeObjectURL(image.src);
            image.src = URL.createObjectURL(blob);
            status.textContent = image.alt;
            image.scrollIntoView({block:'nearest'});
            return;
          }
          const name = response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/i);
          link.download = name?.[1] || (pdf ? 'QuendAward.pdf' : 'QSL.jpg');
          link.href = URL.createObjectURL(blob);
          link.hidden = false;
          status.textContent = msg[5] + '.';
          link.click();
          return;
        }
      } catch {
        status.textContent = signal.aborted ? msg[9] : msg[8];
      } finally {
        cancel.hidden = true;
        buttons.forEach(b => b.disabled = false);
        active = null;
      }
    });
  }
})();
