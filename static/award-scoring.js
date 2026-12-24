(() => {
  const form = document.getElementById('award-scoring');
  if (!form) return;
  const method = form.elements.method;
  function show(id, visible) {
    const group = document.getElementById(id);
    if (!group) return;
    group.hidden = !visible;
    for (const input of group.querySelectorAll('input')) {
      input.disabled = !visible;
      input.required = visible;
    }
  }
  function update() {
    show('mode-rates', method.value === 'points');
    show('new-targets', method.value !== form.dataset.current);
    const unit = document.getElementById('target-unit');
    if (unit) unit.textContent = method.selectedOptions[0].textContent;
  }
  method.addEventListener('change', update);
  update();
})();
