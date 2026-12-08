// Keep the selected tab visible on narrow screens without scrolling the page.
document.querySelectorAll('.tabs').forEach(strip => {
  const active = strip.querySelector('a.active');
  if (active && strip.scrollWidth > strip.clientWidth) {
    const left = active.getBoundingClientRect().left - strip.getBoundingClientRect().left;
    strip.scrollLeft += left - (strip.clientWidth - active.offsetWidth) / 2;
  }
});
document.querySelectorAll('[data-award-selector]').forEach(form => {
  const select = form.querySelector('select');
  const navigate = () => { if (select.value) window.location.assign(select.value); };
  select.addEventListener('change', navigate);
  form.addEventListener('submit', event => { event.preventDefault(); navigate(); });
});
document.querySelectorAll('[data-password-toggle]').forEach(button => {
  button.addEventListener('click', () => {
    const input = document.getElementById(button.getAttribute('aria-controls'));
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    button.setAttribute('aria-pressed', String(show));
    button.setAttribute('aria-label', show ? 'Ocultar contraseña' : 'Mostrar contraseña');
  });
});

// A single delegated handler also covers forms inserted by live updates.
let pendingAction = null;
const confirmDialog = document.getElementById('action-confirm');
document.addEventListener('submit', event => {
  const form = event.target;
  if (!form.matches('form[data-confirm]') || form.dataset.confirmed === 'yes') return;
  event.preventDefault();
  let prompt = form.dataset.confirm;
  if (prompt === 'reserve') {
    prompt = `¿Reservar ${form.elements.band.value} · ${form.elements.mode.value}? Si ya tienes una reserva en este indicativo, se liberará automáticamente.`;
  }
  pendingAction = form;
  confirmDialog.querySelector('#confirm-text').textContent = prompt;
  confirmDialog.returnValue = 'cancel';
  confirmDialog.showModal();
});
if (confirmDialog) confirmDialog.addEventListener('close', () => {
  const form = pendingAction;
  pendingAction = null;
  if (form && confirmDialog.returnValue === 'confirm') {
    const confirmed = document.createElement('input');
    confirmed.type = 'hidden';
    confirmed.name = 'confirmed';
    confirmed.value = '1';
    form.append(confirmed);
    form.dataset.confirmed = 'yes';
    form.requestSubmit();
  }
});

const liveMatrix = document.querySelector('[data-live-url]');
if (liveMatrix) {
  const status = document.getElementById('live-status');
  let revision = '';
  let timer;
  let inFlight = false;
  let stopped = false;
  let failures = 0;
  function message(text) { if (status.textContent !== text) status.textContent = text; }
  async function refresh() {
    clearTimeout(timer);
    if (stopped) return;
    if (inFlight) return;
    if (document.hidden || pendingAction) { timer = setTimeout(refresh, 1000); return; }
    inFlight = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const url = new URL(liveMatrix.dataset.liveUrl, window.location.origin);
      url.searchParams.set('revision', revision);
      const response = await fetch(url, {credentials: 'same-origin', cache: 'no-store', signal: controller.signal});
      if (response.redirected || [401, 403, 404].includes(response.status)) {
        stopped = true;
        liveMatrix.replaceChildren();
        message('La sesión o el acceso ha cambiado. Recarga la página para continuar.');
        return;
      }
      if (!response.ok) throw new Error('Refresh failed');
      const result = await response.json();
      // Do not replace the target of an open confirmation dialog.
      if (!pendingAction && result.html && result.revision !== revision) {
        const scroll = liveMatrix.querySelector('.matrix-scroll');
        const left = scroll ? scroll.scrollLeft : 0;
        liveMatrix.innerHTML = result.html;
        liveMatrix.querySelector('.matrix-scroll').scrollLeft = left;
        revision = result.revision;
      }
      failures = 0;
      liveMatrix.querySelectorAll('[data-disconnected]').forEach(button => {
        button.disabled = false;
        delete button.dataset.disconnected;
      });
      message('Actualización automática activa · cada segundo');
    } catch (error) {
      failures += 1;
      message('Sin conexión: los datos pueden estar desactualizados. Reintentando…');
      liveMatrix.querySelectorAll('button:not(:disabled)').forEach(button => {
        button.disabled = true;
        button.dataset.disconnected = 'yes';
      });
    } finally {
      clearTimeout(timeout);
      inFlight = false;
      if (!stopped) timer = setTimeout(refresh, Math.min(1000 * (2 ** failures), 15000));
    }
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  window.addEventListener('online', refresh);
  refresh();
}

// A lightweight badge update, independent of the reservation table.
const notificationLink = document.querySelector('[data-notifications-url]');
if (notificationLink) {
  let notificationTimer;
  let notificationBusy = false;
  let notificationStopped = false;
  async function refreshNotifications() {
    clearTimeout(notificationTimer);
    if (notificationStopped || notificationBusy) return;
    if (document.hidden) { notificationTimer = setTimeout(refreshNotifications, 10000); return; }
    notificationBusy = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(notificationLink.dataset.notificationsUrl, {
        credentials: 'same-origin', cache: 'no-store', signal: controller.signal
      });
      if (response.redirected || [401, 403].includes(response.status)) { notificationStopped = true; return; }
      if (!response.ok) throw new Error('Notifications unavailable');
      const result = await response.json();
      notificationLink.querySelector('[data-unread-count]').textContent = result.unread;
      notificationLink.setAttribute('aria-label', `Anuncios pendientes: ${result.unread}`);
    } catch (error) {
      // Preserve the last known count on transient connection failures.
    } finally {
      clearTimeout(timeout);
      notificationBusy = false;
      if (!notificationStopped) notificationTimer = setTimeout(refreshNotifications, 10000);
    }
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshNotifications(); });
  refreshNotifications();
}
