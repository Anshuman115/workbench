import { call, settings } from './api.js';

const $ = (id) => document.getElementById(id);
const saved = await settings();
$('origin').value = saved.origin;
$('key').value = saved.key;

$('form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const result = $('result');
  result.classList.remove('failed');
  try {
    const { origin, protocol, hostname } = new URL($('origin').value);
    // Chrome only shows the permission question right after a click, so nothing may be awaited before it.
    const allowed = await chrome.permissions.request({ origins: [`${protocol}//${hostname}/*`] });
    if (!allowed) throw new Error('Chrome needs your permission to reach this address.');
    result.textContent = 'Connecting…';
    const next = { origin, key: $('key').value.trim() };
    await call('/api/capture/check', {}, next);
    await chrome.storage.local.set(next);
    result.textContent = 'Connected. You can close this page.';
  } catch (error) {
    result.classList.add('failed');
    result.textContent = error.message;
  }
});
