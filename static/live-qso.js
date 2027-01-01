(() => {
  const form = document.getElementById('live-qso');
  if (!form) return;
  const labels = {
    es: ['Reserva cambiada. Actualiza la página.', 'Revisa el campo indicado.', 'Frecuencia fuera de banda.', 'Ya trabajaste este indicativo hoy en esta banda y modo. ¿Registrar otro contacto?', 'Contacto ya registrado.', 'Sin confirmar. Reintenta sin cambiar los datos.', '¿Eliminar el último QSO?', 'QSO eliminado', 'Guardando…'],
    gl: ['Reserva modificada. Actualiza a páxina.', 'Revisa o campo indicado.', 'Frecuencia fóra de banda.', 'Xa traballaches este indicativo hoxe nesta banda e modo. Rexistrar outro contacto?', 'Contacto xa rexistrado.', 'Sen confirmar. Téntao de novo sen cambiar os datos.', 'Eliminar o último QSO?', 'QSO eliminado', 'Gardando…'],
    en: ['Reservation changed. Refresh the page.', 'Check the selected field.', 'Frequency outside the band.', 'You worked this call today on this band and mode. Log another contact?', 'Contact already logged.', 'Unconfirmed. Retry with the same details.', 'Delete the last QSO?', 'QSO removed', 'Saving…']
  };
  const msg = labels[document.documentElement.lang] || labels.es;
  const fields = form.elements;
  const box = form.querySelector('fieldset');
  const status = form.querySelector('[role=status]');
  const undo = form.querySelector('[data-undo]');
  const note = form.querySelector('#frequency-note');
  const messages = {
    es:{format:'Introduce kHz sin separador de miles, p. ej. 14250,5.',band:'No corresponde a la reserva',region:'Fuera del rango habitual (EA)',cw:'Fuera del segmento habitual de CW',mode:'Revisa el segmento para',unknown:'Comprueba tu autorización. Sin plan local para esta banda.'},
    gl:{format:'Introduce kHz sen separador de milleiros, p. ex. 14250,5.',band:'Non corresponde á reserva',region:'Fóra do rango habitual (EA)',cw:'Fóra do segmento habitual de CW',mode:'Revisa o segmento para',unknown:'Comproba a túa autorización. Sen plan local para esta banda.'},
    en:{format:'Enter kHz without thousands separators, e.g. 14250.5.',band:'Reservation mismatch',region:'Outside usual range (EA)',cw:'Outside usual CW segment',mode:'Check the segment for',unknown:'Check your authorization. No local plan for this band.'}
  };
  function checkFrequency() {
    const input = fields.frequency;
    const result = liveFrequency(input.value, box.dataset.band, box.dataset.mode);
    const code = result.error || result.warning;
    const strings = messages[document.documentElement.lang] || messages.es;
    note.hidden = !code;
    note.toggleAttribute('data-error', !!result.error);
    note.textContent = code ? '⚠ '+strings[code]+' '+(result.hint || '') : '';
    input.setAttribute('aria-invalid', String(!!result.error));
    return result;
  }
  fields.frequency.addEventListener('input',checkFrequency);
  fields.frequency.addEventListener('focus', e => e.target.select());
  checkFrequency();
  let busy = false, stale = false, last, pending;
  function show(text, error=false) {
    status.textContent = text;
    status.toggleAttribute('data-error', error);
  }
  function stop() {
    stale = true;
    box.disabled = true;
    undo.hidden = true;
    show(msg[0], true);
  }
  const matrix = document.getElementById('live-matrix');
  new MutationObserver(() => {
    if (matrix.querySelector('[data-live-slot]')?.dataset.liveSlot !== fields.reservation.value) stop();
  }).observe(matrix, {childList:true});
  async function send(data) {
    const controller = new AbortController();
    const timer = setTimeout(()=>controller.abort(), 9000);
    try {
      const res = await fetch(form.action,{method:'POST',body:data,signal:controller.signal});
      if (res.redirected || res.status===403 || res.status===404) return {error:'stale'};
      const result = await res.json();
      if (!result.error && (!res.ok || !(result.id || result.removed))) throw Error();
      return result;
    } finally { clearTimeout(timer); }
  }
  async function submit(remove) {
    if (busy || stale) return;
    if (remove && (!last || !confirm(msg[6]+' '+last.call))) return;
    const data = new FormData(form);
    if (remove) {
      data.set('action','undo');
      data.set('token',last.id);
    } else {
      const frequency = checkFrequency();
      if (frequency.error) { fields.frequency.focus(); fields.frequency.select(); return; }
      data.set('frequency', frequency.mhz);
      const key = JSON.stringify([...data]);
      if (pending?.key !== key) {
        const token = crypto.getRandomValues(new Uint8Array(16));
        pending = {key,token:Array.from(token,n=>n.toString(16).padStart(2,'0')).join('')};
      }
      data.set('token',pending.token);
    }
    busy = box.disabled = undo.disabled = true;
    show(msg[8]);
    let focus = fields.call;
    try {
      let result = await send(data);
      if (result.error==='repeat' && !stale) {
        if (!confirm(msg[3]+' '+fields.call.value.toUpperCase())) return show(msg[4],true);
        data.set('repeat','1');
        result = await send(data);
      }
      if (result.error==='stale') return stop();
      if (result.error) {
        focus = fields.namedItem(result.field) || fields.call;
        if (focus.closest("fieldset details")) focus.closest("details").open = true;
        return show(msg[{invalid:1,frequency:2,conflict:4}[result.error] ?? 5],true);
      }
      if (remove) {
        last = null;
        undo.hidden = true;
        show(msg[7]);
      } else {
        pending = null;
        last = result;
        fields.call.value = fields.comment.value = '';
        fields.rst_sent.value = fields.rst_sent.defaultValue;
        fields.rst_rcvd.value = fields.rst_rcvd.defaultValue;
        show('✓ '+result.call+' · '+result.utc+' UTC');
        undo.hidden = false;
      }
    } catch { show(msg[5],true); }
    finally {
      busy = false;
      if (stale) stop();
      else {
        box.disabled = undo.disabled = false;
        focus.focus({preventScroll:true});
        focus.select();
      }
    }
  }
  form.onsubmit = e => { e.preventDefault(); submit(false); };
  undo.onclick = () => submit(true);
  form.hidden = false;
  const panel = form.querySelector("details");
  try { panel.open = localStorage.getItem("live-qso-collapsed") !== "1"; } catch {}
  // Collapse only at startup. Never interrupt typing or override an explicit preference.
  if (matrix.querySelector('[data-online="1"]') && !fields.call.value) {
    try { if (localStorage.getItem('live-qso-collapsed') === null) panel.open = false; } catch {}
  }
  panel.addEventListener('click', event => {
    if (!event.target.closest('summary') || event.target.closest('fieldset')) return;
    try { localStorage.setItem('live-qso-collapsed', panel.open ? '1' : '0'); } catch {}
  });
  panel.ontoggle = () => {

    if (panel.open && !stale) fields.call.focus({preventScroll:true});
  };
  if (panel.open && matchMedia('(pointer:fine)').matches && !location.hash) fields.call.focus({preventScroll:true});
})();
