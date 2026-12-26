// What only the Android app and small screens need: the tabs at the bottom, the page behind "More", the back key.

import { call } from './api.js';
import { h, icon } from './dom.js';
import { CATEGORIES, KINDS, number } from './format.js';
import { android, cards, store } from './store.js';

let kind = null; // the category that was open last

/** The bar at the bottom. active: the name of the open page, as in the side bar. */
export function tabs(active) {
  const base = active?.split('/')[0];
  if (base in KINDS) kind = active;
  if (!store.settings.kinds.includes(kind?.split('/')[0])) kind = store.settings.kinds[0];
  const entries = [['dashboard', 'dashboard', 'Home', base === 'dashboard'], [kind, 'video_library', 'Library', base in KINDS],
    ['lists', 'format_list_bulleted', 'My Lists', base === 'lists'], ['discover', 'explore', 'Discover', base === 'discover' || base === 'search'],
    ['more', 'more_horiz', 'More', ['more', 'statistics', 'providers', 'settings'].includes(base)]];
  document.getElementById('tabs').replaceChildren(...entries.map(([page, symbol, name, on]) =>
    h('a', { href: `#/${page}`, 'aria-current': on ? 'page' : null }, icon(symbol), name)));
}

/** The categories as chips above the library, because the bar has room for one entry only. */
export function kindLinks(active) {
  const names = store.settings.kinds.flatMap((one) => [[one, KINDS[one].name], ...(one === 'manga' ? Object.keys(CATEGORIES)
    .filter((name) => name !== 'manga' && cards('manga').some((card) => card.category === name)).map((name) => [`manga/${name}`, CATEGORIES[name].name]) : [])]);
  return names.length > 1 && h('nav', { class: 'chips kind-links phone-only', 'aria-label': 'Categories' }, names.map(([page, name]) =>
    h('a', { class: 'chip', href: `#/${page}`, 'aria-current': page === active ? 'page' : null }, name)));
}

export function more(view) {
  const link = (page, symbol, name, text) => h('a', { class: 'row', href: `#/${page}` }, icon(symbol, 'big accent'),
    h('span', { class: 'grow' }, h('span', { class: 'title one-line' }, name), h('span', { class: 'small soft' }, text)), icon('chevron_right', 'faint'));
  const draw = () => {
    view.header('More', `TempestTrack ${store.version}`);
    view.content([h('div', { class: 'stack' },
      link('settings/devices', 'sync', android() ? 'Sync with your computer' : 'Sync with your phone', 'The same library on both, over your own Wi-Fi'),
      link('statistics', 'bar_chart', 'Statistics', 'Watch time, reading pace and ratings'),
      link('providers', 'hub', 'Providers', store.account ? `AniList: ${store.account}` : 'AniList sync and sources of covers'),
      link('settings', 'settings', 'Settings', 'Categories, appearance, backups'),
      link('search', 'search', 'Search', `${number(cards().length)} titles, and the services online`))], 'narrow');
  };
  draw();
  return draw;
}

let shown = '';
/** The bars of Android get the colour of the page. */
export function screen() {
  if (!android()) return;
  const color = /^#[0-9a-f]{6}/i.exec(getComputedStyle(document.documentElement).getPropertyValue('--base').trim())?.[0] ?? '#080F11';
  if (color === shown) return;
  shown = color;
  call('device_screen', { background: color }).catch(() => {});
}

/** The back key of Android: true if something was closed, false if the app should go back a page. */
window.appBack = () => {
  const open = [...document.querySelectorAll('dialog[open]')].at(-1);
  if (open) { open.close(); return true; }
  const menu = document.querySelector('.menu');
  if (menu) { menu.remove(); return true; }
  return false;
};

// The phone may stop the app soon after it goes away, and the computer may have news when it comes back.
document.addEventListener('visibilitychange', () => { if (android()) call('sync_devices_soon').catch(() => {}); });
