// The overview. The user chooses which sections appear and in which order.

import { call } from '../api.js';
import { backdrop, button, cover, dialog, empty, h, icon, iconButton, loading } from '../dom.js';
import { KINDS, plural, progressText, score, soon, sorted } from '../format.js';
import { addManual } from './editor.js';
import { bar, foundCard, nextButton, playButton, searchPill, titleCard, titleLink, titleRow } from '../parts.js';
import { android, setting, store, visible } from '../store.js';
import { activityChart } from './charts.js';
import { playerNotice } from './player.js';

const NAMES = {
  hero: 'Continue and overview', quick: 'Quick actions', watching: 'Currently watching', reading: 'Currently reading',
  upcoming: 'Upcoming releases', recommendations: 'Recommendations', added: 'Recently added', completed: 'Recently completed',
  activity: 'Activity overview',
};

export function dashboard(view) {
  let upcoming = null;
  let week = null;
  let ideas = null;
  let asked = false;

  const current = () => sorted(visible().filter((card) => card.status === 'current'), 'progress');
  const of = (list, reading) => list.filter((card) => (card.kind === 'manga') === reading);

  function hero() {
    const going = current();
    const first = going[0];
    const watching = of(going, false);
    const reading = of(going, true);
    const sum = (unit) => (week ?? []).reduce((all, day) => all + day[unit], 0);
    const parts = ['anime', 'tv'].map((kind) => [kind, watching.filter((card) => card.kind === kind).length]).filter(([, count]) => count);
    const tile = (name, value, text, style, link) => h('a', { class: 'tile', href: link },
      h('span', { class: 'mono soft' }, name), h('span', { class: `value ${style}` }, value), h('span', { class: 'small soft' }, text));
    return h('section', { class: 'columns span-12' },
      first ? h('article', { class: 'banner span-8' }, backdrop(first), h('div', { class: 'veil' }),
        h('div', { class: 'inner' },
          h('div', { class: 'left' }, h('a', { href: titleLink(first), tabindex: '-1', 'aria-hidden': 'true' }, cover(first, 'poster less')),
            h('div', { class: 'info' },
              h('span', { class: 'mono accent' }, `CONTINUE ${first.kind === 'manga' ? 'READING' : 'WATCHING'} · ${KINDS[first.kind].one.toUpperCase()}`),
              h('a', { href: titleLink(first) }, h('h2', { class: 'two-lines' }, first.name)),
              h('p', { class: 'mono soft' }, [progressText(first), score(first.rating) && `${score(first.rating)} ★`, first.studio].filter(Boolean).join(' · ')),
              bar(first))),
          h('div', { class: 'actions' }, playButton(first, false), nextButton(first, false))))
        : h('article', { class: 'panel span-8' }, empty('auto_awesome', store.cards.size ? 'Nothing in progress. Start a title from your lists.' : 'Your library is empty. Search for a title, or bring your list from AniList or MyAnimeList.',
          h('div', { class: 'actions', style: 'flex-wrap: wrap; justify-content: center' }, android() && h('a', { class: 'btn primary', href: '#/settings/devices' }, 'Connect your computer'), h('a', { class: `btn ${android() ? '' : 'primary'}`, href: '#/search' }, 'Search'), h('a', { class: 'btn', href: '#/providers' }, 'AniList'), h('a', { class: 'btn', href: '#/settings' }, 'Import')))),
      h('div', { class: 'grid-2 span-4' },
        tile('WATCHING', watching.length, parts.map(([kind, count]) => `${count} ${kind === 'tv' ? 'TV' : 'Anime'}`).join(' · ') || 'Anime and TV', 'accent', '#/list/watching'),
        tile('READING', reading.length, `${sum('chapter')} Ch this week`, 'violet', '#/list/reading'),
        tile('THIS WEEK', `${sum('episode')} Eps`, `+ ${plural(sum('movie'), 'Movie')}`, 'mid good', '#/statistics'),
        tile('COMPLETED', visible().filter((card) => card.status === 'completed').length, `of ${plural(visible().length, 'title')}`, 'mid', '#/list/completed')));
  }

  const panel = (name, link, children, width = 'span-6') => h('section', { class: `panel ${width}` },
    h('div', { class: 'head' }, h('h2', {}, name), link), children);
  const all = (href, style = 'accent') => h('a', { class: `mono ${style}`, href }, 'View All');
  const rows = (list, symbol, text) => (list.length ? h('div', { class: 'stack' }, list.map((card) => titleRow(card))) : empty(symbol, text));

  const SECTIONS = {
    hero,
    quick: () => h('section', { class: 'actions span-12', style: 'flex-wrap: wrap' },
      h('a', { class: 'btn', href: '#/search' }, icon('search'), 'Find a title'),
      button('Add by hand', () => addManual(), { symbol: 'add' }),
      h('a', { class: 'btn', href: '#/list/watchlist' }, icon('bookmark'), 'Watchlist'),
      h('a', { class: 'btn', href: '#/list/reading-list' }, icon('menu_book'), 'Reading List'),
      h('a', { class: 'btn', href: '#/list/favorites' }, icon('favorite'), 'Favorites'),
      h('a', { class: 'btn', href: '#/providers' }, icon('sync'), 'Sync with AniList')),
    watching: () => panel('Currently Watching', all('#/list/watching'), rows(of(current(), false).slice(0, 4), 'live_tv', 'No anime or show in progress')),
    reading: () => panel('Currently Reading', all('#/list/reading', 'violet'), rows(of(current(), true).slice(0, 4), 'menu_book', 'No manga in progress')),
    upcoming: () => {
      const list = (upcoming ?? []).map((item) => [item, store.cards.get(item.id)]).filter(([, card]) => card && store.settings.kinds.includes(card.kind));
      const near = list.filter(([item]) => new Date(item.at) - Date.now() < 7 * 86400000).length;
      return panel('Upcoming Releases', h('span', { class: 'mono warm' }, upcoming && `${near} THIS WEEK`), !upcoming ? loading() : list.length
        ? h('div', { class: 'grid-3' }, list.slice(0, 9).map(([item, card]) => h('a', { class: 'row', href: titleLink(card) },
          h('div', { class: 'grow' }, h('span', { class: 'title one-line', title: card.name }, card.name),
            h('span', { class: 'small soft one-line' }, [item.season && card.kind === 'tv' ? `S${item.season} E${item.number}` : item.number && `${KINDS[card.kind].short} ${item.number}`, item.episode || KINDS[card.kind].one].filter(Boolean).join(' · '))),
          h('span', { class: `mono ${{ manga: 'violet', tv: 'good', movie: 'warm' }[card.kind] ?? 'accent'}`, style: 'white-space: nowrap' }, soon(item.at)))))
        : empty('calendar_month', 'No known releases in the next four weeks'), 'span-12');
    },
    recommendations: () => {
      const list = (ideas ?? []).filter((found) => !store.cards.has(found.title_id)).slice(0, 6);
      return panel('Recommendations', h('span', { class: 'mono faint' }, 'From your genres and ratings'), !ideas ? loading() : list.length
        ? h('div', { class: 'cards few' }, list.map((found) => foundCard(found)))
        : empty('auto_awesome', store.settings.online ? 'Rate or finish some titles to get recommendations' : 'Connections to metadata services are switched off'), 'span-12');
    },
    added: () => panel('Recently Added', null, rows(sorted(visible(), 'added').slice(0, 4), 'add', 'Nothing here yet')),
    completed: () => panel('Recently Completed', all('#/list/completed'), rows(visible().filter((card) => card.status === 'completed' && card.completed)
      .sort((a, b) => b.completed.localeCompare(a.completed) || b.updated_at.localeCompare(a.updated_at)).slice(0, 4), 'check_circle', 'Nothing completed yet')),
    activity: () => panel('Activity Overview', all('#/statistics'), week ? activityChart(week, 'day') : loading(), 'span-12'),
  };

  function customize() {
    let order = store.settings.dashboard.map((item) => ({ ...item }));
    dialog('Customize dashboard', (close) => {
      const box = h('div', { class: 'stack' });
      const save = () => setting('dashboard', order);
      const move = (at, by) => {
        [order[at], order[at + by]] = [order[at + by], order[at]];
        save();
        draw();
        box.children[at + by].querySelectorAll('button')[by < 0 ? 0 : 1]?.focus();
      };
      const draw = () => box.replaceChildren(...order.map((item, at) => h('div', { class: 'row tight' },
        h('span', { class: 'grow' }, NAMES[item.id]),
        h('button', { type: 'button', class: 'btn round plain', 'aria-label': `Move ${NAMES[item.id]} up`, disabled: at === 0, onclick: () => move(at, -1) }, icon('arrow_upward')),
        h('button', { type: 'button', class: 'btn round plain', 'aria-label': `Move ${NAMES[item.id]} down`, disabled: at === order.length - 1, onclick: () => move(at, 1) }, icon('arrow_downward')),
        h('input', { type: 'checkbox', class: 'switch', 'aria-label': `Show ${NAMES[item.id]}`, checked: item.on, onchange: (event) => { item.on = event.target.checked; save(); } }))));
      draw();
      return { content: box, end: button('Done', close, { style: 'primary' }) };
    });
  }

  function draw() {
    const going = current();
    view.header('Personal Dashboard', `${of(going, false).length} watching · ${of(going, true).length} reading · ${plural(visible().length, 'title')}`,
      searchPill('Search library...'), button('Customize', customize, { symbol: 'tune' }));
    const on = store.settings.dashboard.filter((item) => item.on);
    view.content(on.length ? h('div', { class: 'columns' }, playerNotice(), on.map((item) => SECTIONS[item.id]()))
      : empty('dashboard', 'All sections are hidden', button('Customize', customize)));
    if (!asked && store.settings.online && on.some((item) => item.id === 'recommendations')) {
      asked = true;
      call('recommendations').then((found) => { ideas = found; }, () => { ideas = []; }).then(() => view.current() && draw());
    } else if (!store.settings.online) ideas = [];
  }

  async function facts() {
    [upcoming, week] = await Promise.all([call('upcoming'), call('activity', { days: 7 })]).catch(() => [[], []]);
    if (view.current()) draw();
  }

  draw();
  facts();
  return () => { draw(); facts(); };
}
