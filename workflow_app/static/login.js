const form = document.querySelector('#login-form');
const error = document.querySelector('#login-error');
const button = document.querySelector('#sign-in');
const show = document.querySelector('#show-password');

show.addEventListener('click', () => {
  const visible = form.password.type === 'password';
  form.password.type = visible ? 'text' : 'password';
  show.textContent = visible ? 'Hide' : 'Show';
  show.setAttribute('aria-pressed', String(visible));
  form.password.focus();
});

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  error.hidden = true;
  form.password.removeAttribute('aria-invalid');
  // Browsers offer to save a password only from a password field.
  form.password.type = 'password';
  button.disabled = true;
  button.textContent = 'Signing in…';
  try {
    const response = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password: form.password.value }) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Could not sign in');
    location.reload();
  } catch (cause) {
    error.textContent = cause instanceof TypeError ? 'Workbench could not be reached. Check your connection and try again.' : cause.message;
    error.hidden = false;
    form.password.setAttribute('aria-invalid', 'true');
    form.password.select();
    button.disabled = false;
    button.textContent = 'Sign in';
  }
});
