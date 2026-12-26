'use strict';

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const icon = (name, cls = 'icon') => `<svg class="${cls}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;

const KIND_VIEWS = { resources: 'resource', tools: 'tool', prompts: 'prompt', notes: 'note' };
const VIEWS = ['inspirations', 'workflow', 'skills', 'resources', 'tools', 'prompts', 'notes', 'inbox', 'projects', 'archive'];

function viewFromHash() {
  const value = location.hash.slice(1).split('/')[0];
  return VIEWS.includes(value) ? value : 'inspirations';
}

/* A link such as #tools/<id> opens that item. My workflow and Skills use the second part themselves. */
async function openItemFromHash() {
  const [view, id] = location.hash.slice(1).split('/');
  if (!id || showsSkills() || !VIEWS.includes(view)) return;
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
    toast('Saved to Inbox.');
  } catch (error) {
    const words = [shared.url, shared.text, shared.title].filter(Boolean).join('\n');
    state.captureDrafts.note = { content: words };
    openCapture();
    $('#capture-error').textContent = error.message + '. Nothing was saved yet.';
    $('#capture-error').hidden = false;
  }
}
const EDITABLE_KINDS = ['resource', 'tool', 'prompt', 'note', 'inspiration'];
const KIND_LABEL = { inspiration: 'Inspiration', resource: 'Resource', tool: 'Tool', prompt: 'Prompt', note: 'Note' };

const state = {
  view: 'inspirations',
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
  appearance: { canvas: 'ink', sidebar: 'dim' },
};

/* ---------- utilities ---------- */

function toast(message) {
  const node = $('#toast');
  node.textContent = message;
  node.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { node.hidden = true; }, 4200);
}

function status(text, mode) {
  const node = $('#connection-status');
  node.textContent = text;
  node.className = 'connection-status' + (mode ? ' ' + mode : '');
}

function applyAppearance(appearance) {
  state.appearance = appearance;
  document.documentElement.dataset.canvas = appearance.canvas;
  document.documentElement.dataset.sidebar = appearance.sidebar;
  for (const button of $$('.swatch')) {
    const active = button.dataset.canvas ? button.dataset.canvas === appearance.canvas : button.dataset.sidebar === appearance.sidebar;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-checked', String(active));
  }
}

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

function activeKinds() {
  if (state.view === 'inspirations') return ['inspiration'];
  if (KIND_VIEWS[state.view]) return [KIND_VIEWS[state.view]];
  return null;
}

/* ---------- data ---------- */

async function loadMeta() {
  const data = await api('/api/meta');
  state.meta = data;
  syncProjectSelects();
  const counts = { ...data.counts };
  for (const node of $$('[data-count]')) {
    const key = node.dataset.count;
    const value = key === 'inbox' || key === 'archived' ? (data.stats[key] || 0) : (counts[key] || 0);
    node.textContent = value;
    node.classList.toggle('is-zero', value === 0);
  }
}

let entriesRequest = 0;
async function loadEntries(loadMore = false) {
  const request = ++entriesRequest;
  if (showsSkills()) {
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
  if (state.view === 'projects') {
    if (state.openProject) await loadProject(state.openProject);
    else state.entries = [];
    return;
  }
  const resourceView = state.view === 'resources';
  const desired = resourceView ? Math.max(250, state.entries.length + (loadMore ? 250 : 0)) : 250;
  const params = new URLSearchParams({ limit: '250' });
  const kinds = activeKinds();
  if (kinds) params.set('kind', kinds[0]);
  if (state.view === 'inbox') params.set('status', 'inbox');
  if (state.view === 'archive') params.set('archived', '1');
  if (state.filters.q) params.set('q', state.filters.q);
  if (state.filters.tag) params.set('tag', state.filters.tag);
  if (state.filters.project) params.set('project', state.filters.project);
  const data = await api('/api/entries?' + params.toString());
  const rows = [...data.entries];
  let hasMore = data.has_more;
  while (resourceView && hasMore && rows.length < desired) {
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
    $('#main').removeAttribute('aria-busy');
    status('Ready');
  } catch (error) {
    status('Failed', 'failed');
    toast(error.message);
  }
}

/* ---------- shell ---------- */

function render() {
  const labels = { inspirations: 'Inspirations', workflow: 'My workflow', skills: 'Skills', resources: 'Resources', prompts: 'Prompts', notes: 'Notes', tools: 'Tools', inbox: 'Inbox', projects: 'Projects', archive: 'Archive' };
  $('#crumb').textContent = labels[state.view];
  document.title = labels[state.view] + ' · Workbench';
  for (const button of $$('[data-view]')) button.classList.toggle('active', button.dataset.view === state.view);
  $('#search-box').hidden = showsSkills();
  $('#search').value = state.filters.q;
  const searchLabel = state.view === 'resources' ? 'Search titles and descriptions' : 'Search this view';
  $('#search').placeholder = searchLabel + '…';
  $('#search').setAttribute('aria-label', searchLabel);
  const renderers = { inspirations: renderInspirations, workflow: renderFlow, skills: renderFlow, projects: renderProjects, resources: renderResources };
  $('#page').innerHTML = (renderers[state.view] || renderList)();
  afterRender();
}

function header(title, description, actions) {
  return `<div class="page-header"><div><h1>${esc(title)}</h1><p>${esc(description)}</p></div><div class="actions">${actions || ''}</div></div>`;
}

function tagChips() {
  const counts = new Map();
  for (const entry of state.entries) for (const tag of entry.tags) counts.set(tag, (counts.get(tag) || 0) + 1);
  const tags = [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 10).map(([tag]) => tag);
  if (tags.length < 2) return '';
  const chips = tags.map((tag) => `<button class="tag ${state.filters.tag === tag ? 'active' : ''}" data-tag="${esc(tag)}" aria-pressed="${state.filters.tag === tag}">${esc(tag)}</button>`).join('');
  return `<div class="tags">${chips}</div>`;
}

function skeleton() {
  return '<div class="skeleton" aria-hidden="true"><span></span><span></span><span></span><span></span></div>';
}

function countLine(text) {
  return `<small class="result-count">${esc(text)}</small>`;
}

/* ---------- inspirations ---------- */

function shotCard(entry) {
  const path = entry.project || 'No project';
  const tags = entry.tags.length ? `<p class="shot-tags">${entry.tags.map((tag) => esc(tag)).join(', ')}</p>` : '';
  return `<article class="shot-card"><button class="shot-open" data-viewer="${esc(entry.id)}" aria-label="Open ${esc(entry.title)}"><img src="${esc(entry.image_url)}" alt="${esc(entry.title)}" loading="lazy"><div class="shot-meta"><div class="shot-title">${esc(entry.title)}</div><p class="shot-path">${esc(path)}</p>${tags}</div></button></article>`;
}

function renderInspirations() {
  const options = '<option value="">All projects</option>' + state.meta.projects.map(name => `<option value="${esc(name)}" ${name === state.filters.project ? 'selected' : ''}>${esc(name)}</option>`).join('');
  const filtered = state.filters.project || state.filters.tag || state.filters.q;
  const hint = 'Screenshots, saved as you find them.';
  const head = header('Inspirations', hint, state.entries.length || filtered ? `<button class="primary" data-action="upload">${icon('plus')} Add screenshots</button>` : '');
  const toolbar = state.meta.projects.length ? `<div class="toolbar"><select id="project-filter" aria-label="Filter by project">${options}</select>${filtered ? '<button class="text-button" data-action="clear-filters">Clear filters</button>' : ''}</div>` : '';
  if (!state.entries.length) {
    return head + toolbar + (filtered
      ? `<div class="empty"><h2>No matching screenshots.</h2><p>Choose another project or clear your search.</p><button class="secondary" data-action="clear-filters">Clear filters</button></div>`
      : `<div class="empty"><h2>Start with a screenshot.</h2><p>Drop a file or paste an image. Mac screenshots are welcome.</p><button class="primary" data-action="upload">${icon('plus')} Add screenshots</button></div>`);
  }
  return head + toolbar + `<div class="filter-line">${tagChips()}${countLine(state.total + (state.total === 1 ? ' screenshot' : ' screenshots'))}</div><div class="gallery">${state.entries.map(shotCard).join('')}</div>`;
}

function resourceRow(entry) {
  let host = '';
  try { host = new URL(entry.url).hostname.replace(/^www\./, ''); } catch (_) { /* Legacy entries may lack a URL. */ }
  const letter = (entry.title || host || 'L').slice(0, 1).toUpperCase();
  const logo = entry.logo_url
    ? `<img class="resource-logo" src="${esc(entry.logo_url)}" alt="" width="32" height="32" loading="lazy" data-fallback="${esc(letter)}">`
    : `<span class="resource-logo resource-logo-fallback" aria-hidden="true">${esc(letter)}</span>`;
  const description = entry.description || entry.summary || entry.content || '';
  const progress = state.meta.ai && ['pending', 'working'].includes(entry.enrichment_state) ? '<span class="resource-status">Checking link…</span>' : '';
  const kind = state.view === 'inbox' ? `<span>${esc(KIND_LABEL[entry.kind])}</span>` : '';
  const tags = entry.tags.length ? `<span>${entry.tags.map(esc).join(', ')}</span>` : '';
  const retry = entry.enrichment_state === 'failed' ? `<span>${esc(entry.enrichment_error)}</span><button type="button" class="text-button" data-action="retry-link" data-entry-id="${esc(entry.id)}">Retry analysis</button>` : '';
  const title = entry.url ? `<a href="${esc(entry.url)}" target="_blank" rel="noopener noreferrer">${esc(entry.title)}</a>` : `<strong>${esc(entry.title)}</strong>`;
  return `<article class="resource-row" data-resource-id="${esc(entry.id)}">${logo}<div class="resource-main"><div class="resource-title">${title}</div>${description ? `<p class="resource-description">${esc(description)}</p>` : ''}<div class="resource-meta">${kind}<span>${esc(host)}</span>${tags}${progress}${retry}</div></div><button type="button" class="resource-edit secondary" data-edit="${esc(entry.id)}" aria-label="Edit ${esc(entry.title)}">Edit</button></article>`;
}

function renderResources() {
  const head = header('Resources', 'Saved links, grouped by project.', `<button class="primary" data-action="new-entry" data-kind="resource" title="Press Space twice outside text fields">${icon('plus')} Add link</button>`);
  const options = '<option value="">All projects</option>' + state.meta.projects.map(name => `<option value="${esc(name)}" ${name === state.filters.project ? 'selected' : ''}>${esc(name)}</option>`).join('');
  const toolbar = `<div class="toolbar resource-toolbar">${state.meta.projects.length ? `<select id="project-filter" aria-label="Filter resources by project">${options}</select>` : ''}<span class="result-count" role="status">${state.total} ${state.total === 1 ? 'link' : 'links'}</span>${state.filters.q || state.filters.project ? '<button class="text-button" data-action="clear-filters">Clear filters</button>' : ''}</div>`;
  if (!state.entries.length) {
    const filtered = state.filters.q || state.filters.project;
    return head + toolbar + `<div class="empty"><h2>${filtered ? 'No matching links.' : 'Save your first link.'}</h2><p>${filtered ? 'Try another word or project. Search tolerates small spelling mistakes.' : 'Add a link. A missing title or description is filled in for you.'}</p></div>`;
  }
  const groups = new Map();
  for (const entry of state.entries) {
    const key = entry.project || '';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(entry);
  }
  const names = [...groups.keys()].sort((a, b) => a === '' ? 1 : b === '' ? -1 : a.localeCompare(b));
  const more = state.hasMore ? '<button type="button" class="secondary" data-action="more-resources">Load more links</button>' : '';
  return head + toolbar + names.map((name, index) => {
    const rows = groups.get(name);
    return `<section class="resource-group" aria-labelledby="resource-group-${index}"><div class="resource-group-heading"><h2 id="resource-group-${index}">${esc(name || 'No project')}</h2><small>${rows.length} ${rows.length === 1 ? 'link' : 'links'}</small></div><div class="resource-links">${rows.map(resourceRow).join('')}</div></section>`;
  }).join('') + more;
}

/* ---------- generic list ---------- */

function entryRow(entry) {
  if (entry.kind === 'resource' || (entry.kind === 'tool' && entry.url && state.view === 'inbox')) return resourceRow(entry);
  const thumb = entry.image_url ? `<img class="entry-thumb" src="${esc(entry.image_url)}" alt="" loading="lazy">` : '';
  const meta = entry.project;
  const summary = entry.summary || (entry.description || '').slice(0, 240);
  return `<button class="entry-row" data-edit="${esc(entry.id)}">${thumb}<span class="entry-kind">${esc(KIND_LABEL[entry.kind] || entry.kind)}</span><span class="entry-main"><strong>${esc(entry.title)}</strong>${summary ? `<p>${esc(summary)}</p>` : ''}${meta ? `<p>${esc(meta)}</p>` : ''}</span><span class="entry-date">${esc(dateLabel(entry.updated_at))}</span></button>`;
}

function renderList() {
  const config = {
    resources: { title: 'Resources', description: 'Links and references worth keeping.', action: 'resource', empty: 'Save a link when you find one. A title is optional.' },
    prompts: { title: 'Prompts', description: 'Wording you reuse.', action: 'prompt', empty: 'Keep the prompts that worked, with the wording intact.' },
    notes: { title: 'Notes', description: 'Thoughts that do not need a home yet.', action: 'note', empty: 'Capture a thought. It does not need a title or a purpose.', import: 'Import .md' },
    tools: { title: 'Tools', description: 'Software you are evaluating or using.', action: 'tool', empty: 'Add a tool you are trying, with a note on what it is for.' },
    inbox: { title: 'Inbox', description: 'Everything you captured, before you decided where it belongs.', action: 'capture', empty: 'Capture something small. Sorting can happen later.' },
    archive: { title: 'Archive', description: 'Kept, not deleted. Restore anything from its editor.', action: '', empty: 'Archived items appear here and can be restored at any time.' },
  }[state.view];
  const actions = config.action === 'capture'
    ? `<button class="primary" data-action="capture">Quick capture</button>`
    : config.action ? `<button class="primary" data-action="new-entry" data-kind="${config.action}">${icon('plus')} Add ${KIND_LABEL[config.action].toLowerCase()}</button>` : '';
  const importer = config.import ? `<button class="secondary" data-action="import-notes">${icon('upload')} ${esc(config.import)}</button>` : '';
  if (!state.entries.length) {
    const cta = config.action === 'capture'
      ? `<button class="primary" data-action="capture">Quick capture</button>`
      : config.action ? `<button class="primary" data-action="new-entry" data-kind="${config.action}">${icon('plus')} Add ${KIND_LABEL[config.action].toLowerCase()}</button>` : '';
    return header(config.title, config.description, importer) + `<div class="empty"><h2>${esc(config.title)} is empty.</h2><p>${esc(config.empty)}</p>${cta}${importer}</div>`;
  }
  const head = header(config.title, config.description, importer + actions);
  const filterLine = tagChips() || state.total ? `<div class="filter-line">${tagChips()}${countLine(state.total + (state.total === 1 ? ' item' : ' items'))}</div>` : '';
  return head + filterLine + `<div class="entry-list">${state.entries.map(entryRow).join('')}</div>`;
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
  const title = own ? 'Skills' : 'My workflow';
  const head = header(title, own ? 'Instructions your agents can follow. Choose one to read it.' : 'From an idea to a finished feature. Choose a step to read its prompt.');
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
    const head = header(state.openProject, 'Saved together, across every type.', `<button class="secondary" data-action="close-project">${icon('arrow-left')} All projects</button>`);
    return head + (state.entries.length ? `<div class="entry-list">${state.entries.map(entryRow).join('')}</div>` : `<div class="empty"><h2>This project is empty.</h2><p>Choose it from a note, tool, resource or screenshot's project dropdown.</p></div>`);
  }
  const names = state.meta.projects;
  const head = header('Projects', 'One place to group related material.', names.length ? `<button class="primary" data-action="new-project">${icon('plus')} New project</button>` : '');
  if (!names.length) return head + `<div class="empty"><h2>No projects yet.</h2><p>Create one here. It will be available in your project dropdowns.</p><button class="primary" data-action="new-project">${icon('plus')} New project</button></div>`;
  return head + `<div class="project-grid">${names.map(name => `<button class="project-card" data-project="${esc(name)}"><strong>${esc(name)}</strong><small>${state.meta.project_counts[name] || 0} items</small></button>`).join('')}</div>`;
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
  return `<div class="field"><label for="${id}">Project (optional)</label><div class="project-picker"><select id="${id}" name="project" data-project-select>${projectOptions(names, selected)}</select><button type="button" class="secondary" data-action="new-project" data-project-target="${id}">New project</button></div></div>`;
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
  const placeholder = 'Write or paste your note. Markdown renders in Preview.';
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
  const details = (markup) => `<details class="optional-details"><summary>Optional details</summary><div class="details-fields">${markup}</div></details>`;
  if (kind === 'prompt') return body('Prompt', true, 'Paste or write your prompt.', 12);
  if (kind === 'note') return noteFields(prefix, value, options.preview) + details(input('title', 'Title (optional)', { placeholder: 'Taken from the first line if left blank' }) + projectSelect(prefix + '-project', value.project));
  if (kind === 'tool') return input('title', 'Tool name', { required: true, placeholder: 'e.g. Penpot' }) + input('url', 'Website (optional)', { type: 'url', placeholder: 'https://…', max: 4096 }) + body('What do you use it for? (optional)', false, 'A short note for yourself.', 3) + details(projectSelect(prefix + '-project', value.project) + (value.id ? '' : `<div class="field"><label for="${prefix}-status">Your usage</label><select id="${prefix}-status" name="status">${Object.entries(state.meta.statuses).map(([key, label]) => `<option value="${key}" ${key === (value.status || 'inbox') ? 'selected' : ''}>${esc(label)}</option>`).join('')}</select></div>`));
  if (kind === 'resource') return input('url', 'Link', { required: true, type: 'url', placeholder: 'https://…', max: 4096 }) + details(input('title', 'Title (optional)', { placeholder: 'Filled in for you if left blank' }) + body('Description (optional)', false, 'How would this be useful to you? Leave blank to have it filled in.', 3) + projectSelect(prefix + '-project', value.project));
  return input('title', 'Screenshot name (optional)', { placeholder: 'A useful name for this screenshot' }) + projectSelect(prefix + '-project', value.project) + body('Notes (optional)', false, '', 3) + details(input('url', 'Source website (optional)', { type: 'url', max: 4096, placeholder: 'https://…' }));
}

/* Where a saved item lives. AI can file an item wrongly, so every saved item can be moved. */
function filingFields(entry) {
  const kinds = EDITABLE_KINDS.filter((kind) => kind === entry.kind || (kind === 'inspiration' ? entry.image_id : kind === 'resource' ? entry.url : true));
  const select = (name, label, options, selected) => `<div class="field"><label for="entry-${name}">${label}</label><select id="entry-${name}" name="${name}">${options.map(([value, text]) => `<option value="${esc(value)}" ${value === selected ? 'selected' : ''}>${esc(text)}</option>`).join('')}</select></div>`;
  const status = select('status', entry.kind === 'tool' ? 'Your usage' : 'Status', Object.entries(state.meta.statuses), entry.status);
  return `<details class="optional-details" ${state.view === 'inbox' ? 'open' : ''}><summary>Type, tags and status</summary><div class="details-fields">${select('kind', 'Type', kinds.map((kind) => [kind, KIND_LABEL[kind]]), entry.kind)}<div class="field"><label for="entry-tags">Tags, separated by commas</label><input id="entry-tags" name="tags" value="${esc(entry.tags.join(', '))}" autocomplete="off"></div>${status}</div></details>`;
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
  $('#entry-fields').innerHTML = captureFields(kind, 'entry', value, { preview: kind === 'note' }) + (entry ? filingFields(entry) : '');
  if ($('#entry-content')) $('#entry-content').value = value.content || '';
  setNotePane('write', false);
  $('#entry-error').hidden = true;
  $('#entry-archive').hidden = !entry;
  $('#entry-archive').textContent = entry && entry.archived ? 'Restore' : 'Archive';
  $('#entry-download').hidden = !(entry && kind === 'note');
  $('#entry-submit').textContent = entry ? 'Save changes' : 'Save ' + label;
  openDialog('#entry-dialog');
  $('#entry-fields input, #entry-fields textarea')?.focus();
}

function rememberCapture() {
  if (!state.captureKind) return;
  state.captureDrafts[state.captureKind] = Object.fromEntries(new FormData($('#capture-form')));
}

function selectCaptureKind(kind) {
  rememberCapture();
  state.captureKind = kind;
  for (const button of $$('#capture-types button')) {
    button.classList.toggle('active', button.dataset.captureKind === kind);
    button.setAttribute('aria-pressed', String(button.dataset.captureKind === kind));
  }
  const value = state.captureDrafts[kind] || {};
  $('#capture-fields').innerHTML = captureFields(kind, 'capture', value);
  if ($('#capture-content')) $('#capture-content').value = value.content || '';
  $('#capture-error').hidden = true;
  $('#capture-submit').textContent = 'Save ' + KIND_LABEL[kind].toLowerCase();
  $('#capture-fields input, #capture-fields textarea')?.focus();
}

function openCapture() {
  if (!state.captureKind) selectCaptureKind('note');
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
    toast(KIND_LABEL[body.kind] + ' saved.');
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
  state.view = view;
  state.openProject = '';
  if (location.hash !== hash) history.replaceState(null, '', hash);
  resetFilters();
  $('#sidebar').classList.remove('open');
  $('#sidebar-backdrop').hidden = true;
  $('#menu-toggle').setAttribute('aria-expanded', 'false');
  await refresh();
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
  $('#upload-submit').textContent = state.uploading ? 'Saving…' : queue.length ? `Save ${queue.length} screenshot${queue.length === 1 ? '' : 's'}` : 'Save screenshots';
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
    toast(saved === 1 ? 'Screenshot saved.' : saved + ' screenshots saved.');
    state.view = 'inspirations';
    if (location.hash !== '#inspirations') history.replaceState(null, '', '#inspirations');
    await refresh();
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

function afterRender() {
  if (state.filters.q) $('#search').value = state.filters.q;
  if (showsSkills()) wireFlowLinks();
}

$('#search').addEventListener('input', debounce(async event => {
  state.filters.q = event.target.value.trim();
  $('#page').setAttribute('aria-busy', 'true');
  status('Searching…');
  try { await loadEntries(); render(); status('Ready'); }
  catch (error) { status('Search failed', 'failed'); toast(error.message); }
  finally { $('#page').removeAttribute('aria-busy'); }
}, 220));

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
  if (button.dataset.view) { await showView(button.dataset.view); return; }
  if (button.dataset.tag !== undefined) { state.filters.tag = button.dataset.tag; await loadEntries(); render(); return; }
  if (button.dataset.viewer) { await openViewer(button.dataset.viewer); return; }
  if (button.dataset.edit) { await openEntry(button.dataset.edit); return; }
  if (button.dataset.project) { state.openProject = button.dataset.project; await loadProject(button.dataset.project); render(); return; }
  if (button.dataset.close) { closeDialog('#' + button.dataset.close); return; }
  if (button.dataset.canvas) { await saveAppearance({ canvas: button.dataset.canvas }); return; }
  if (button.dataset.sidebar) { await saveAppearance({ sidebar: button.dataset.sidebar }); return; }
  if (button.dataset.captureKind) { selectCaptureKind(button.dataset.captureKind); return; }
  if (button.dataset.queueRemove !== undefined) { state.uploadQueue.splice(Number(button.dataset.queueRemove), 1); renderQueue(); return; }
  if (button.dataset.mdMode) { setNotePane(button.dataset.mdMode); return; }

  const action = button.dataset.action;
  if (!action) return;
  if (action === 'upload') { openUpload(); return; }
  if (action === 'capture') { openCapture(); return; }
  if (action === 'more-resources') {
    button.disabled = true; button.textContent = 'Loading…';
    try { await loadEntries(true); render(); }
    catch (error) { button.disabled = false; button.textContent = 'Load more links'; toast(error.message); }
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
  if (target.id === 'upload-files') { queueFiles(target.files); target.value = ''; return; }
  if (target.id === 'import-file' ) return;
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
$('#viewer-zoom').addEventListener('click', () => $('#viewer-dialog').classList.toggle('zoomed'));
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
  const bits = [entry.project || 'No project'];
  if (entry.tags.length) bits.push(entry.tags.join(', '));
  bits.push(dateLabel(entry.updated_at));
  $('#viewer-meta').textContent = bits.join(' · ');
  $('#viewer-about').textContent = entry.description;
  $('#viewer-about').hidden = !entry.description;
  $('#viewer-source').hidden = !entry.url;
  if (entry.url) $('#viewer-source').href = entry.url;
  $('#viewer-dialog').showModal();
}

async function loadProject(name) {
  const params = new URLSearchParams({ limit: '250', project: name });
  if (state.filters.q) params.set('q', state.filters.q);
  const data = await api('/api/entries?' + params.toString());
  state.entries = data.entries;
  state.total = data.total;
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
    toast(archived ? 'Restored.' : 'Archived.');
    await refresh();
  } catch (error) {
    $('#entry-error').textContent = error.message;
    $('#entry-error').hidden = false;
  }
});

$('#settings-dialog').addEventListener('click', (event) => {
  if (event.target.closest('[data-close]')) closeDialog('#settings-dialog');
});

$('#settings').addEventListener('click', () => {
  $('#capture-key-new').hidden = true;
  $('#capture-key-value').value = '';
  $('#capture-key-result').textContent = '';
  $('#model-result').textContent = '';
  openDialog('#settings-dialog');
  loadCaptureKeys();
  loadModel();
});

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
    $('#capture-keys').innerHTML = keys.map((key) => `<li><span>${esc(key.name)}<small>${esc(dateLabel(key.created_at))}</small></span><button type="button" class="text-button" data-revoke-key="${esc(key.id)}" aria-label="Revoke ${esc(key.name)}">Revoke</button></li>`).join('');
  } catch (error) { $('#capture-key-result').textContent = error.message; }
}

$('#capture-keys').addEventListener('click', async (event) => {
  const button = event.target.closest('[data-revoke-key]');
  if (!button) return;
  button.disabled = true;
  try {
    await api('/api/capture-keys/' + button.dataset.revokeKey, { method: 'DELETE' });
    $('#capture-key-result').textContent = 'Key revoked.';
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
    $('#capture-key-value').value = key;
    $('#capture-key-value').select();
    $('#capture-key-result').textContent = '';
    await loadCaptureKeys();
  } catch (error) { $('#capture-key-result').textContent = error.message; }
});

$('#capture-key-copy').addEventListener('click', async () => {
  await navigator.clipboard.writeText($('#capture-key-value').value);
  $('#capture-key-result').textContent = 'Key copied.';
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

$('#logout').addEventListener('click', async () => {
  try { await api('/api/auth/logout', { method: 'POST' }); } catch (error) { /* ignore */ }
  location.reload();
});

$('#quick-capture').addEventListener('click', openCapture);
$('#menu-toggle').addEventListener('click', () => {
  const sidebar = $('#sidebar');
  const open = sidebar.classList.toggle('open');
  $('#sidebar-backdrop').hidden = !open;
  $('#menu-toggle').setAttribute('aria-expanded', String(open));
});
$('#sidebar-backdrop').addEventListener('click', () => {
  $('#sidebar').classList.remove('open');
  $('#sidebar-backdrop').hidden = true;
  $('#menu-toggle').setAttribute('aria-expanded', 'false');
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
  if (event.key === '/') { event.preventDefault(); $('#search').focus(); }
  if (event.key === 'Escape' && $('#sidebar').classList.contains('open')) { $('#sidebar').classList.remove('open'); $('#sidebar-backdrop').hidden = true; }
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
  status('Importing…', 'busy');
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
    toast('Project ready.');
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
  if (!event.target.matches?.('img.resource-logo')) return;
  const replacement = document.createElement('span');
  replacement.className = 'resource-logo resource-logo-fallback';
  replacement.setAttribute('aria-hidden', 'true');
  replacement.textContent = event.target.dataset.fallback || 'L';
  event.target.replaceWith(replacement);
}, true);
setInterval(async () => {
  if (document.hidden || !['resources', 'inbox'].includes(state.view) || $('dialog[open]') || document.activeElement === $('#search')) return;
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

(async function boot() {
  try {
    state.view = viewFromHash();
    applyAppearance({ canvas: document.documentElement.dataset.canvas || 'ink', sidebar: document.documentElement.dataset.sidebar || 'dim' });
    $('#page').innerHTML = skeleton();
    $('#main').setAttribute('aria-busy', 'true');
    const session = await api('/api/session');
    state.csrf = session.csrf;
    if (location.pathname === '/share') await saveShared();
    await refresh();
    await openItemFromHash();
    if (showsSkills()) checkGitHub();
  } catch (error) {
    status('Failed', 'failed');
    toast(error.message);
  }
})();
