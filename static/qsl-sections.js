(() => {
  const form = document.getElementById('designer');
  const nav = form?.querySelector('.qsl-switch');
  if (!nav) return;

  const buttons = [...nav.querySelectorAll('[aria-controls]')];
  const panels = buttons.map(button => document.getElementById(button.getAttribute('aria-controls')));
  const save = form.querySelector('[data-published]');
  const enabled = form.elements.enabled;
  const published = save.dataset.published === '1';

  function updateAction() {
    save.textContent = enabled.checked === published
      ? save.dataset.save
      : enabled.checked ? save.dataset.publish : save.dataset.withdraw;
  }

  function show(index) {
    panels.forEach((panel, i) => {
      panel.hidden = index !== i;
      buttons[i].setAttribute('aria-pressed', String(index === i));
    });
  }

  buttons.forEach((button, index) => button.addEventListener('click', () => show(index)));
  enabled.addEventListener('change', updateAction);
  form.addEventListener('invalid', event => {
    const index = panels.findIndex(panel => panel.contains(event.target));
    if (index < 0 || form.querySelector(':invalid') !== event.target) return;
    show(index);
    const details = event.target.closest('details');
    if (details) details.open = true;
  }, true);

  const error = panels.findIndex(panel => panel.querySelector('.errorlist'));
  show(error < 0 ? 0 : error);
  nav.hidden = false;
  updateAction();
})();
