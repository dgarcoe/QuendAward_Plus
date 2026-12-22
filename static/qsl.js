(() => {
  const form = document.querySelector('#designer');
  const stage = document.querySelector('#qa-stage');
  const width = Number(stage.dataset.width || 1650);
  const height = Number(stage.dataset.height || 1050);
  const art = document.querySelector('#qa-art');

  const fields = form.elements;
  const layers = [...stage.querySelectorAll('.qa-layer')];
  let pending, timer;

  function place(layer) {
    const key = layer.dataset.key;
    layer.style.left = 100 * fields[key + '_x'].value / width + '%';
    layer.style.top = 100 * fields[key + '_y'].value / height + '%';
    layer.hidden = key === 'note' && !fields.note_text.value.trim();
  }

  for (const layer of layers) {
    const key = layer.dataset.key;
    const x = fields[key + '_x'], y = fields[key + '_y'];
    const resize = () => layer.style.width = 100 * layer.naturalWidth / width + '%';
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
      x.value = Math.max(0, Math.min(+x.max, Math.round(start.left + (e.clientX-start.x)*width/rect.width)));
      y.value = Math.max(0, Math.min(+y.max, Math.round(start.top + (e.clientY-start.y)*height/rect.height)));
      place(layer);
    });
    layer.addEventListener('lostpointercapture', () => { start = null; });
  }

  async function refresh() {
    pending = new AbortController();
    const data = new FormData(form);
    data.delete('image');
    data.delete('front');
    data.delete('logo');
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

  function bindArtwork(image, input, reset) {
    const original = image.src;
    let url;
    function refreshImage() {
      if (url) URL.revokeObjectURL(url);
      const file = input.files[0];
      url = file && URL.createObjectURL(file);
      if (fields.panel) image.dataset.custom = !reset.checked && (file || original !== image.dataset.default) ? '1' : '0';
      image.src = reset.checked ? image.dataset.default : url || original;
    }
    input.addEventListener('change', () => { reset.checked = false; refreshImage(); });
    reset.addEventListener('change', () => { if (reset.checked) input.value = ''; refreshImage(); });
  }
  bindArtwork(art, fields.image, fields.namedItem('reset'));
  if (fields.front) bindArtwork(document.querySelector('#qa-front'), fields.front, fields.reset_front);

  if (fields.panel) {
    const decorate = () => {
      stage.classList.toggle('with-panel', fields.panel.checked);
      stage.classList.toggle('with-divider', fields.divider.checked);
    };
    decorate();
    form.addEventListener('change', decorate);
  }

  form.addEventListener('input', e => {
    const field = e.target;
    if (!field.closest('.qa-fields') && !(fields.panel && ['name','heading_text'].includes(field.name))) return;
    layers.forEach(place);
    if (/_[xy]$/.test(field.name)) return;
    clearTimeout(timer);
    pending?.abort();
    timer = setTimeout(refresh, 200);
  });
})();
