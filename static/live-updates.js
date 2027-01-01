(() => {
  // One request at a time per feed. Stop permanently when the session expires.
  function poll({ url, interval, paused, receive, unavailable, failure, deferFirst = false, backoff = false }) {
    let timer;
    let busy = false;
    let stopped = false;
    let failures = 0;
    async function refresh() {
      if (stopped || busy) return;
      clearTimeout(timer);
      if (document.hidden || paused?.()) {
        timer = setTimeout(refresh, interval);
        return;
      }
      busy = true;
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 8000);
      try {
        const response = await fetch(url(), {
          credentials: 'same-origin',
          cache: 'no-store',
          signal: controller.signal,
        });
        if (response.redirected || [401, 403, 404].includes(response.status)) {
          stopped = true;
          unavailable?.();
          return;
        }
        if (!response.ok) throw new Error('Refresh failed');
        const result = await response.json();
        if (!paused?.()) receive(result);
        failures = 0;
      } catch {
        failures++;
        failure?.();
      } finally {
        clearTimeout(timeout);
        busy = false;
        const delay = backoff ? Math.min(interval * 2 ** failures, 15000) : interval;
        if (!stopped) timer = setTimeout(refresh, delay);
      }
    }
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) refresh();
    });
    window.addEventListener('online', refresh);
    if (deferFirst) timer = setTimeout(refresh, interval);
    else refresh();
  }

  const matrix = document.querySelector('[data-live-url]');
  if (matrix) {
    const status = document.getElementById('live-status');
    const dialog = document.getElementById('action-confirm');
    let nextMetrics = 0;
    let revision = matrix.dataset.revision || '';
    function message(text) {
      const translated = window.qaTranslate(text);
      if (status.textContent !== translated) status.textContent = translated;
    }
    poll({
      interval: 1000,
      deferFirst: Boolean(revision),
      backoff: true,
      paused: () => dialog?.open,
      url() {
        const url = new URL(matrix.dataset.liveUrl, location.origin);
        url.searchParams.set('revision', revision);
        if (Date.now() >= nextMetrics) url.searchParams.set('metrics', '1');
        return url;
      },
      receive(result) {
        if (result.html && result.revision !== revision) {
          const left = matrix.querySelector('.matrix-scroll')?.scrollLeft ?? 0;
          matrix.innerHTML = result.html;
          matrix.querySelector('.matrix-scroll').scrollLeft = left;
          revision = result.revision;
          nextMetrics = Date.now() + 12000;
        } else if (result.metrics) {
          const strip = matrix.querySelector('[data-operator-metrics]');
          if (strip && strip.innerHTML !== result.metrics) strip.innerHTML = result.metrics;
          nextMetrics = Date.now() + 12000;
        }
        matrix.querySelectorAll('[data-disconnected]').forEach((button) => {
          button.disabled = false;
          delete button.dataset.disconnected;
        });
        message('Actualización automática activa · cada segundo');
      },
      failure() {
        message('Sin conexión: los datos pueden estar desactualizados. Reintentando…');
        matrix.querySelectorAll('button:not(:disabled)').forEach((button) => {
          button.disabled = true;
          button.dataset.disconnected = 'yes';
        });
      },
      unavailable() {
        matrix.replaceChildren();
        message('La sesión o el acceso ha cambiado. Recarga la página para continuar.');
      },
    });
  }

  const link = document.querySelector('[data-notifications-url]');
  if (link)
    poll({
      interval: 10000,
      deferFirst: true,
      url: () => link.dataset.notificationsUrl,
      receive({ unread }) {
        link.querySelector('[data-unread-count]').textContent = unread;
        link.setAttribute('aria-label', `Anuncios pendientes: ${unread}`);
      },
    });
})();
