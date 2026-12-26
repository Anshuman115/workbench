import { call, settings } from './api.js';

const $ = (id) => document.getElementById(id);
const PLACE = { inspiration: 'Inspirations', tool: 'Tools', resource: 'Resources', prompt: 'Prompts', note: 'Notes' };
const POLL_EVERY = 1500;
const POLL_FOR = 90000;

const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
let item;
let earlier = false;
let choosing = false;
let waiting = 0;

function heading() {
  if (!item.in_inbox) return (earlier ? 'Already in ' : 'Saved to ') + PLACE[item.kind];
  if (item.pending) return Date.now() < waiting ? 'Saved. Sorting…' : 'Saved to Inbox. Still sorting, you can close this.';
  return 'In your Inbox. Where does it belong?';
}

function draw() {
  $('status').textContent = heading();
  $('item').hidden = false;
  $('title').textContent = item.title;
  $('description').textContent = item.description;
  $('description').hidden = !item.description;
  $('labels').textContent = [item.project, ...item.tags].filter(Boolean).join(' · ');
  $('labels').hidden = !$('labels').textContent;
  const undecided = item.in_inbox && !item.pending;
  $('open').hidden = false;
  $('change').hidden = choosing || undecided;
  $('again').hidden = !earlier;
  $('setup').hidden = true;
  $('choices').hidden = !(choosing || undecided);
  $('choices').replaceChildren(...item.choices.map((kind) => {
    const button = document.createElement('button');
    button.textContent = PLACE[kind];
    // In the Inbox a described item already carries the model's best guess.
    button.setAttribute('aria-pressed', String(kind === item.kind && (!item.in_inbox || item.described)));
    button.addEventListener('click', () => choose(kind));
    return button;
  }));
}

function fail(message) {
  $('status').textContent = message;
  $('status').classList.add('failed');
}

async function choose(kind) {
  for (const button of $('choices').children) button.disabled = true;
  try {
    item = await call('/api/capture/' + item.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ kind }) });
    choosing = false;
    earlier = false;
    draw();
  } catch (error) {
    draw();
    fail(error.message);
  }
}

async function poll() {
  const { id } = item;
  while (item.id === id && item.pending && Date.now() < waiting) {
    await new Promise((resolve) => setTimeout(resolve, POLL_EVERY));
    try {
      const next = await call('/api/capture/' + id);
      // Redrawing would take away a button that is about to be pressed.
      if (item.id === id && JSON.stringify(next) !== JSON.stringify(item)) { item = next; draw(); }
    } catch { /* The item is saved. The next try may work. */ }
  }
  draw();
}

async function start(again = false) {
  $('status').textContent = 'Saving…';
  $('status').classList.remove('failed');
  $('again').hidden = true;
  const result = await chrome.runtime.sendMessage({ type: 'open', tab: { id: tab.id, windowId: tab.windowId, url: tab.url, title: tab.title }, again });
  if (result.setup) {
    $('status').textContent = 'Connect the extension to your Workbench first.';
    $('setup').hidden = false;
    return;
  }
  if (result.error) {
    fail(result.error);
    $('again').textContent = 'Try again';
    $('again').hidden = false;
    return;
  }
  item = result.item;
  earlier = Boolean(result.earlier);
  choosing = false;
  $('again').textContent = 'Save again';
  waiting = Date.now() + POLL_FOR;
  draw();
  poll();
}

$('open').addEventListener('click', async () => {
  const { origin } = await settings();
  await chrome.tabs.create({ url: origin + item.path });
  window.close();
});
$('change').addEventListener('click', () => { choosing = true; draw(); $('choices').firstElementChild.focus(); });
$('again').addEventListener('click', () => start(true));
$('setup').addEventListener('click', () => { chrome.runtime.openOptionsPage(); window.close(); });

start();
