'use strict';

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const icon = (name, cls = 'icon') => `<svg class="${cls}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;

const KIND_VIEWS = { inspirations: 'inspiration', resources: 'resource', tools: 'tool', prompts: 'prompt', notes: 'note' };
const VIEWS = { everything: 'Everything', inbox: 'Inbox', inspirations: 'Inspirations', tools: 'Tools', resources: 'Resources', prompts: 'Prompts', notes: 'Notes', projects: 'Projects', workflow: 'My workflow', skills: 'Skills', archive: 'Archive' };
const KIND_LABEL = { resource: 'Resource', tool: 'Tool', prompt: 'Prompt', note: 'Note', inspiration: 'Inspiration' };
const KIND_ICON = { resource: 'link', tool: 'wrench', prompt: 'message-square', note: 'file-text', inspiration: 'image' };
const EDITABLE_KINDS = Object.keys(KIND_LABEL);
const kindView = (kind) => Object.keys(KIND_VIEWS).find((view) => KIND_VIEWS[view] === kind);

function viewFromHash() {
  const value = location.hash.slice(1).split('/')[0];
  return Object.hasOwn(VIEWS, value) ? value : 'everything';
}

/* A link such as #tools/<id> opens that item. My workflow and Skills use the second part themselves. */
async function openItemFromHash() {
  const [view, id] = location.hash.slice(1).split('/');
  if (view === 'settings') {
    history.replaceState(null, '', '#' + state.view);
    openSettings(id);
    return;
  }
  if (!id || showsSkills() || !Object.hasOwn(VIEWS, view)) return;
  history.replaceState(null, '', '#' + view);
  try {
    const entry = await api('/api/entries/' + encodeURIComponent(id));
    if (entry.kind === 'inspiration' && entry.image_url && !(view === 'inbox')) await openViewer(id);
    else prepareEntryForm(entry);
  } catch (error) { toast(error.message); }
}

/* Android's Share menu opens /share with the link in the address. */
async function saveShared() {
  const params = new URLSearchParams(location.search);
  const shared = Object.fromEntries(['title', 'text', 'url'].map((name) => [name, params.get(name) || '']));
  history.replaceState(null, '', '/#inbox');
  state.view = 'inbox';
  try {
    await api('/api/capture', { method: 'POST', body: JSON.stringify(shared) });
    toast('Saved to Inbox');
  } catch (error) {
    const words = [shared.url, shared.text, shared.title].filter(Boolean).join('\n');
    state.captureDrafts.note = { content: words };
    openCapture();
    $('#capture-error').textContent = error.message + '. Nothing was saved yet.';
    $('#capture-error').hidden = false;
  }
}

const state = {
  view: 'everything',
  csrf: '',
  meta: { kinds: {}, statuses: {}, stats: {}, counts: {}, tags: [], folders: [], projects: [] },
  entries: [],
  total: 0,
  filters: { project: '', tag: '', q: '' },
  captureKind: null,
  captureDrafts: {},
  uploadQueue: [],
  uploadAssets: new WeakMap(),
  viewerId: null,
  uploading: false,
  openProject: '',
  flow: null,
  skill: null,
  appearance: { ...document.documentElement.dataset, hue: Number(document.documentElement.dataset.hue) },
};

/* ---------- utilities ---------- */

/* The toast is a popover, so it also shows above an open dialog. */
function toast(message, action) {
  const node = $('#toast');
  node.replaceChildren(message);
  if (action) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = action.label;
    button.addEventListener('click', () => { node.hidePopover(); action.run(); });
    node.append(button);
  }
  node.hidePopover();
  node.showPopover();
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => node.hidePopover(), action ? 7000 : 4200);
}

/* Read out by screen readers. Everyone else sees the page itself change. */
function status(text) {
  $('#connection-status').textContent = text;
}

function applyAppearance(appearance) {
  state.appearance = appearance;
  Object.assign(document.documentElement.dataset, appearance);
  for (const name of ['mode', 'hue', 'tint']) {
    for (const button of $$(`#settings-dialog [data-${name}]`)) {
      const active = button.dataset[name] === String(appearance[name]);
      button.classList.toggle('active', active);
      button.setAttribute('aria-pressed', String(active));
    }
  }
  paintBrowserBar();
}

function paintBrowserBar() {
  $('meta[name="theme-color"]').content = getComputedStyle(document.body).backgroundColor;
}
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', paintBrowserBar);

async function saveAppearance(patch) {
  const previous = { ...state.appearance };
  applyAppearance({ ...previous, ...patch });
  try {
    const data = await api('/api/preferences', { method: 'PUT', body: JSON.stringify(state.appearance) });
    applyAppearance(data.appearance);
  } catch (error) {
    applyAppearance(previous);
    toast(error.message);
  }
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body && !(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';
  if (options.method && options.method !== 'GET') headers['X-CSRF-Token'] = state.csrf;
  const response = await fetch(path, { ...options, headers, credentials: 'same-origin' });
  if (response.status === 401) {
    location.reload();
    throw new Error('Your session ended. Sign in again.');
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || 'The request could not be completed');
  return data;
}

function listFrom(value) {
  return String(value || '').split(',').map((item) => item.trim()).filter(Boolean);
}

function dateLabel(value) {
  if (!value) return '';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return '';
  return parsed.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}

function hostOf(url) {
  try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return ''; }
}

/* ---------- data ---------- */

async function loadMeta() {
  const data = await api('/api/meta');
  state.meta = data;
  syncProjectSelects();
  const counts = { ...data.counts, ...data.stats };
  for (const node of $$('[data-count]')) {
    const value = counts[node.dataset.count] || 0;
    node.textContent = value;
    node.hidden = value === 0;
  }
}

let entriesRequest = 0;
async function loadEntries(loadMore = false) {
  const request = ++entriesRequest;
  const searching = Boolean(state.filters.q);
  if (showsSkills() && !searching) {
    const flow = await api(skillsPath());
    const steps = [...(flow.steps || []), ...flow.groups.flatMap((group) => group.skills)];
    if (!steps.length) {
      if (request === entriesRequest) { state.flow = flow; state.skill = null; }
      return;
    }
    const chosen = steps.find((step) => encodeURIComponent(step.skill) === location.hash.split('/')[1]);
    const skill = { ...(chosen || steps[0]), chosen: Boolean(chosen) };
    Object.assign(skill, await api('/api/skills/' + encodeURIComponent(skill.skill)));
    if (request !== entriesRequest) return;
    state.flow = flow;
    state.skill = skill;
    return;
  }
  if (state.view === 'projects' && !state.openProject && !searching) {
    state.entries = [];
    state.hasMore = false;
    return;
  }
  const desired = Math.max(250, state.entries.length + (loadMore ? 250 : 0));
  const params = new URLSearchParams({ limit: '250' });
  if (state.view === 'archive') params.set('archived', '1');
  // A search looks through everything, whichever view it starts from.
  if (searching) params.set('q', state.filters.q);
  else {
    if (KIND_VIEWS[state.view]) params.set('kind', KIND_VIEWS[state.view]);
    if (state.view === 'inbox') params.set('status', 'inbox');
    if (state.openProject) params.set('project', state.openProject);
  }
  if (state.filters.tag) params.set('tag', state.filters.tag);
  if (state.filters.project) params.set('project', state.filters.project);
  const data = await api('/api/entries?' + params.toString());
  const rows = [...data.entries];
  let hasMore = data.has_more;
  while (hasMore && rows.length < desired) {
    params.set('offset', rows.length);
    const next = await api('/api/entries?' + params.toString());
    if (!next.entries.length) break;
    rows.push(...next.entries);
    hasMore = next.has_more;
  }
  if (request !== entriesRequest) return;
  state.entries = [...new Map(rows.map(row => [row.id, row])).values()];
  state.total = data.total;
  state.hasMore = hasMore;
}

async function refresh() {
  status('Loading…');
  try {
    await Promise.all([loadMeta(), loadEntries()]);
    render();
    status('Ready');
  } catch (error) {
    showFailure(error);
  }
}

function showFailure(error) {
  const message = error instanceof TypeError ? 'Workbench could not be reached. Check your connection.' : error.message;
  status(message);
  if ($('#main').hasAttribute('aria-busy')) $('#page').innerHTML = `<div class="empty"><h1>This did not load</h1><p>${esc(message)}</p><div class="button-row"><button class="primary" data-action="reload">Try again</button></div></div>`;
  else toast(message, { label: 'Try again', run: refresh });
}

/* ---------- shell ---------- */

function render() {
  const { view } = state;
  const kind = KIND_VIEWS[view];
  const library = view === 'everything' || Boolean(kind);
  const searching = $('.shell').classList.contains('searching');
  document.title = VIEWS[view] + ' · Workbench';
  for (const button of $$('[data-view]')) setCurrent(button, button.dataset.tab === 'library' ? library && !searching : button.dataset.view === view && !(searching && button.closest('.tab-bar')));
  setCurrent($('[data-tab="search"]'), searching);
  setCurrent($('[data-tab="more"]'), !library && view !== 'inbox' && !searching);
  $('#kind-tabs').hidden = !library;
  const add = $('#add');
  add.dataset.action = kind === 'inspiration' ? 'upload' : kind ? 'new-entry' : 'capture';
  add.dataset.kind = kind || '';
  add.querySelector('span').textContent = kind ? 'Add ' + (ADD_LABEL[kind] || KIND_LABEL[kind].toLowerCase()) : 'Add';
  // Never overwrite what is being typed.
  if (document.activeElement !== $('#search')) $('#search').value = state.filters.q;
  const renderers = { inbox: renderInbox, workflow: renderFlow, skills: renderFlow, projects: renderProjects, resources: renderResources };
  $('#page').innerHTML = (state.filters.q ? renderSearch : renderers[view] || renderLibrary)();
  $('#main').removeAttribute('aria-busy');
  if (showsSkills()) wireFlowLinks();
}

const ADD_LABEL = { inspiration: 'screenshots', resource: 'link' };

function setCurrent(button, current) {
  button.classList.toggle('active', current);
  if (current) button.setAttribute('aria-current', 'page');
  else button.removeAttribute('aria-current');
}

function header(title, { count, text, actions = '', back = '' } = {}) {
  return `<div class="page-header"><div>${back}<h1>${esc(title)}${count ? `<small>${count}</small>` : ''}</h1>${text ? `<p>${esc(text)}</p>` : ''}</div>${actions ? `<div class="actions">${actions}</div>` : ''}</div>`;
}

function emptyState(glyph, title, text, actions = '', kind = '') {
  return `<div class="empty" data-kind="${kind}">${icon(glyph)}<h2>${esc(title)}</h2><p>${esc(text)}</p>${actions ? `<div class="button-row">${actions}</div>` : ''}</div>`;
}

function skeleton() {
  return '<div class="skeleton" aria-hidden="true">' + '<span></span>'.repeat(6) + '</div>';
}

function filters() {
  const { project, tag } = state.filters;
  const counts = new Map();
  for (const entry of state.entries) for (const name of entry.tags) counts.set(name, (counts.get(name) || 0) + 1);
  if (tag) counts.set(tag, Infinity);
  const tags = [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 8).map(([name]) => name);
  const projects = state.meta.projects.length && !state.openProject
    ? `<select id="project-filter" aria-label="Filter by project"><option value="">All projects</option>${state.meta.projects.map((name) => `<option value="${esc(name)}" ${name === project ? 'selected' : ''}>${esc(name)}</option>`).join('')}</select>` : '';
  if (!projects && !tags.length) return '';
  return `<div class="filters">${projects}${tags.map((name) => `<button type="button" class="tag ${name === tag ? 'active' : ''}" data-tag="${name === tag ? '' : esc(name)}" aria-pressed="${name === tag}">${esc(name)}${name === tag ? icon('x') : ''}</button>`).join('')}</div>`;
}

const noMatches = () => emptyState('search', 'Nothing matches', 'Try another word, project or tag.', '<button class="secondary" data-action="clear-filters">Clear filters</button>');
const loadMore = () => state.hasMore ? '<div class="load-more"><button type="button" class="secondary" data-action="load-more">Load more</button></div>' : '';

/* ---------- cards ---------- */

const kindTag = (kind) => `<span class="kind" data-kind="${kind}">${icon(KIND_ICON[kind])}${KIND_LABEL[kind]}</span>`;
const isPending = (entry) => state.meta.ai && ['pending', 'working'].includes(entry.enrichment_state);
const singleKind = () => state.filters.q ? '' : KIND_VIEWS[state.view];

function siteLogo(entry, cls) {
  const letter = (entry.title || hostOf(entry.url) || 'L').slice(0, 1).toUpperCase();
  if (entry.logo_url) return `<img class="${cls}" src="${esc(entry.logo_url)}" alt="" width="32" height="32" loading="lazy" data-fallback="${esc(letter)}">`;
  return `<span class="${cls}" aria-hidden="true">${entry.url ? esc(letter) : icon(KIND_ICON[entry.kind])}</span>`;
}

/* The start of an item's text. A note's Markdown marks and a repeated title would only be noise here. */
function excerpt(entry) {
  const text = entry.description || entry.excerpt || entry.summary || '';
  if (entry.kind !== 'note') return text.trim() === entry.title ? '' : text.slice(0, 420);
  const lines = text.split('\n').map((line) => line.replace(/^\s*(#{1,6}|>|[-*+]|\d+\.)\s+/, '').replace(/(\*\*|\*|`)(\S[^*`]*?)\1/g, '$2').trim()).filter(Boolean);
  if (lines[0] === entry.title) lines.shift();
  return lines.join('\n').slice(0, 420);
}

function card(entry) {
  const id = esc(entry.id);
  const title = `<strong>${esc(entry.title)}</strong>`;
  const isLink = ['resource', 'tool'].includes(entry.kind) && entry.url;
  const isShot = entry.kind === 'inspiration' && entry.image_url;
  const logo = isLink && !entry.image_url ? siteLogo(entry, 'site-logo') : '';
  const open = isLink
    ? `<a class="card-open" href="${esc(entry.url)}" target="_blank" rel="noopener noreferrer">${logo}${title}</a>`
    : `<button type="button" class="card-open" ${isShot ? 'data-viewer' : 'data-edit'}="${id}">${title}</button>`;
  const [width, height] = entry.image_size || [4, 3];
  const image = entry.image_url ? `<img class="card-image" src="${esc(entry.image_url)}" width="${width}" height="${height}" alt="" loading="lazy">` : '';
  const text = isShot ? '' : excerpt(entry);
  const meta = isPending(entry) ? 'Reading the page…' : [hostOf(entry.url), entry.project].filter(Boolean).join(' · ');
  const button = (attributes, glyph, label) => `<button type="button" class="icon-button" ${attributes} aria-label="${label} ${esc(entry.title)}" title="${label}">${icon(glyph)}</button>`;
  const actions = (entry.archived ? button(`data-action="restore" data-entry-id="${id}"`, 'undo', 'Restore') : '')
    + (entry.kind === 'prompt' ? button(`data-action="copy-prompt" data-entry-id="${id}"`, 'copy', 'Copy') : '')
    + (isLink || isShot ? button(`data-edit="${id}"`, 'pencil', 'Edit') : '');
  return `<article class="card" data-kind="${entry.kind}">${image}<div class="card-body">${singleKind() ? '' : kindTag(entry.kind)}${open}${text ? `<p class="card-text">${esc(text)}</p>` : ''}${meta ? `<p class="card-meta">${esc(meta)}</p>` : ''}</div>${actions ? `<div class="card-actions">${actions}</div>` : ''}</article>`;
}

function cardColumns() {
  const width = $('#page').clientWidth;
  if (width < 600) return singleKind() === 'inspiration' ? 2 : 1;
  return Math.max(2, Math.floor(width / 320));
}

/* Each card goes under the shortest column, so the newest items stay at the top. */
function cards(entries) {
  const columns = Array.from({ length: cardColumns() }, () => ({ height: 0, html: '' }));
  const width = $('#page').clientWidth / columns.length;
  for (const entry of entries) {
    const shortest = columns.reduce((a, b) => (b.height < a.height ? b : a));
    const [w, h] = entry.image_size || [1, 0];
    const lines = entry.kind === 'inspiration' ? 0 : Math.min(6, Math.ceil(excerpt(entry).length * 7.5 / width));
    shortest.html += card(entry);
    shortest.height += Math.min(440, width * h / w) + 90 + lines * 22;
  }
  return `<div class="cards" data-columns="${columns.length}">${columns.map((column) => `<div>${column.html}</div>`).join('')}</div>`;
}

new ResizeObserver(() => {
  const grid = $('.cards');
  if (grid && Number(grid.dataset.columns) !== cardColumns()) render();
}).observe($('#page'));

/* ---------- library views ---------- */

const addButton = (kind, label) => kind === 'inspiration' ? `<button class="primary" data-action="upload">${label}</button>` : `<button class="primary" data-action="new-entry" data-kind="${kind}">${label}</button>`;

function emptyView() {
  if (state.filters.project || state.filters.tag) return noMatches();
  if (state.view === 'archive') return emptyState('archive', 'Nothing archived', 'Archived items wait here until you restore them.');
  if (state.openProject) return emptyState('folder', 'Nothing in this project yet', 'Open any item and choose this project for it.');
  const kind = KIND_VIEWS[state.view];
  if (!kind) {
    const setup = state.meta.ai ? '' : '<button class="secondary" data-action="settings" data-section="ai">Choose an AI model</button>';
    return emptyState('grid', 'Your library starts here', 'Save a page from Chrome or your phone, or add something now. With an AI model, Workbench describes and sorts what you save.', `<button class="primary" data-action="capture">Add something</button><button class="secondary" data-action="settings" data-section="devices">Connect Chrome</button>${setup}`);
  }
  const text = {
    inspiration: ['Keep designs you like', 'Drop or paste a screenshot, or save a page from Chrome.', 'Add screenshots'],
    tool: ['Keep tools worth trying', 'A name is enough. Add a link and a note on what it is for.', 'Add tool'],
    prompt: ['Keep prompts that worked', 'They stay word for word, one click from your clipboard.', 'Add prompt'],
    note: ['Write something down', 'A thought does not need a title or a purpose.', 'Add note'],
  }[kind];
  return emptyState(KIND_ICON[kind], text[0], text[1], addButton(kind, text[2]), kind);
}

function renderLibrary() {
  const importer = state.view === 'notes' ? `<button class="secondary" data-action="import-notes">${icon('upload')}Import</button>` : '';
  const filtered = state.filters.project || state.filters.tag;
  const head = header(VIEWS[state.view], { count: state.total, actions: importer }) + (state.entries.length || filtered ? filters() : '');
  return head + (state.entries.length ? cards(state.entries) + loadMore() : emptyView());
}

function renderSearch() {
  const head = header(state.view === 'archive' ? 'Search the archive' : 'Search', { count: state.total });
  return head + (state.entries.length ? cards(state.entries) + loadMore() : emptyState('search', `Nothing for “${state.filters.q}”`, 'Try fewer or different words.'));
}

function linkStatus(entry) {
  if (isPending(entry)) return '<span>Reading the page…</span>';
  if (entry.enrichment_state !== 'failed') return '';
  return `<span>${esc(entry.enrichment_error)}</span><button type="button" class="text-button" data-action="retry-link" data-entry-id="${esc(entry.id)}">Try again</button>`;
}

function resourceRow(entry) {
  const title = entry.url ? `<a href="${esc(entry.url)}" target="_blank" rel="noopener noreferrer">${esc(entry.title)}</a>` : esc(entry.title);
  const description = entry.description || '';
  return `<article class="row" data-kind="resource" data-resource-id="${esc(entry.id)}">${siteLogo(entry, 'resource-logo site-logo')}<div><div class="row-title">${title}</div>${description ? `<p class="resource-description">${esc(description)}</p>` : ''}<div class="resource-meta"><span>${esc(hostOf(entry.url))}</span>${linkStatus(entry)}</div></div><button type="button" class="icon-button" data-edit="${esc(entry.id)}" aria-label="Edit ${esc(entry.title)}" title="Edit">${icon('pencil')}</button></article>`;
}

function renderResources() {
  const filtered = state.filters.project || state.filters.tag;
  const head = header('Resources', { count: state.total }) + (state.entries.length || filtered ? filters() : '');
  if (!state.entries.length) return head + (filtered ? noMatches() : emptyState('link', 'Save your first link', 'Paste an address. The title and description are filled in for you.', addButton('resource', 'Add link'), 'resource'));
  const groups = Map.groupBy(state.entries, (entry) => entry.project || '');
  const names = [...groups.keys()].sort((a, b) => a === '' ? 1 : b === '' ? -1 : a.localeCompare(b));
  return head + names.map((name, index) => {
    const rows = groups.get(name);
    return `<section class="resource-group" aria-labelledby="resource-group-${index}"><div class="resource-group-heading"><h2 id="resource-group-${index}">${esc(name || 'No project')}</h2><small>${rows.length}</small></div><div class="resource-links">${rows.map(resourceRow).join('')}</div></section>`;
  }).join('') + loadMore();
}

/* ---------- inbox ---------- */

/* An inspiration needs a screenshot and a resource needs a link. */
const kindsFor = (entry) => EDITABLE_KINDS.filter((kind) => kind === entry.kind || (kind === 'inspiration' ? entry.image_id : kind === 'resource' ? entry.url : true));

function inboxRow(entry) {
  const id = esc(entry.id);
  const picture = entry.image_url ? `<img class="row-thumb" src="${esc(entry.image_url)}" alt="" loading="lazy">` : siteLogo(entry, 'resource-logo site-logo');
  const title = entry.url ? `<a href="${esc(entry.url)}" target="_blank" rel="noopener noreferrer">${esc(entry.title)}</a>` : esc(entry.title);
  const text = excerpt(entry).slice(0, 220);
  // The item already carries the model's best guess, so that one comes first.
  const choices = [entry.kind, ...kindsFor(entry).filter((kind) => kind !== entry.kind)];
  const sort = isPending(entry)
    ? '<p class="sorting"><span class="spinner" aria-hidden="true"></span>Sorting…</p>'
    : `<div class="sort" role="group" aria-label="Move ${esc(entry.title)} to">${choices.map((kind) => `<button type="button" class="kind-option" data-kind="${kind}" data-sort="${id}">${icon(KIND_ICON[kind])}${VIEWS[kindView(kind)]}</button>`).join('')}</div>`;
  return `<article class="row" data-kind="${entry.kind}">${picture}<div><div class="row-title">${title}</div>${text ? `<p class="resource-description">${esc(text)}</p>` : ''}<div class="resource-meta"><span>${esc(hostOf(entry.url))}</span>${isPending(entry) ? '' : linkStatus(entry)}</div>${sort}</div><button type="button" class="icon-button" data-edit="${id}" aria-label="Edit ${esc(entry.title)}" title="Edit">${icon('pencil')}</button></article>`;
}

function renderInbox() {
  const head = header('Inbox', { text: state.entries.length ? 'Choose where each one belongs.' : '' });
  const notice = state.meta.ai ? '' : '<div class="notice"><p>Choose an AI model and Workbench describes and sorts these for you.</p><button class="secondary" data-action="settings" data-section="ai">Choose a model</button></div>';
  if (!state.entries.length) return head + emptyState('check', 'All sorted', 'New captures land here when Workbench is not sure where they belong.');
  return head + notice + `<div class="inbox">${state.entries.map(inboxRow).join('')}</div>` + loadMore();
}

async function sortEntry(button) {
  const entry = state.entries.find((row) => row.id === button.dataset.sort);
  const { kind } = button.dataset;
  const move = (version, change) => api('/api/entries/' + entry.id, { method: 'PATCH', body: JSON.stringify({ version, ...change }) });
  for (const node of button.parentNode.children) node.disabled = true;
  try {
    const saved = await move(entry.version, { kind, status: 'reference' });
    await refresh();
    toast('Moved to ' + VIEWS[kindView(kind)], {
      label: 'Undo',
      run: async () => {
        try { await move(saved.version, { kind: entry.kind, status: 'inbox' }); } catch (error) { toast(error.message); }
        await refresh();
      },
    });
  } catch (error) {
    toast(error.message);
    await refresh();
  }
}

/* ---------- my workflow and skills ---------- */

const showsSkills = () => ['workflow', 'skills'].includes(state.view);
const skillsPath = () => state.view === 'workflow' ? '/api/workflow' : '/api/skills';

/* The page already shows the last copy. This looks for a newer one on GitHub. */
async function checkGitHub() {
  const { view } = state;
  try {
    const latest = await api(skillsPath() + '?fetch');
    if (state.view === view && JSON.stringify(latest) !== JSON.stringify(state.flow)) await refresh();
  } catch { /* The last copy stays on screen. */ }
}

const FLOW = { width: 960, step: 152, stepHeight: 62, top: 46, option: 124, optionHeight: 54, optionTop: 148 };

function flowNode(step, x, y, width, height) {
  const current = step.skill === state.skill.skill;
  return `<a href="#${state.view}/${esc(step.skill)}" class="flow-node${step.optional ? ' is-optional' : ''}"${current ? ' aria-current="true"' : ''} aria-label="${esc(step.skill)}: ${esc(step.does)}${step.optional ? ' Optional.' : ''}"><rect x="${x}" y="${y}" width="${width}" height="${height}" rx="6"/><text x="${x + width / 2}" y="${y + height / 2 - 4}" class="flow-name">${esc(step.skill)}</text><text x="${x + width / 2}" y="${y + height / 2 + 15}" class="flow-short">${esc(step.short)}</text></a>`;
}

function flowDiagram(steps) {
  const { width, step, stepHeight, top, option, optionHeight, optionTop } = FLOW;
  const main = steps.filter((item) => !item.optional);
  const pitch = (width - 4 - step) / (main.length - 1);
  const left = (index) => 2 + index * pitch;
  const middle = (index) => left(index) + step / 2;
  const bottom = top + stepHeight;
  let lines = '';
  let nodes = '';
  let index = -1;
  for (const item of steps) {
    if (item.optional) {
      const x = (middle(index) + middle(index + 1) - option) / 2;
      const y = optionTop + optionHeight / 2;
      lines += `<path class="is-optional" d="M${middle(index) + 14} ${bottom}V${y}H${x - 7}" marker-end="url(#flow-arrow)"/><path class="is-optional" d="M${x + option} ${y}H${middle(index + 1) - 14}V${bottom + 7}" marker-end="url(#flow-arrow)"/>`;
      nodes += flowNode(item, x, optionTop, option, optionHeight);
      continue;
    }
    index += 1;
    if (index) lines += `<path d="M${left(index - 1) + step} ${top + stepHeight / 2}H${left(index) - 7}" marker-end="url(#flow-arrow)"/>`;
    if (item.repeats) lines += `<path d="M${middle(index) + 34} ${top}V${top - 18}H${middle(index) - 34}V${top - 7}" marker-end="url(#flow-arrow)"/><text x="${middle(index)}" y="${top - 27}" class="flow-short">${esc(item.repeats)}</text>`;
    nodes += flowNode(item, left(index), top, step, stepHeight);
  }
  return `<svg class="flow-diagram" viewBox="0 0 ${width} ${optionTop + optionHeight + 2}" role="group" aria-label="Workflow diagram"><defs><marker id="flow-arrow" viewBox="0 0 8 8" refX="1" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z"/></marker></defs><g class="flow-lines">${lines}</g>${nodes}<text x="2" y="${optionTop + optionHeight / 2 + 4}" class="flow-short flow-legend">Dashed steps are optional</text></svg>`;
}

function flowLink(step) {
  const note = step.optional ? 'Optional' : step.repeats;
  return `<a href="#${state.view}/${esc(encodeURIComponent(step.skill))}" class="flow-link"${step.skill === state.skill.skill && state.skill.chosen ? ' aria-current="true"' : ''}><strong>${esc(step.skill)}</strong><span>${esc(step.does)}</span>${note ? `<small>${esc(note)}</small>` : ''}</a>`;
}

function renderFlow() {
  const { flow, skill } = state;
  const own = state.view === 'skills';
  const title = VIEWS[state.view];
  const head = header(title, { text: own ? 'Instructions your agents can follow. Choose one to read it.' : 'From an idea to a finished feature. Choose a step to read its prompt.' });
  if (!skill) return head + '<div class="empty"><h2>No skills yet.</h2><p>Push a skill to one of your skills repositories and open this page again.</p></div>';
  const groups = flow.groups.map((group) => `<section><h2>${esc(group.title)}</h2>${group.skills.map(flowLink).join('')}</section>`).join('');
  const [main, ...extra] = skill.files;
  const files = extra.map((file) => `<details class="flow-file" data-file="${esc(file.name)}"><summary>${esc(file.name)}</summary><div class="flow-prompt md-preview">${file.html}</div></details>`).join('');
  const notice = flow.current ? '' : '<p class="flow-notice" role="status">GitHub could not be reached. This is the last copy.</p>';
  const steps = own ? '' : flowDiagram(flow.steps) + `<ol class="flow-list">${flow.steps.map((step) => `<li class="${step.optional ? 'is-optional' : ''}">${flowLink(step)}</li>`).join('')}</ol>`;
  const about = own ? `<p>${esc(skill.description)}</p>` : `<p>${esc(skill.does)}</p>${skill.description ? `<p class="description">When the agent uses it: ${esc(skill.description)}</p>` : ''}`;
  return `<div class="flow${own ? ' is-skills' : ''}${skill.chosen ? ' has-choice' : ''}"><div class="flow-map">${head}${notice}${steps}<div class="flow-groups">${groups}</div></div><article class="flow-reader" aria-labelledby="flow-title"><a class="flow-back" href="#${state.view}">${icon('arrow-left')} ${title}</a><h2 id="flow-title" tabindex="-1">${esc(skill.name)}</h2>${about}<div class="flow-prompt md-preview">${main.html}</div>${files}</article></div>`;
}

/* Links between a prompt's own files open that file here. Other relative links have no page on this site. */
function wireFlowLinks() {
  for (const link of $$('.flow-prompt a[href]')) {
    if (/^(https?|mailto):/.test(link.getAttribute('href'))) continue;
    const file = $$('.flow-file').find((node) => node.dataset.file === link.getAttribute('href'));
    link.removeAttribute('target');
    if (!file) { link.removeAttribute('href'); continue; }
    link.addEventListener('click', (event) => {
      event.preventDefault();
      file.open = true;
      file.scrollIntoView({ block: 'start' });
      file.querySelector('summary').focus({ preventScroll: true });
    });
  }
}

async function showStep() {
  await refresh();
  const wide = $('.flow-map')?.getClientRects().length > 0 && $('.flow-reader')?.getClientRects().length > 0;
  if (!wide) $('#main').scrollTop = 0;
  const target = wide ? $$('.flow-map a[aria-current]').find((node) => node.getClientRects().length) : $('#flow-title');
  target?.focus({ preventScroll: true });
}

/* ---------- projects ---------- */

function renderProjects() {
  if (state.openProject) {
    const back = `<button class="text-button back" data-action="close-project">${icon('arrow-left')}Projects</button>`;
    return header(state.openProject, { count: state.total, back }) + (state.entries.length ? filters() + cards(state.entries) + loadMore() : emptyView());
  }
  const names = state.meta.projects;
  const create = (cls) => `<button class="${cls}" data-action="new-project">${icon('plus')}New project</button>`;
  if (!names.length) return header('Projects') + emptyState('folder', 'No projects yet', 'A project keeps related items together, whatever their type.', create('primary'));
  const count = (number) => number === 1 ? '1 item' : (number || 0) + ' items';
  return header('Projects', { count: names.length, actions: create('secondary') }) + `<div class="project-grid">${names.map((name) => `<button class="project-card" data-project="${esc(name)}">${icon('folder')}<strong>${esc(name)}</strong><small>${count(state.meta.project_counts[name])}</small></button>`).join('')}</div>`;
}

/* ---------- dialogs ---------- */

function openDialog(selector) {
  const node = $(selector);
  if (!node.open) node.showModal();
}

function closeDialog(selector) {
  const node = $(selector);
  if (node.querySelector('form[data-saving="1"]') || (selector === '#upload-dialog' && state.uploading)) { toast('Saving. Please wait.'); return; }
  if (node.open) node.close();
}

function fillSelect(node, values, selected) {
  node.innerHTML = values.map(([value, label]) => `<option value="${esc(value)}" ${value === selected ? 'selected' : ''}>${esc(label)}</option>`).join('');
}

function projectSelect(id, selected = '') {
  const names = [...new Set([...state.meta.projects, selected].filter(Boolean))];
  return `<div class="field"><label for="${id}">Project</label><div class="project-picker"><select id="${id}" name="project" data-project-select>${projectOptions(names, selected)}</select><button type="button" class="secondary" data-action="new-project" data-project-target="${id}">New project</button></div></div>`;
}

function projectOptions(names, selected) {
  return '<option value="">No project</option>' + names.map(name => `<option value="${esc(name)}" ${name === selected ? 'selected' : ''}>${esc(name)}</option>`).join('');
}

function syncProjectSelects() {
  for (const node of $$('[data-project-select]')) {
    const names = [...new Set([...state.meta.projects, node.value].filter(Boolean))];
    node.innerHTML = projectOptions(names, node.value);
  }
}

function markdownSwitch() {
  return '<div class="segmented md-switch" role="group" aria-label="Note view"><button type="button" class="active" data-md-mode="write" aria-pressed="true">Write</button><button type="button" data-md-mode="preview" aria-pressed="false">Preview</button></div>';
}

function noteFields(prefix, value, preview) {
  const placeholder = 'Write or paste. Markdown works.';
  const textarea = `<textarea id="${prefix}-content" class="content-editor" name="content" rows="10" maxlength="200000" placeholder="${placeholder}" required aria-describedby="${prefix}-error">${esc(value.content || '')}</textarea>`;
  if (!preview) return `<div class="field"><label for="${prefix}-content">Note</label>${textarea}</div>`;
  return `<div class="field md-field"><div class="field-label-row"><label for="${prefix}-content">Note</label>${markdownSwitch()}</div>${textarea}<div class="md-preview" id="${prefix}-preview" role="region" aria-label="Rendered note" hidden></div></div>`;
}

let previewTicket = 0;

function setNotePane(mode, focus = true) {
  const content = $('#entry-content');
  const pane = $('#entry-preview');
  if (!content || !pane) return;
  const previewing = mode === 'preview';
  for (const button of $$('#entry-dialog [data-md-mode]')) {
    const active = button.dataset.mdMode === mode;
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', String(active));
  }
  content.hidden = previewing;
  pane.hidden = !previewing;
  if (!previewing) {
    previewTicket += 1;
    pane.innerHTML = '';
    if (focus) content.focus();
    return;
  }
  renderNotePreview(content.value);
}

async function renderNotePreview(source) {
  const pane = $('#entry-preview');
  const ticket = ++previewTicket;
  pane.innerHTML = '<p class="md-hint">Rendering…</p>';
  try {
    const data = await api('/api/notes/preview', { method: 'POST', body: JSON.stringify({ content: source }) });
    if (ticket !== previewTicket) return;
    pane.innerHTML = data.html.trim() ? data.html : '<p class="md-hint">This note is empty. Switch back to Write and add some text.</p>';
  } catch (error) {
    if (ticket !== previewTicket) return;
    pane.innerHTML = '';
    const note = document.createElement('p');
    note.className = 'md-hint';
    note.textContent = error.message;
    pane.appendChild(note);
  }
}

function captureFields(kind, prefix, value = {}, options = {}) {
  const input = (name, label, { required = false, placeholder = '', type = 'text', max = 240 } = {}) => `<div class="field"><label for="${prefix}-${name}">${label}</label><input id="${prefix}-${name}" name="${name}" type="${type}" value="${esc(value[name] || '')}" maxlength="${max}" placeholder="${placeholder}" ${required ? 'required' : ''} aria-describedby="${prefix}-error"></div>`;
  const body = (label, required = false, placeholder = '', rows = 8) => `<div class="field"><label for="${prefix}-content">${label}</label><textarea id="${prefix}-content" class="content-editor" name="content" rows="${rows}" maxlength="200000" placeholder="${placeholder}" ${required ? 'required' : ''} aria-describedby="${prefix}-error">${esc(value.content || '')}</textarea></div>`;
  // An item being edited shows every field, and its project sits beside them. A new one starts with only what it needs.
  const project = value.id ? '' : projectSelect(prefix + '-project', value.project);
  const details = (markup) => value.id ? markup : `<details class="more-fields"><summary>${icon('plus')}More details</summary>${markup}</details>`;
  if (kind === 'prompt') return body('Prompt', true, 'Paste or write your prompt.', 12);
  if (kind === 'note') return noteFields(prefix, value, options.preview) + details(input('title', 'Title (optional)', { placeholder: 'Taken from the first line if left blank' }) + project);
  if (kind === 'tool') return input('title', 'Tool name', { required: true, placeholder: 'e.g. Penpot' }) + input('url', 'Website (optional)', { type: 'url', placeholder: 'https://…', max: 4096 }) + body('What do you use it for? (optional)', false, 'A short note for yourself.', 3) + details(project + (value.id ? '' : `<div class="field"><label for="${prefix}-status">Your usage</label><select id="${prefix}-status" name="status">${Object.entries(state.meta.statuses).map(([key, label]) => `<option value="${key}" ${key === (value.status || 'inbox') ? 'selected' : ''}>${esc(label)}</option>`).join('')}</select></div>`));
  if (kind === 'resource') return input('url', 'Link', { required: true, type: 'url', placeholder: 'https://…', max: 4096 }) + details(input('title', 'Title (optional)', { placeholder: 'Filled in for you if left blank' }) + body('Description (optional)', false, 'How would this be useful to you? Leave blank to have it filled in.', 3) + project);
  return input('title', 'Screenshot name (optional)', { placeholder: 'A useful name for this screenshot' }) + project + body('Notes (optional)', false, '', 3) + details(input('url', 'Source website (optional)', { type: 'url', max: 4096, placeholder: 'https://…' }));
}

/* Where a saved item lives. AI can file an item wrongly, so every saved item can be moved. */
function filingFields(entry) {
  const image = entry.image_url ? `<img class="entry-image" src="${esc(entry.image_url)}" alt="Screenshot of ${esc(entry.title)}">` : '';
  const kinds = kindsFor(entry).map((kind) => `<label class="kind-option" data-kind="${kind}"><input type="radio" name="kind" value="${kind}" ${kind === entry.kind ? 'checked' : ''}>${icon(KIND_ICON[kind])}${KIND_LABEL[kind]}</label>`).join('');
  const statuses = Object.entries(state.meta.statuses).map(([value, label]) => `<option value="${value}" ${value === entry.status ? 'selected' : ''}>${esc(label)}</option>`).join('');
  return `<div class="entry-side">${image}<fieldset class="field"><legend>Type</legend><div class="kind-options">${kinds}</div></fieldset>${projectSelect('entry-project', entry.project)}<div class="field"><label for="entry-tags">Tags, separated by commas</label><input id="entry-tags" name="tags" value="${esc(entry.tags.join(', '))}" autocomplete="off"></div><div class="field"><label for="entry-status">${entry.kind === 'tool' ? 'Your usage' : 'Status'}</label><select id="entry-status" name="status">${statuses}</select></div></div>`;
}

function prepareEntryForm(entry, presetKind = 'note') {
  const kind = entry ? entry.kind : presetKind;
  if (!EDITABLE_KINDS.includes(kind)) return;
  const form = $('#entry-form');
  const value = entry ? { ...entry } : { project: state.filters.project || state.openProject };
  if (entry && kind === 'note' && !value.content) value.content = value.summary || value.title;
  if (entry && kind === 'resource' && !value.content) value.content = value.summary || '';
  form.dataset.kind = kind;
  form.dataset.entryId = entry ? entry.id : '';
  form.dataset.version = entry ? String(entry.version) : '';
  form.dataset.archived = entry && entry.archived ? '1' : '0';
  const label = kind === 'resource' ? 'link' : KIND_LABEL[kind].toLowerCase();
  $('#entry-dialog-title').textContent = `${entry ? 'Edit' : 'Add'} ${label}`;
  const fields = captureFields(kind, 'entry', value, { preview: kind === 'note' });
  $('#entry-fields').innerHTML = entry ? `<div class="entry-columns"><div>${fields}</div>${filingFields(entry)}</div>` : fields;
  if ($('#entry-content')) $('#entry-content').value = value.content || '';
  // A saved note opens to be read. A new one opens to be written.
  setNotePane(entry ? 'preview' : 'write', false);
  $('#entry-error').hidden = true;
  $('#entry-archive').hidden = !entry;
  $('#entry-archive').textContent = entry && entry.archived ? 'Restore' : 'Archive';
  $('#entry-download').hidden = !(entry && kind === 'note');
  $('#entry-submit').textContent = entry ? 'Save changes' : 'Save ' + label;
  openDialog('#entry-dialog');
  $('#entry-dialog').scrollTop = 0;
  // Editing starts with a choice, so the keyboard stays away until a field is chosen.
  if (!entry) $('#entry-fields input, #entry-fields textarea')?.focus();
}

function rememberCapture() {
  if (!state.captureKind) return;
  state.captureDrafts[state.captureKind] = Object.fromEntries(new FormData($('#capture-form')));
}

function selectCaptureKind(kind) {
  rememberCapture();
  state.captureKind = kind;
  for (const button of $$('#capture-types [data-capture-kind]')) button.setAttribute('aria-pressed', String(button.dataset.captureKind === kind));
  const value = state.captureDrafts[kind] || {};
  $('#capture-fields').innerHTML = captureFields(kind, 'capture', value);
  if ($('#capture-content')) $('#capture-content').value = value.content || '';
  $('#capture-error').hidden = true;
  $('#capture-submit').textContent = 'Save ' + (ADD_LABEL[kind] || KIND_LABEL[kind].toLowerCase());
  $('#capture-fields input, #capture-fields textarea')?.focus();
}

function openCapture() {
  if (!state.captureKind) selectCaptureKind(state.view === 'inspirations' ? 'note' : KIND_VIEWS[state.view] || 'note');
  openDialog('#capture-dialog');
  $('#capture-fields input, #capture-fields textarea')?.focus();
}

async function submitEntryForm(event, quick) {
  event.preventDefault();
  const form = event.target;
  if (form.dataset.saving === '1') return;
  const prefix = quick ? 'capture' : 'entry';
  const kind = quick ? state.captureKind : form.dataset.kind;
  const body = { kind, ...Object.fromEntries(new FormData(form)) };
  if (body.tags !== undefined) body.tags = listFrom(body.tags);
  const errorNode = $('#' + prefix + '-error');
  errorNode.hidden = true;
  if ((kind === 'note' || kind === 'prompt') && !body.content?.trim()) {
    errorNode.textContent = 'Write or paste your ' + kind + ' first.';
    errorNode.hidden = false;
    if (!quick && kind === 'note') setNotePane('write');
    $('#' + prefix + '-content').focus();
    return;
  }
  if (!form.reportValidity()) return;
  const id = quick ? '' : form.dataset.entryId;
  if (id) body.version = Number(form.dataset.version);
  form.dataset.saving = '1';
  const controls = [...form.querySelectorAll('input, textarea, select, button')];
  for (const control of controls) control.disabled = true;
  const submit = $('#' + prefix + '-submit');
  const label = submit.textContent;
  submit.textContent = 'Saving…';
  form.setAttribute('aria-busy', 'true');
  try {
    await api(id ? '/api/entries/' + id : '/api/entries', { method: id ? 'PATCH' : 'POST', body: JSON.stringify(body) });
    // Close directly only after the write succeeds. Failed writes retain every field.
    $('#' + prefix + '-dialog').close();
    if (quick) {
      delete state.captureDrafts[kind];
      state.captureKind = null;
      $('#capture-fields').innerHTML = '';
    }
    toast(KIND_LABEL[body.kind] + ' saved');
    await refresh();
  } catch (error) {
    errorNode.textContent = error.message;
    errorNode.hidden = false;
  } finally {
    form.dataset.saving = '0';
    form.removeAttribute('aria-busy');
    for (const control of controls) control.disabled = false;
    submit.textContent = label;
  }
}

async function openEntry(entryId) {
  const entry = await api('/api/entries/' + entryId);
  prepareEntryForm(entry);
}

/* ---------- actions ---------- */

function resetFilters() {
  state.filters = { project: '', tag: '', q: '' };
}

async function showView(view, hash = '#' + view) {
  const changed = view !== state.view;
  state.view = view;
  state.openProject = '';
  if (changed) state.entries = [];
  if (location.hash !== hash) history.replaceState(null, '', hash);
  resetFilters();
  $('.shell').classList.remove('searching');
  $('#search').blur();
  closeDialog('#more-dialog');
  await refresh();
  $('#main').scrollTop = 0;
  $('#kind-tabs .active')?.scrollIntoView({ block: 'nearest', inline: 'center' });
  if (showsSkills()) checkGitHub();
}

function confirmAction(title, message, acceptLabel) {
  $('#confirm-title').textContent = title;
  $('#confirm-message').textContent = message;
  $('#confirm-accept').textContent = acceptLabel || 'Discard';
  const dialog = $('#confirm-dialog');
  dialog.showModal();
  return new Promise((resolve) => {
    const finish = (value) => {
      dialog.close();
      $('#confirm-accept').removeEventListener('click', onAccept);
      $('#confirm-cancel').removeEventListener('click', onCancel);
      dialog.removeEventListener('cancel', onCancel);
      resolve(value);
    };
    const onAccept = () => finish(true);
    const onCancel = (event) => { if (event) event.preventDefault(); finish(false); };
    $('#confirm-accept').addEventListener('click', onAccept);
    $('#confirm-cancel').addEventListener('click', onCancel);
    dialog.addEventListener('cancel', onCancel);
  });
}

/* ---------- uploads ---------- */

function openUpload(files = []) {
  closeDialog('#capture-dialog');
  if (!state.uploadQueue.length) {
    $('#upload-project').value = state.filters.project || state.openProject || '';
    $('#upload-error').hidden = true;
  }
  if (files.length) queueFiles(files);
  else renderQueue();
  openDialog('#upload-dialog');
  $('#dropzone').focus();
}

function queueFiles(files) {
  if (state.uploading) return;
  const accepted = [...files].filter(file => file.size > 0 && file.size <= 25 * 1024 * 1024);
  const rejected = files.length - accepted.length;
  state.uploadQueue = state.uploadQueue.concat(accepted);
  renderQueue();
  if (rejected) {
    $('#upload-error').textContent = `Skipped ${rejected} ${rejected === 1 ? 'file' : 'files'}. Choose non-empty images up to 25 MiB each.`;
    $('#upload-error').hidden = false;
  }
}

function renderQueue() {
  const queue = state.uploadQueue;
  $('#upload-queue').innerHTML = queue.map((file, index) => `<div class="queue-item"><span>${esc(file.name)}</span><button type="button" class="text-button" data-queue-remove="${index}" ${state.uploading ? 'disabled' : ''} aria-label="Remove ${esc(file.name)}">Remove</button></div>`).join('');
  for (const node of $$('#upload-dialog input, #upload-dialog select, #upload-dialog button')) node.disabled = state.uploading;
  $('#upload-submit').disabled = !queue.length || state.uploading;
  $('#upload-submit').textContent = state.uploading ? 'Saving…' : queue.length === 1 ? 'Save screenshot' : `Save ${queue.length || ''} screenshots`;
}

async function submitUpload() {
  if (state.uploading || !state.uploadQueue.length) return;
  const project = $('#upload-project').value;
  state.uploading = true;
  $('#upload-dialog').setAttribute('aria-busy', 'true');
  $('#upload-error').hidden = true;
  renderQueue();
  let saved = 0;
  let currentFile;
  try {
    for (const file of [...state.uploadQueue]) {
      currentFile = file;
      let asset = state.uploadAssets.get(file);
      if (!asset) {
        const form = new FormData();
        form.append('file', file);
        asset = await api('/api/assets', { method: 'POST', body: form });
        state.uploadAssets.set(file, asset);
      }
      await api('/api/entries', {
        method: 'POST',
        body: JSON.stringify({ kind: 'inspiration', title: file.name.replace(/\.[^.]+$/, '').slice(0, 240), image_id: asset.id, project }),
      });
      saved += 1;
      state.uploadQueue = state.uploadQueue.filter(item => item !== file);
      renderQueue();
    }
    $('#upload-dialog').close();
    toast(saved === 1 ? 'Screenshot saved' : saved + ' screenshots saved');
    await showView('inspirations');
  } catch (error) {
    $('#upload-error').textContent = `${currentFile?.name || 'Upload'}: ${error.message}${saved ? ' Earlier screenshots were saved; retry saves only the remaining files.' : ''}`;
    $('#upload-error').hidden = false;
    if (saved) await refresh();
  } finally {
    state.uploading = false;
    $('#upload-dialog').removeAttribute('aria-busy');
    renderQueue();
  }
}

/* ---------- listeners ---------- */

$('#search').addEventListener('input', debounce(async event => {
  state.filters.q = event.target.value.trim();
  status('Searching…');
  try { await loadEntries(); render(); status(state.filters.q ? state.total + ' results' : 'Ready'); }
  catch (error) { showFailure(error); }
}, 220));

function openSearch() {
  $('.shell').classList.add('searching');
  render();
  $('#search').focus();
}

async function closeSearch() {
  $('.shell').classList.remove('searching');
  $('#search').blur();
  $('#search').value = '';
  const searched = state.filters.q;
  state.filters.q = '';
  if (searched) await refresh();
  else render();
}

async function copyPrompt(id) {
  try {
    // The browser accepts a promise here, so the copy still counts as part of the click.
    const text = api('/api/entries/' + id).then((entry) => new Blob([entry.content], { type: 'text/plain' }));
    await navigator.clipboard.write([new ClipboardItem({ 'text/plain': text })]);
    toast('Prompt copied');
  } catch { toast('The prompt could not be copied'); }
}

async function restoreEntry(id) {
  const entry = state.entries.find((row) => row.id === id);
  try {
    await api('/api/entries/' + id, { method: 'PATCH', body: JSON.stringify({ version: entry.version, archived: false }) });
    toast('Restored');
  } catch (error) { toast(error.message); }
  await refresh();
}

async function signOut() {
  try { await api('/api/auth/logout', { method: 'POST' }); } catch { /* The reload shows whether it worked. */ }
  location.reload();
}

function debounce(fn, wait) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

document.addEventListener('click', async (event) => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.dataset.view) {
    // Pressing the current tab again goes back to the top, as phone apps do.
    if (button.dataset.view === state.view && !state.filters.q && !state.openProject) $('#main').scrollTo({ top: 0, behavior: 'smooth' });
    await showView(button.dataset.view);
    return;
  }
  if (button.dataset.sort) { await sortEntry(button); return; }
  if (button.dataset.tag !== undefined) { state.filters.tag = button.dataset.tag; await loadEntries(); render(); return; }
  if (button.dataset.viewer) { await openViewer(button.dataset.viewer); return; }
  if (button.dataset.edit) { await openEntry(button.dataset.edit); return; }
  if (button.dataset.project) { state.openProject = button.dataset.project; await refresh(); $('#main').scrollTop = 0; return; }
  if (button.dataset.close) { closeDialog('#' + button.dataset.close); return; }
  if (button.dataset.mode) { await saveAppearance({ mode: button.dataset.mode }); return; }
  if (button.dataset.hue) {
    // A colour needs some strength to be visible.
    await saveAppearance({ hue: Number(button.dataset.hue), tint: state.appearance.tint === 'none' ? 'soft' : state.appearance.tint });
    return;
  }
  if (button.dataset.tint) { await saveAppearance({ tint: button.dataset.tint }); return; }
  if (button.dataset.copy) {
    await navigator.clipboard.writeText($('#' + button.dataset.copy).value);
    toast('Copied');
    return;
  }
  if (button.dataset.captureKind) { selectCaptureKind(button.dataset.captureKind); return; }
  if (button.dataset.queueRemove !== undefined) { state.uploadQueue.splice(Number(button.dataset.queueRemove), 1); renderQueue(); return; }
  if (button.dataset.mdMode) { setNotePane(button.dataset.mdMode); return; }

  const action = button.dataset.action;
  if (!action) return;
  if (action === 'upload') { openUpload(); return; }
  if (action === 'capture') { openCapture(); return; }
  if (action === 'search') { openSearch(); return; }
  if (action === 'close-search') { await closeSearch(); return; }
  if (action === 'more') { openDialog('#more-dialog'); return; }
  if (action === 'logout') { await signOut(); return; }
  if (action === 'reload') { button.disabled = true; await start(); return; }
  if (action === 'copy-prompt') { await copyPrompt(button.dataset.entryId); return; }
  if (action === 'restore') { button.disabled = true; await restoreEntry(button.dataset.entryId); return; }
  if (action === 'load-more') {
    button.disabled = true; button.textContent = 'Loading…';
    try { await loadEntries(true); render(); }
    catch (error) { button.disabled = false; button.textContent = 'Load more'; toast(error.message); }
    return;
  }
  if (action === 'retry-link') {
    button.disabled = true;
    try {
      await api('/api/entries/' + button.dataset.entryId + '/enrich', { method: 'POST', body: '{}' });
      await refresh();
    } catch (error) { button.disabled = false; toast(error.message); }
    return;
  }
  if (action === 'new-project') {
    $('#project-form').dataset.target = button.dataset.projectTarget || '';
    $('#project-form').reset();
    $('#project-error').hidden = true;
    openDialog('#project-dialog');
    $('#project-name').focus();
    return;
  }
  if (action === 'new-entry') { prepareEntryForm(null, button.dataset.kind || 'note'); return; }
  if (action === 'clear-filters') { resetFilters(); await refresh(); return; }
  if (action === 'close-project') { state.openProject = ''; state.entries = []; await refresh(); return; }
  if (action === 'import-notes') { $('#note-import').click(); return; }
});

document.addEventListener('change', async (event) => {
  const target = event.target;
  if (target.id === 'project-filter') { state.filters.project = target.value; await loadEntries(); render(); return; }
  if (target.id === 'upload-files') { queueFiles(target.files); target.value = ''; }
});

const pageArea = $('#main');
pageArea.addEventListener('dragover', (event) => {
  if ([...event.dataTransfer.types].includes('Files')) event.preventDefault();
});
pageArea.addEventListener('drop', (event) => {
  if (!event.dataTransfer.files.length) return;
  event.preventDefault();
  openUpload(event.dataTransfer.files);
});

$('#upload-submit').addEventListener('click', submitUpload);
$('#viewer-viewport').addEventListener('click', () => $('#viewer-dialog').classList.toggle('zoomed'));
$('#viewer-edit').addEventListener('click', async () => {
  const id = state.viewerId;
  closeDialog('#viewer-dialog');
  if (id) await openEntry(id);
});
$('#viewer-download').addEventListener('click', () => {
  if (state.viewerId) window.location.href = '/api/entries/' + state.viewerId + '/markdown';
});

async function openViewer(entryId) {
  const entry = await api('/api/entries/' + entryId);
  state.viewerId = entry.id;
  $('#viewer-dialog').classList.remove('zoomed');
  $('#viewer-title').textContent = entry.title;
  $('#viewer-viewport').innerHTML = `<img src="${esc(entry.image_url)}" alt="${esc(entry.title)}">`;
  $('#viewer-kind').innerHTML = kindTag(entry.kind);
  $('#viewer-meta').textContent = [entry.project, entry.tags.join(', '), 'Saved ' + dateLabel(entry.created_at)].filter(Boolean).join('\n');
  $('#viewer-about').textContent = entry.description;
  $('#viewer-about').hidden = !entry.description;
  $('#viewer-source').hidden = !entry.url;
  if (entry.url) $('#viewer-source').href = entry.url;
  $('#viewer-dialog').showModal();
}

const dropzone = $('#dropzone');
dropzone.addEventListener('dragover', (event) => { event.preventDefault(); dropzone.classList.add('dragging'); });
dropzone.addEventListener('dragleave', () => dropzone.classList.remove('dragging'));
dropzone.addEventListener('drop', (event) => {
  event.preventDefault();
  dropzone.classList.remove('dragging');
  queueFiles(event.dataTransfer.files);
});
document.addEventListener('paste', event => {
  if ($$('dialog[open]').some(dialog => dialog.id !== 'upload-dialog')) return;
  const files = [...(event.clipboardData?.items || [])].filter(item => item.kind === 'file').map(item => item.getAsFile()).filter(Boolean);
  if (files.length) { event.preventDefault(); openUpload(files); }
});
dropzone.addEventListener('keydown', event => {
  if (event.target !== dropzone || !['Enter', ' '].includes(event.key)) return;
  event.preventDefault();
  $('#upload-files').click();
});

$('#capture-form').addEventListener('submit', event => submitEntryForm(event, true));
$('#entry-form').addEventListener('submit', event => submitEntryForm(event, false));

$('#entry-download').addEventListener('click', () => {
  const id = $('#entry-form').dataset.entryId;
  if (id) window.location.href = '/api/entries/' + id + '/markdown';
});

$('#entry-archive').addEventListener('click', async () => {
  const form = $('#entry-form');
  const id = form.dataset.entryId;
  if (!id) return;
  const archived = form.dataset.archived === '1';
  if (!archived) {
    const proceed = await confirmAction('Archive this entry?', 'It moves out of your views and stays recoverable from the Archive.', 'Archive');
    if (!proceed) return;
  }
  try {
    await api('/api/entries/' + id, { method: 'PATCH', body: JSON.stringify({ version: Number(form.dataset.version), archived: !archived }) });
    closeDialog('#entry-dialog');
    toast(archived ? 'Restored' : 'Archived');
    await refresh();
  } catch (error) {
    $('#entry-error').textContent = error.message;
    $('#entry-error').hidden = false;
  }
});

function showSettingsSection(section) {
  for (const button of $$('[data-section].nav-item')) setCurrent(button, button.dataset.section === section);
  for (const panel of $$('[data-panel]')) panel.hidden = panel.dataset.panel !== section;
  $('.settings-panels').scrollTop = 0;
}

function openSettings(section) {
  closeDialog('#more-dialog');
  $('#capture-key-new').hidden = true;
  $('#capture-key-value').value = '';
  for (const node of $$('#settings-dialog .form-result')) node.textContent = '';
  showSettingsSection($(`[data-panel="${CSS.escape(section || '')}"]`) ? section : 'appearance');
  openDialog('#settings-dialog');
  $('.settings-nav .active').scrollIntoView({ block: 'nearest', inline: 'center' });
  loadCaptureKeys();
  loadModel();
}

document.addEventListener('click', (event) => {
  const button = event.target.closest('[data-action="settings"], .nav-item[data-section]');
  if (button?.dataset.action) openSettings(button.dataset.section);
  else if (button) showSettingsSection(button.dataset.section);
});

/* These hold no unsaved text, so a click beside them closes them. */
for (const dialog of $$('#more-dialog, #settings-dialog, #viewer-dialog')) {
  dialog.addEventListener('click', (event) => {
    const box = dialog.getBoundingClientRect();
    if (event.target === dialog && (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom)) dialog.close();
  });
}

function showModel(model) {
  $('#model-url').value = model.url || '';
  $('#model-name').value = model.name || '';
  $('#model-about').value = model.about || '';
  $('#model-key').value = '';
  $('#model-key').placeholder = model.has_key ? 'Saved. Leave empty to keep it.' : '';
  $('#model-remove').hidden = !model.configured;
}

async function loadModel() {
  try { showModel(await api('/api/model')); }
  catch (error) { $('#model-result').textContent = error.message; }
}

$('#model-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const result = $('#model-result');
  const body = JSON.stringify(Object.fromEntries(new FormData(event.target)));
  $('#model-save').disabled = true;
  result.textContent = 'Asking the model a test question…';
  try {
    const model = await api('/api/model', { method: 'PUT', body });
    showModel(model);
    result.textContent = model.reads_images ? 'Saved. This model reads screenshots.' : 'Saved. This model reads only text, so it sorts pages without looking at the screenshot.';
    await refresh();
  } catch (error) { result.textContent = error.message; }
  finally { $('#model-save').disabled = false; }
});

$('#model-remove').addEventListener('click', async () => {
  try {
    showModel(await api('/api/model', { method: 'DELETE' }));
    $('#model-result').textContent = 'AI is off. New captures wait in your Inbox.';
    await refresh();
  } catch (error) { $('#model-result').textContent = error.message; }
});

async function loadCaptureKeys() {
  try {
    const { keys } = await api('/api/capture-keys');
    $('#capture-keys').innerHTML = keys.map((key) => `<li>${icon('devices')}<span>${esc(key.name)}<small>Connected ${esc(dateLabel(key.created_at))}</small></span><button type="button" class="text-button" data-revoke-key="${esc(key.id)}" aria-label="Remove ${esc(key.name)}">Remove</button></li>`).join('');
  } catch (error) { $('#capture-key-result').textContent = error.message; }
}

$('#capture-keys').addEventListener('click', async (event) => {
  const button = event.target.closest('[data-revoke-key]');
  if (!button) return;
  button.disabled = true;
  try {
    await api('/api/capture-keys/' + button.dataset.revokeKey, { method: 'DELETE' });
    $('#capture-key-result').textContent = 'Removed. That device can no longer save here.';
  } catch (error) { $('#capture-key-result').textContent = error.message; }
  await loadCaptureKeys();
});

$('#capture-key-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.target;
  try {
    const { key } = await api('/api/capture-keys', { method: 'POST', body: JSON.stringify({ name: $('#capture-key-name').value }) });
    form.reset();
    $('#capture-key-new').hidden = false;
    $('#capture-key-origin').value = location.origin;
    $('#capture-key-value').value = key;
    $('#capture-key-result').textContent = '';
    await loadCaptureKeys();
  } catch (error) { $('#capture-key-result').textContent = error.message; }
});

$('#password-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const result = $('#password-result');
  const current = $('#current-password').value;
  const next = $('#new-password').value;
  if (next !== $('#confirm-password').value) {
    result.textContent = 'The new passwords do not match.';
    return;
  }
  try {
    const data = await api('/api/auth/password', { method: 'POST', body: JSON.stringify({ current_password: current, new_password: next }) });
    state.csrf = data.csrf;
    result.textContent = 'Password updated. Other sessions were signed out.';
    event.target.reset();
  } catch (error) {
    result.textContent = error.message;
  }
});

$('#import-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const file = $('#import-file').files[0];
  if (!file) return;
  const form = new FormData();
  form.append('file', file);
  try {
    const data = await api('/api/import', { method: 'POST', body: form });
    $('#import-result').textContent = `Imported ${data.imported}, skipped ${data.skipped}.`;
    await refresh();
  } catch (error) {
    $('#import-result').textContent = error.message;
  }
});

let lastSpaceAt = 0;
document.addEventListener('keydown', event => {
  const target = document.activeElement;
  const typing = target?.closest('input,textarea,select,[contenteditable=""],[contenteditable="true"],[role="textbox"]');
  const dialogOpen = Boolean($('dialog[open]'));
  const modified = event.metaKey || event.ctrlKey || event.altKey || event.shiftKey;
  if (event.isComposing || event.repeat || event.defaultPrevented || modified || typing || dialogOpen) { lastSpaceAt = 0; return; }
  if (event.key === ' ' && !target?.closest('button,a,summary,[role="button"]')) {
    const now = performance.now();
    if (lastSpaceAt && now - lastSpaceAt <= 450) {
      event.preventDefault();
      lastSpaceAt = 0;
      prepareEntryForm(null, 'resource');
    } else lastSpaceAt = now;
    return;
  }
  lastSpaceAt = 0;
  if (event.key === 'n') { event.preventDefault(); openCapture(); }
  if (event.key === '/') { event.preventDefault(); openSearch(); }
});
$('#search').addEventListener('keydown', (event) => {
  if (event.key === 'Escape') { event.preventDefault(); closeSearch(); }
  // On a phone, Enter puts the keyboard away so the results are visible.
  if (event.key === 'Enter') event.target.blur();
});
window.addEventListener('blur', () => { lastSpaceAt = 0; });

$('#note-import')?.addEventListener('change', async (event) => {
  const files = [...event.target.files];
  event.target.value = '';
  if (!files.length) return;
  const form = new FormData();
  for (const file of files) form.append('files', file);
  const project = state.filters.project || state.openProject;
  if (project) form.append('project', project);
  status('Importing…');
  try {
    const data = await api('/api/notes/import', { method: 'POST', body: form });
    const imported = data.imported === 1 ? 'Imported 1 note.' : `Imported ${data.imported} notes.`;
    const skipped = data.skipped.length
      ? ' Skipped ' + data.skipped.map(item => `${item.name} (${item.reason})`).join(', ') + '.'
      : '';
    toast(imported + skipped);
    await refresh();
  } catch (error) {
    toast(error.message);
  } finally {
    status('Ready');
  }
});

$('#project-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.target;
  if (form.dataset.saving === '1' || !form.reportValidity()) return;
  const error = $('#project-error');
  error.hidden = true;
  form.dataset.saving = '1';
  $('#project-submit').disabled = true;
  $('#project-submit').textContent = 'Creating…';
  try {
    const saved = await api('/api/projects', { method: 'POST', body: JSON.stringify({ name: $('#project-name').value.trim() }) });
    await loadMeta();
    const target = form.dataset.target ? $('#' + form.dataset.target) : null;
    if (target) {
      target.value = saved.name;
      target.dispatchEvent(new Event('change', { bubbles: true }));
    }
    $('#project-dialog').close();
    if (state.view === 'projects' && !state.openProject) render();
    target?.focus();
    toast('Project created');
  } catch (problem) {
    error.textContent = problem.message;
    error.hidden = false;
  } finally {
    form.dataset.saving = '0';
    $('#project-submit').disabled = false;
    $('#project-submit').textContent = 'Create project';
  }
});

for (const dialog of $$('#entry-dialog, #capture-dialog, #project-dialog, #upload-dialog')) {
  dialog.addEventListener('cancel', event => {
    if (dialog.querySelector('form[data-saving="1"]') || (dialog.id === 'upload-dialog' && state.uploading)) event.preventDefault();
  });
}

document.addEventListener('error', event => {
  if (!event.target.matches?.('img.site-logo')) return;
  const replacement = document.createElement('span');
  replacement.className = event.target.className;
  replacement.setAttribute('aria-hidden', 'true');
  replacement.textContent = event.target.dataset.fallback || 'L';
  event.target.replaceWith(replacement);
}, true);
setInterval(async () => {
  if (document.hidden || showsSkills() || $('dialog[open]') || document.activeElement === $('#search')) return;
  if (!state.meta.ai || !state.entries.some(entry => ['pending', 'working'].includes(entry.enrichment_state))) return;
  try { await Promise.all([loadMeta(), loadEntries()]); render(); } catch (_) { /* Keep saved content visible until a manual retry. */ }
}, 4000);

/* ---------- boot ---------- */

window.addEventListener('hashchange', async () => {
  const view = viewFromHash();
  if (view !== state.view) await showView(view, location.hash);
  else if (showsSkills()) showStep();
  await openItemFromHash();
});

async function start() {
  try {
    state.view = viewFromHash();
    $('#page').innerHTML = skeleton();
    $('#main').setAttribute('aria-busy', 'true');
    const session = await api('/api/session');
    state.csrf = session.csrf;
    if (location.pathname === '/share') await saveShared();
    await refresh();
    await openItemFromHash();
    if (showsSkills()) checkGitHub();
  } catch (error) {
    showFailure(error);
  }
}

applyAppearance(state.appearance);
start();
