(() => {
  const form = document.querySelector('#designer');
  const stage = document.querySelector('#qa-stage');
  if (!stage || !form) return;
  const snap = document.querySelector('#qa-snap');
  const guides = {};
  for (const axis of ['x','y']) {
    const line = document.createElement('span');
    line.className = 'qa-guide qa-' + axis;
    line.hidden = true;
    stage.append(line);
    guides[axis] = line;
  }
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
    const visible = fields[key+'_visible'];
    layer.hidden = visible ? !visible.checked : key === 'note' && !fields.note_text.value.trim();
    if (visible) layer.updateBox();
  }

  function align(layer, axis, size, pixels, raw, bypass) {
    const line = guides[axis];
    line.hidden = true;
    const field = fields[layer.dataset.key + '_' + axis];
    const extent = axis === 'x' ? 'naturalWidth' : 'naturalHeight';
    const value = Math.max(0, Math.min(+field.max, raw));
    if (bypass || !snap?.checked) return Math.round(value);
    const targets = [0, size / 2, size];
    for (const other of layers) {
      if (other === layer || other.hidden) continue;
      const pos = +fields[other.dataset.key + '_' + axis].value;
      targets.push(pos, pos + (other.box?.[axis] ?? other[extent]) / 2, pos + (other.box?.[axis] ?? other[extent]));
    }
    let distance = 5 * size / pixels, result = value;
    for (const target of targets) {
      for (const offset of [0, (layer.box?.[axis] ?? layer[extent]) / 2, (layer.box?.[axis] ?? layer[extent])]) {
        const candidate = target - offset;
        const delta = Math.abs(candidate - value);
        if (candidate < 0 || candidate > +field.max || delta >= distance) continue;
        result = candidate;
        distance = delta;
        line.style[axis === 'x' ? 'left' : 'top'] = 100 * target / size + '%';
        line.hidden = false;
      }
    }
    return Math.round(result);
  }

  for (const layer of layers) {
    const key = layer.dataset.key;
    const x = fields[key + '_x'], y = fields[key + '_y'];
    if (fields[key+'_visible']) {
      const w = fields[key+'_width'], h = fields[key+'_height'] || w;
      const font = fields[key+'_size'];
      const grip = document.createElement('span');
      grip.className = 'dp-grip';
      stage.append(grip);
      layer.updateBox = () => {
        const a = Math.min(+w.max, Math.max(+w.min, +w.value));
        const b = Math.min(+h.max, Math.max(+h.min, +h.value));
        layer.box = {x:a,y:b};
        x.max = width-a;
        y.max = height-b;
        if (+x.value > +x.max) x.value = x.max;
        if (+y.value > +y.max) y.value = y.max;
        layer.style.left = 100*x.value/width+'%';
        layer.style.top = 100*y.value/height+'%';
        layer.style.width = 100*a/width+'%';
        layer.style.height = 100*b/height+'%';
        grip.hidden = layer.hidden || !layer.classList.contains('ot-selected');
        grip.style.left = 100*(+x.value+a)/width+'%';
        grip.style.top = 100*(+y.value+b)/height+'%';
      };
      new MutationObserver(layer.updateBox).observe(layer,{attributeFilter:['class']});
      let origin;
      grip.onpointerdown = e => {
        if (!e.isPrimary || e.button !== 0) return;
        e.preventDefault();
        grip.setPointerCapture(e.pointerId);
        origin = {x:e.clientX,y:e.clientY,w:+w.value,h:+h.value,font:+font?.value};
      };
      grip.onpointermove = e => {
        if (!origin || !grip.hasPointerCapture(e.pointerId)) return;
        const rect = stage.getBoundingClientRect();
        const dx = (e.clientX-origin.x)*width/rect.width;
        const dy = (e.clientY-origin.y)*height/rect.height;
        const fit = (input,value,max) => Math.round(Math.max(+input.min, Math.min(max,value)));
        if (w === h) {
          w.value = fit(w, origin.w+(Math.abs(dx)>Math.abs(dy)?dx:dy), Math.min(width-x.value,height-y.value));
        } else {
          w.value = fit(w, origin.w+dx, width-x.value);
          h.value = fit(h, origin.h+dy, height-y.value);
          font.value = fit(font,origin.font*h.value/Math.max(1,origin.h),+font.max);
        }
        w.dispatchEvent(new Event('input',{bubbles:true}));
      };
      grip.onlostpointercapture = () => { origin = null; };
    }
    const resize = () => {
      if (layer.updateBox) layer.updateBox();
      else layer.style.width = 100 * layer.naturalWidth / width + '%';
    };
    layer.addEventListener('load', resize);
    if (layer.complete) resize();
    place(layer);
    let start;
    function beginDrag(e) {
      if (!e.isPrimary || e.button !== 0) return;
      if (layer.updateBox && !window.fabric) {
        layers.forEach(item=>item.classList.toggle('ot-selected',item===layer));
      }
      layer.setPointerCapture(e.pointerId);
      start = {id:e.pointerId, x:e.clientX, y:e.clientY, left:+x.value, top:+y.value};
      form.querySelector('[data-panel="' + key + '"]').open = true;
    }
    layer.addEventListener('pointerdown', beginDrag);
    layer.addEventListener('qa-drag', event => beginDrag(event.detail));
    layer.addEventListener('pointermove', e => {
      if (!start || e.pointerId !== start.id) return;
      const rect = stage.getBoundingClientRect();
      x.value = align(layer, 'x', width, rect.width, start.left + (e.clientX-start.x)*width/rect.width, e.altKey);
      y.value = align(layer, 'y', height, rect.height, start.top + (e.clientY-start.y)*height/rect.height, e.altKey);
      place(layer);
    });
    layer.addEventListener('lostpointercapture', () => { start = null; guides.x.hidden = guides.y.hidden = true; });
  }

  async function refresh() {
    pending = new AbortController();
    const data = new FormData(form);
    data.delete('overlays');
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
    const original = image.getAttribute('src');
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
    if (field.name?.endsWith('_visible')) { layers.forEach(place); return; }
    if (!field.closest('.qa-fields') && !(fields.panel && ['name','heading_text'].includes(field.name))) return;
    layers.forEach(place);
    if (/_[xy]$/.test(field.name)) return;
    clearTimeout(timer);
    pending?.abort();
    timer = setTimeout(refresh, 200);
  });
})();
