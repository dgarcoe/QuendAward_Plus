(() => {
  document.querySelectorAll('[data-import-progress]').forEach((container) => {
    const meter = container.querySelector('progress');
    const label = container.querySelector('span');
    async function update() {
      try {
        const response = await fetch(container.dataset.importProgress, { cache: 'no-store' });
        if (response.redirected || [401, 403, 404].includes(response.status)) {
          label.textContent = window.qaTranslate('Importación no disponible.');
          meter.hidden = true;
          return;
        }
        if (!response.ok) throw new Error();
        const state = await response.json();
        meter.value = state.percent;
        if (state.failed) {
          label.textContent = window.qaTranslate(
            'Error de importación. Puedes volver a subir el archivo.',
          );
          meter.hidden = true;
          return;
        }
        if (state.done) {
          label.textContent =
            state.inserted +
            window.qaTranslate(' importados · ') +
            state.duplicates +
            window.qaTranslate(' duplicados · ') +
            state.invalid +
            window.qaTranslate(' inválidos');
          container.querySelector('a').hidden = false;
          return;
        }
        label.textContent = state.percent
          ? state.percent + window.qaTranslate('% procesado')
          : window.qaTranslate('Pendiente de procesar');
      } catch {
        label.textContent = window.qaTranslate('Reconectando…');
      }
      window.setTimeout(update, 1200);
    }
    update();
  });
})();
