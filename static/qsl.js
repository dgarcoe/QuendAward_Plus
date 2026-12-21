(() => {
  const form = document.querySelector('#designer');
  const stage = document.querySelector('#qa-stage');
  const art = document.querySelector('#qa-art');
  const original = art.src;
  const fields = form.elements;
  const layers = [...stage.querySelectorAll('.qa-layer')];
  let fileUrl, pending, timer;

  function place(layer) {
    const key = layer.dataset.key;
    layer.style.left = 100 * fields[key + '_x'].value / 1650 + '%';
    layer.style.top = 100 * fields[key + '_y'].value / 1050 + '%';
    layer.hidden = key === 'note' && !fields.note_text.value.trim();
  }

  for (const layer of layers) {
    const key = layer.dataset.key;
    const x = fields[key + '_x'], y = fields[key + '_y'];
    const resize = () => layer.style.width = 100 * layer.naturalWidth / 1650 + '%';
    layer.addEventListener('load', resize);
    if (layer.complete) resize();
    place(layer);
    let start;
    layer.addEventListener('pointerdown', e => {
      if (!e.isPrimary || e.button !== 0) return;
      layer.setPointerCapture(e.pointerId);
      start = {id:e.pointerId, x:e.clientX, y:e.clientY, left:+x.value, top:+y.value};
      form.querySelector('[data-panel="' + key + '"]').open = true;
    });
    layer.addEventListener('pointermove', e => {
      if (!start || e.pointerId !== start.id) return;
      const rect = stage.getBoundingClientRect();
      x.value = Math.max(0, Math.min(+x.max, Math.round(start.left + (e.clientX-start.x)*1650/rect.width)));
      y.value = Math.max(0, Math.min(+y.max, Math.round(start.top + (e.clientY-start.y)*1050/rect.height)));
      place(layer);
    });
    layer.addEventListener('lostpointercapture', () => { start = null; });
  }

  async function refresh() {
    pending = new AbortController();
    const data = new FormData(form);
    data.delete('image');
    data.set('action', 'layers');
    try {
      const result = await fetch(window.location.href, {method:'POST', body:data, signal:pending.signal});
      if (!result.ok) throw new Error();
      const images = await result.json();
      for (const layer of layers) layer.src = images[layer.dataset.key];
      document.querySelector('#qa-error').hidden = true;
    } catch (e) {
      if (e.name !== 'AbortError') document.querySelector('#qa-error').hidden = false;
    }
  }

  form.addEventListener('input', e => {
    const field = e.target;
    if (field === fields.image || field === fields.reset) {
      if (field === fields.image) fields.reset.checked = false;
      if (fields.reset.checked) fields.image.value = '';
      if (fileUrl) URL.revokeObjectURL(fileUrl);
      const file = fields.image.files[0];
      fileUrl = file && URL.createObjectURL(file);
      art.src = fields.reset.checked ? art.dataset.default : fileUrl || original;
      return;
    }
    if (!field.closest('.qa-fields')) return;
    layers.forEach(place);
    if (/_[xy]$/.test(field.name)) return;
    clearTimeout(timer);
    pending?.abort();
    timer = setTimeout(refresh, 200);
  });
})();
