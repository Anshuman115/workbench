/* Saving happens here, not in the popup, so closing the popup never cancels a save. */
import { call, settings } from './api.js';

const saving = new Map();

/* Runs inside the page. */
function readPage() {
  const meta = (...names) => names.map((name) => document.querySelector(`meta[property="${name}"], meta[name="${name}"]`)?.content).find(Boolean) || '';
  const icons = [...document.querySelectorAll('link[rel~="icon"], link[rel="apple-touch-icon"]')].map((link) => link.href).filter((href) => /^https?:/.test(href) && href.length <= 4096);
  const main = document.querySelector('article, main, [role="main"]')?.innerText || '';
  const body = document.body?.innerText || '';
  return {
    selection: String(getSelection()).trim(),
    page: {
      description: meta('og:description', 'description').slice(0, 2000),
      text: (main.length > 500 ? main : body).slice(0, 20000),
      icons: [...icons.slice(0, 5), new URL('/favicon.ico', location.href).href],
    },
  };
}

async function look(tab) {
  try {
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: readPage });
    return result;
  } catch {
    // Chrome keeps extensions out of some pages, such as PDFs and its own store. The link and title still save.
    return { selection: '', page: { description: '', text: '', icons: [] } };
  }
}

async function screenshot(tab) {
  try {
    const image = await chrome.tabs.captureVisibleTab(tab.windowId, { format: 'jpeg', quality: 85 });
    return await (await fetch(image)).blob();
  } catch {
    return null;
  }
}

async function save(tab, ai) {
  const [{ selection, page }, image] = await Promise.all([look(tab), screenshot(tab)]);
  const form = new FormData();
  form.append('data', JSON.stringify({ url: tab.url, title: tab.title || '', selection, ai, ...(ai ? { page } : {}) }));
  if (image) form.append('screenshot', image, 'page.jpg');
  const item = await call('/api/capture', { method: 'POST', body: form });
  await chrome.storage.session.set({ ['tab' + tab.id]: { url: tab.url, selection, id: item.id } });
  return item;
}

/* Opening the popup again on the same page shows what was saved instead of saving it twice. */
async function open(tab, { ai = true, again = false } = {}) {
  const { origin, key } = await settings();
  if (!origin || !key) return { setup: true };
  if (!/^https?:/.test(tab.url || '')) return { refused: 'Only web pages can be saved.' };
  if (saving.has(tab.id)) return saving.get(tab.id);
  const work = (async () => {
    try {
      const last = (await chrome.storage.session.get('tab' + tab.id))['tab' + tab.id];
      if (!again && last?.url === tab.url) {
        const { selection } = await look(tab);
        if (!selection || selection === last.selection) return { item: await call('/api/capture/' + last.id), earlier: true };
      }
      return { item: await save(tab, ai) };
    } catch (error) {
      return { error: error.message };
    }
  })();
  saving.set(tab.id, work);
  try {
    return await work;
  } finally {
    saving.delete(tab.id);
  }
}

chrome.runtime.onMessage.addListener((message, _sender, respond) => {
  if (message.type !== 'open') return false;
  open(message.tab, message).then(respond);
  return true;
});

chrome.runtime.onInstalled.addListener(({ reason }) => {
  chrome.contextMenus.create({ id: 'without-ai', title: 'Save to Workbench without AI', contexts: ['action', 'page', 'selection'] });
  if (reason === 'install') chrome.runtime.openOptionsPage();
});

chrome.contextMenus.onClicked.addListener((_info, tab) => {
  open(tab, { ai: false, again: true });
  // The popup joins the save that is already running.
  chrome.action.openPopup({ windowId: tab.windowId }).catch(() => {});
});

chrome.tabs.onRemoved.addListener((tabId) => chrome.storage.session.remove('tab' + tabId));
