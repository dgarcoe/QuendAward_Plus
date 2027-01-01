// The verified PREVIEW endpoint returns both faces in one JPEG. Never put
// the callsign, date or CSRF token in a URL. Keep the manual preview as fallback.
(() => {
  if (!window.IntersectionObserver || !window.fetch) return;
  let queue = Promise.resolve();
  let stopped = false;
  async function load(card) {
    if (stopped || !card.isConnected) return;
    const form = card.querySelector('form[data-download-position]');
    const body = new FormData(form);
    body.set('format', 'PREVIEW');
    const response = await fetch(form.action, {method:'POST', body, cache:'no-store', redirect:'error'});
    if (response.status === 429 || response.status === 503) stopped = true;
    if (!response.ok || response.headers.get('Content-Type') !== 'image/jpeg') return;
    const faces = card.querySelector('.qsl-faces');
    const url = URL.createObjectURL(await response.blob());
    try {
      await Promise.all([...faces.querySelectorAll('img')].map(img => {
        img.src = url;
        return img.decode();
      }));
      faces.hidden = false;
    } finally {
      URL.revokeObjectURL(url);
    }
  }
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      observer.unobserve(entry.target);
      queue = queue.then(() => load(entry.target)).catch(() => {});
    }
  });
  document.querySelectorAll('.qsl-design').forEach(card => observer.observe(card));
})();
