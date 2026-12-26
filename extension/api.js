export async function settings() {
  return chrome.storage.local.get({ origin: '', key: '' });
}

/* Calls Workbench with this device's key. Never sends the website's cookies. */
export async function call(path, options = {}, { origin, key } = {}) {
  if (!origin) ({ origin, key } = await settings());
  let response;
  try {
    response = await fetch(origin + path, { ...options, headers: { ...options.headers, Authorization: 'Bearer ' + key }, credentials: 'omit' });
  } catch {
    throw new Error('Workbench could not be reached. Check your connection.');
  }
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) throw new Error(data?.error || 'Workbench answered with an error (' + response.status + ').');
  return data;
}
