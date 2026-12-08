document.querySelectorAll('[data-award-selector]').forEach(form => {
  const select = form.querySelector('select');
  const navigate = () => { if (select.value) window.location.assign(select.value); };
  select.addEventListener('change', navigate);
  form.addEventListener('submit', event => { event.preventDefault(); navigate(); });
});
document.querySelectorAll('[data-password-toggle]').forEach(button => {
  button.addEventListener('click', () => {
    const input = document.getElementById(button.getAttribute('aria-controls'));
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    button.setAttribute('aria-pressed', String(show));
    button.setAttribute('aria-label', show ? 'Ocultar contraseña' : 'Mostrar contraseña');
  });
});
