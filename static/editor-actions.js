(() => {
  const form = document.getElementById('designer');
  const bar = form?.querySelector('.editor-actions');
  if (!bar) return;
  const save = bar.querySelector('[data-published]');
  const enabled = form.elements.namedItem('enabled');
  const published = save.dataset.published === '1';
  const status = bar.querySelector('[data-change-status]');
  let submitting = false;
  // Include programmatic changes from dragging, resizing, background tools and Fabric.
  // Ignore unnamed controls such as zoom and snapping.
  function snapshot() {
    return [...form.elements].filter(field => field.name && field.type !== 'submit' &&
      field.name !== 'csrfmiddlewaretoken').map(field => {
      if (field.type === 'file') return field.files[0];
      if (['checkbox','radio'].includes(field.type)) return field.checked;
      return field.value;
    });
  }
  const initial = snapshot();
  function dirty() {
    return QuendaEditor.changed(initial,snapshot(),bar.dataset.draft==='1');
  }
  function update() {
    save.textContent = save.dataset[QuendaEditor.action(published,enabled.checked)];
    const message = submitting ? status.dataset.saving : dirty() ? status.dataset.dirty : '';
    if (status.textContent !== message) status.textContent = message;
  }
  for (const event of ['input','change','click','pointerup','editor-change'])
    form.addEventListener(event, () => queueMicrotask(update));
  window.addEventListener('beforeunload', event => {
    if (submitting || !dirty()) return;
    event.preventDefault();
    event.returnValue = '';
  });
  form.addEventListener('submit', event => {
    if (event.submitter?.formTarget === '_blank' || event.defaultPrevented) return;
    if (submitting || (QuendaEditor.action(published,enabled.checked) !== 'save' &&
        !confirm(enabled.checked ? save.dataset.confirmOn : save.dataset.confirmOff))) {
      event.preventDefault();
      return;
    }
    submitting = true;
    update();
    // Recover if another handler cancels navigation or the response is a download.
    const reset = () => { submitting = false; update(); };
    queueMicrotask(() => { if (event.defaultPrevented) reset(); });
    setTimeout(reset, 10000);
  });
  window.addEventListener('pageshow', () => { submitting = false; update(); });
  document.addEventListener('keydown', event => {
    if (!(event.ctrlKey || event.metaKey) || event.altKey || event.key.toLowerCase() !== 's') return;
    if (event.target.form && event.target.form !== form) return;
    event.preventDefault();
    if (!event.repeat && !submitting) form.requestSubmit(save);
  });
  update();
})();
