(() => {
  const languagePicker = document.querySelector('.language-picker');
  languagePicker?.addEventListener('change', (event) => {
    if (event.target.name !== 'language') return;
    languagePicker.elements.next.value = location.pathname + location.search + location.hash;
    languagePicker.requestSubmit();
  });
  const uiMessages = JSON.parse(
    document.getElementById('client-translations')?.textContent || '{}',
  );
  window.qaTranslate = (text) => uiMessages[text] ?? text;
  // Keep the selected tab visible on narrow screens without scrolling the page.
  document.querySelectorAll('.tabs').forEach((strip) => {
    const active = strip.querySelector('a.active');
    if (active && strip.scrollWidth > strip.clientWidth) {
      const left = active.getBoundingClientRect().left - strip.getBoundingClientRect().left;
      strip.scrollLeft += left - (strip.clientWidth - active.offsetWidth) / 2;
    }
  });
  document.querySelectorAll('[data-award-selector]').forEach((form) => {
    const select = form.querySelector('select');
    const navigate = () => {
      if (select.value) window.location.assign(select.value);
    };
    select.addEventListener('change', navigate);
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      navigate();
    });
  });
  document.querySelectorAll('[data-password-toggle]').forEach((button) => {
    button.addEventListener('click', () => {
      const input = document.getElementById(button.getAttribute('aria-controls'));
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      button.setAttribute('aria-pressed', String(show));
      button.setAttribute(
        'aria-label',
        show ? window.qaTranslate('Ocultar contraseña') : window.qaTranslate('Mostrar contraseña'),
      );
    });
  });

  // A single delegated handler also covers forms inserted by live updates.
  let pendingAction = null;
  const confirmDialog = document.getElementById('action-confirm');
  document.addEventListener('submit', (event) => {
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
  if (confirmDialog)
    confirmDialog.addEventListener('close', () => {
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
})();
