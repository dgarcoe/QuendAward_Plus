(() => {
  const clock = document.querySelector('time[data-end]');
  if (clock) {
    const end = Date.parse(clock.dataset.end);
    const tick = () => {
      const remaining = Math.ceil((end - Date.now()) / 60000);
      if (!(remaining > 0)) {
        clock.hidden = true;
        return;
      }
      const days = Math.floor(remaining / 1440);
      const hours = Math.floor(remaining / 60) % 24;
      clock.querySelector('b').textContent = days + ' d ' + hours + ' h ' + remaining % 60 + ' min';
      clock.hidden = false;
      setTimeout(tick, 30000);
    };
    tick();
  }
  for (const image of document.querySelectorAll('.gallery .sample')) {
    const fallback = () => { image.hidden = true; image.style.display = 'none'; };
    image.addEventListener('error', fallback);
    if (image.complete && !image.naturalWidth) fallback();
  }
})();
