(() => {
  for (const box of document.querySelectorAll('[data-art]')) {
    const face = box.dataset.art;
    const image = document.getElementById(face === 'front' ? 'qa-front' : 'qa-art');
    const stage = image.closest('.ot-front, #qa-stage');
    if (!stage) continue;
    const field = name => box.querySelector('[name="'+face+'_bg_'+name+'"]');
    const fit = field('fit'), color = field('color'), zoom = field('zoom');
    const x = field('x'), y = field('y');
    const move = box.querySelector('[data-move-art]');
    const width = face === 'paper' ? 2100 : 1650;
    const height = face === 'paper' ? 1485 : 1050;
    image.classList.add('art-source');
    let start;
    function moving(active) {
      stage.classList.toggle('art-moving', active);
      move.setAttribute('aria-pressed', String(active));
      start = null;
    }
    function render() {
      const solid = fit.value === 'solid';
      stage.style.backgroundColor = color.value;
      image.style.visibility = solid ? 'hidden' : 'visible';
      move.disabled = solid;
      if (solid) moving(false);
      if (face === 'paper') {
        stage.classList.toggle('with-panel', !solid && box.closest('form').elements.panel.checked);
      }
      if (!image.naturalWidth || solid) return;
      const factor = Math.min(500,Math.max(10,+zoom.value))/100;
      const scale = (fit.value === 'cover' ? Math.max : Math.min)(
        width/image.naturalWidth, height/image.naturalHeight);
      const w = (fit.value === 'stretch' ? width : image.naturalWidth*scale)*factor;
      const h = (fit.value === 'stretch' ? height : image.naturalHeight*scale)*factor;
      // Use a full-size element and scale it so even extreme aspect ratios stay clipped.
      image.style.setProperty('width','100%','important');
      image.style.height = '100%';
      image.style.left = (+x.value)+'%';
      image.style.top = (+y.value)+'%';
      image.style.transform = 'scale('+(w/width)+','+(h/height)+')';
    }
    move.onclick = () => moving(!stage.classList.contains('art-moving'));
    box.querySelector('[data-reset-art]').onclick = () => {
      fit.value = 'contain';
      color.value = face === 'paper' ? '#102337' : '#0b2037';
      zoom.value = 100;
      x.value = y.value = 0;
      moving(false);
      render();
    };
    box.addEventListener('input', render);
    box.closest('form').addEventListener('change', render);
    image.addEventListener('load', render);
    const stop = () => moving(false);
    box.closest('.qa-editor').addEventListener('click', event => {
      if (event.target.closest('.ot-base button, [data-list] button, .ot-toolbar button')) stop();
    });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') stop(); });
    stage.parentElement.addEventListener('pointerdown', e => {
      if (!stage.contains(e.target) || !stage.classList.contains('art-moving') ||
          !e.isPrimary || e.button !== 0) return;
      e.stopPropagation();
      e.preventDefault();
      stage.setPointerCapture(e.pointerId);
      start = {id:e.pointerId, left:+x.value, top:+y.value, x:e.clientX, y:e.clientY};
    },true);
    const clamp = value => Math.max(-100, Math.min(100, Math.round(value)));
    stage.addEventListener('pointermove', e => {
      if (!start || e.pointerId !== start.id) return;
      const rect = stage.getBoundingClientRect();
      x.value = clamp(start.left + 100*(e.clientX-start.x)/rect.width);
      y.value = clamp(start.top + 100*(e.clientY-start.y)/rect.height);
      render();
    });
    stage.addEventListener('lostpointercapture', () => { start = null; });
    render();
  }
})();
