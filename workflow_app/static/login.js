const form = document.querySelector('#login-form');
const error = document.querySelector('#login-error');
const button = document.querySelector('#sign-in');
try { document.documentElement.dataset.theme = localStorage.getItem('workflow-theme') || 'system'; } catch {}
form.addEventListener('submit', async event => {
  event.preventDefault();
  error.hidden = true;
  button.disabled = true;
  button.textContent = 'Signing in…';
  try {
    const response = await fetch('/api/auth/login', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({password: form.password.value})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Could not sign in');
    form.password.value = '';
    location.replace('/');
  } catch (cause) {
    error.textContent = cause.message || 'Connection failed. Please try again.';
    error.hidden = false;
    button.disabled = false;
    button.textContent = 'Sign in';
  }
});
