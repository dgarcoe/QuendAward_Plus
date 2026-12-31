(() => {
  const box = document.querySelector('[data-backup-check]');
  if (!box) return;
  const input = box.querySelector('input');
  const result = box.querySelector('output');
  const hashes = new Set(JSON.parse(document.getElementById('backup-hashes').textContent));
  input.addEventListener('change', async () => {
    const file = input.files[0];
    result.textContent = file ? box.dataset.busy : '';
    if (!file) return;
    try {
      if (await file.slice(0, 5).text() !== 'PGDMP') {
        if (input.files[0] === file) result.textContent = box.dataset.invalid;
        return;
      }
      const bytes = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
      const hash = Array.from(new Uint8Array(bytes), n => n.toString(16).padStart(2, '0')).join('');
      if (input.files[0] === file) {
        result.textContent = (hashes.has(hash) ? box.dataset.match : box.dataset.unknown) + ' · SHA-256 ' + hash;
      }
    } catch {
      if (input.files[0] === file) result.textContent = box.dataset.error;
    }
  });
})();
