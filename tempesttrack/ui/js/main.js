// Frame of the application: navigation, pages by address, theme, keys and news from the background.

import { call } from './api.js';
import { empty, h, icon } from './dom.js';
import { CATEGORIES, KINDS, number, plural } from './format.js';
import { cards, changed, load, onChange, reload, store } from './store.js';
import { dashboard } from './pages/dashboard.js';
import { discover } from './pages/discover.js';
import { library } from './pages/library.js';
import { list, lists } from './pages/lists.js';
import { preview } from './pages/preview.js';
import { providers } from './pages/providers.js';
import { search } from './pages/search.js';
import { settings } from './pages/settings.js';
import { statistics } from './pages/statistics.js';
import { title } from './pages/title.js';
import { more, screen, tabs } from './phone.js';
import { tempestLook } from './tempest.js';

// A page is a function that gets a tool to show itself and returns what to do when the library changes.
const PAGES = { dashboard, lists, list, discover, search, statistics, providers, settings, title, preview, more };
for (const kind of Object.keys(KINDS)) PAGES[kind] = (view) => library(view, kind);

const header = document.getElementById('header');
const main = document.getElementById('main');
let update = null;
let turn = 0;
const places = new Map(); // where each address was scrolled to

function navigation(active) {
  const count = (kind) => cards(kind).length;
  const entries = [
    ['dashboard', 'dashboard', 'Dashboard'],
    ...store.settings.kinds.flatMap((kind) => [[kind, KINDS[kind].icon, KINDS[kind].name, count(kind)],
      // the categories of what is read, as their own pages, once the library has some
      ...(kind === 'manga' ? Object.keys(CATEGORIES).filter((name) => name !== 'manga')
        .map((name) => [`manga/${name}`, 'chevron_right', CATEGORIES[name].name, cards('manga').filter((card) => card.category === name).length, 'sub'])
        .filter((entry) => entry[3] > 0) : [])]),
    ['lists', 'format_list_bulleted', 'My Lists'], ['discover', 'explore', 'Discover'], ['statistics', 'bar_chart', 'Statistics'],
    ['providers', 'hub', 'Providers'], ['settings', 'settings', 'Settings'],
  ];
  const focused = document.activeElement?.closest('#nav a')?.getAttribute('href');
  document.getElementById('nav').replaceChildren(...entries.map(([page, symbol, name, amount, style]) =>
    h('a', { href: `#/${page}`, class: style ?? null, 'aria-current': page === active ? 'page' : null }, icon(symbol), name,
      amount !== undefined && h('span', { class: 'mono' }, number(amount)))));
  tabs(active);
  if (focused) document.querySelector(`#nav a[href="${focused}"]`)?.focus();
  document.getElementById('state').replaceChildren(
    h('div', { class: 'mono' }, h('span', {}, 'Local DB'), h('span', { class: store.settings.online ? 'good' : 'warm' }, store.settings.online ? 'OFFLINE READY' : 'OFFLINE ONLY')),
    h('div', { class: 'mono faint' }, plural(cards().length, 'title'), store.account && h('span', { class: 'accent' }, 'AniList')));
}

function appearance() {
  const root = document.documentElement.dataset;
  const wanted = store.settings.theme;
  root.theme = wanted === 'system' ? (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark') : wanted;
  root.size = store.settings.card_size;
  root.motion = store.settings.motion ? 'on' : 'off';
  const tempest = wanted === 'tempest';
  document.getElementById('ornaments').hidden = !store.settings.ornaments || tempest;
  tempestLook(tempest, store.settings.ornaments).then(screen);
}

/** "#/search?q=a" becomes ["search"] and its values. */
function address() {
  const [path, query] = location.hash.replace(/^#\/?/, '').split('?');
  return [path.split('/').filter(Boolean).map(decodeURIComponent), new URLSearchParams(query)];
}

function show() {
  const [parts, query] = address();
  const name = PAGES[parts[0]] ? parts[0] : store.settings.start_page;
  const mine = ++turn;
  const spot = location.hash;
  document.querySelector('.menu')?.remove();
  main.replaceChildren();
  header.replaceChildren();
  const active = name === 'manga' && CATEGORIES[parts[1]] ? `manga/${parts[1]}` : { list: 'lists', preview: 'discover', search: '' }[name] ?? name;
  navigation(active);
  const view = {
    parts: parts.slice(1), query,
    current: () => mine === turn,
    active: (page) => mine === turn && navigation(page),
    header: (heading, subtitle, ...actions) => {
      if (mine !== turn) return;
      header.replaceChildren(h('div', {}, typeof heading === 'string' ? h('h1', {}, heading) : heading,
        subtitle && h('p', { class: 'mono soft' }, subtitle)), h('div', { class: 'actions' }, actions));
      document.title = typeof heading === 'string' ? `${heading} – TempestTrack` : 'TempestTrack';
    },
    subtitle: (text) => { const line = mine === turn && header.querySelector('p'); if (line) line.textContent = text; },
    /** Replace the content. The scroll position, the focused control and what is being typed into it stay. */
    content: (children, style = '') => {
      if (mine !== turn) return;
      const top = main.scrollTop || (places.get(spot) ?? 0);
      const controls = () => [...main.querySelectorAll('a[href], button, input, select, textarea')];
      const old = document.activeElement;
      const at = controls().indexOf(old);
      main.replaceChildren(h('div', { class: `content ${style}` }, children));
      main.scrollTop = top;
      const next = at >= 0 ? controls()[at] : null;
      next?.focus({ preventScroll: true });
      const text = 'input[type="text"], input[type="search"], input:not([type]), textarea';
      if (next && next !== old && next.matches(text) && old.matches(text) && next.ariaLabel === old.ariaLabel && next.placeholder === old.placeholder) {
        next.value = old.value;
        next.setSelectionRange(old.selectionStart, old.selectionEnd);
      }
    },
    problem: (problem) => view.content(empty('error', problem.message)),
  };
  main.scrollTop = 0;
  update = PAGES[name](view) ?? null;
}

main.addEventListener('scroll', () => places.set(location.hash, main.scrollTop), { passive: true });
addEventListener('hashchange', show);

onChange(() => {
  appearance();
  const [parts] = address();
  const name = PAGES[parts[0]] ? parts[0] : store.settings.start_page;
  if (document.getElementById('nav').childElementCount) {
    const kind = name === 'title' ? store.cards.get(parts[1])?.kind : null;
    navigation(kind ?? (name === 'manga' && CATEGORIES[parts[1]] ? `manga/${parts[1]}` : { list: 'lists', preview: 'discover', search: '' }[name] ?? name));
  }
  update?.();
});

addEventListener('keydown', (event) => {
  if ((event.ctrlKey && event.key.toLowerCase() === 'k') || (event.key === '/' && !event.target.closest('input, textarea, select'))) {
    event.preventDefault();
    if (document.querySelector('dialog[open]')) return;
    if (location.hash.startsWith('#/search')) document.querySelector('#header input')?.select();
    else location.hash = '#/search';
  }
  if (event.altKey && event.key === 'ArrowLeft') { event.preventDefault(); history.back(); }
});
addEventListener('mouseup', (event) => { if (event.button === 3) history.back(); if (event.button === 4) history.forward(); });
// Links to the outside open in the browser. A file dropped by accident must not replace the page.
addEventListener('click', (event) => {
  const link = event.target.closest('a[href^="https:"]');
  if (link) { event.preventDefault(); call('open_link', { url: link.href }).catch(() => {}); }
});
for (const name of ['dragover', 'drop']) addEventListener(name, (event) => event.preventDefault());
matchMedia('(prefers-color-scheme: light)').addEventListener('change', appearance);

/** Work in the background may have brought covers, new episodes or changes from AniList. */
async function watch() {
  let seen = (await call('status')).library;
  setInterval(async () => {
    if (document.hidden) return;
    try {
      const state = await call('status');
      if (state.library !== seen && !state.job.name) { seen = state.library; await reload(); }
    } catch { /* the program is closing */ }
  }, 4000);
}

load().then(() => {
  document.getElementById('version').textContent = `TRACKER v${store.version}`;
  appearance();
  show();
  changed();
  watch();
}).catch((problem) => main.replaceChildren(empty('error', problem.message)));
