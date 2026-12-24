(() => {
  const panel = document.getElementById('dp-rules');
  if (!panel) return;
  const fields = panel.closest('form').elements;
  const system = fields.system;
  const summary = document.getElementById('dp-summary');
  const label = input => input.labels[0].textContent.trim().replace(/:$/, '');
  const original = panel.dataset.original;
  const controls = [...panel.querySelectorAll('input,select')];
  function update() {
    const mode = system.value;
    for (const group of panel.querySelectorAll('[data-systems]')) {
      group.hidden = !group.dataset.systems.split(' ').includes(mode);
    }
    for (const field of controls) field.disabled = Boolean(field.closest('[hidden]'));
    fields.points.min = mode === 'points' ? 1 : 0;
    document.getElementById('dp-change').hidden = !original || original === mode ||
      mode === 'custom' || original === 'qso' && mode === 'points' && Number(fields.minimum.value) === 1;
    const requirements = [], scoring = [], extras = [], need = [];
    for (const field of controls) {
      if (field.disabled || field === system) continue;
      const key = field.name;
      if (key === 'minimum' && mode === 'qso') {
        requirements.push(+field.value === 1 ? panel.dataset.single :
          panel.dataset.atLeast.replace('{n}', field.value || '—'));
      } else if (key.startsWith('need_')) {
        if (field.checked) need.push(key.slice(5));
      } else if (key.startsWith('plus_')) {
        if (+field.value) extras.push(key.slice(5) + ' +' + field.value);
      } else if (key === 'area') {
        if (field.value !== 'all') requirements.push(field.selectedOptions[0].textContent);
      } else if (key === 'ranking') {
        if (field.checked) requirements.push(label(field));
      } else if (key.startsWith('per_')) {
        if (+field.value) scoring.push(label(field) + ' × ' + field.value);
      } else if (field.type === 'date' || key === 'extra') {
        if (field.value && field.value !== '0') requirements.push(label(field) + ' · ' + field.value);
      } else if (key === 'minimum' || (key === 'points' && mode === 'points') || +field.value > 0) {
        if (['bands','modes','pairs','days'].includes(key) && +field.value === 1) continue;
        requirements.push(label(field) + ' ≥ ' + (field.value || '—'));
      }
    }
    if (need.length) requirements.push(panel.dataset.required + ' · ' + need.join(', '));
    if (extras.length) scoring.push(panel.dataset.extra + ' · ' + extras.join(', '));
    summary.replaceChildren();
    for (const line of [requirements, scoring]) {
      if (!line.length) continue;
      const row = document.createElement('div');
      row.textContent = line.join('  ·  ');
      summary.append(row);
    }
  }
  panel.addEventListener('input', update);
  system.addEventListener('change', update);
  update();
})();
