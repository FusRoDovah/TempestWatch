// One page for the library of each category.

import { button, chip, empty, h, icon, iconButton, select } from '../dom.js';
import { CATEGORIES, KINDS, RELEASES, SORTS, matches, number, plural, releaseName, sorted, statusName, statusesOf } from '../format.js';
import { addManual } from './editor.js';
import { titles } from '../parts.js';
import { kindLinks } from '../phone.js';
import { cards, setting, store } from '../store.js';

const memory = {}; // filters stay while the program runs

export function library(view, kind) {
  const category = kind === 'manga' && CATEGORIES[view.parts[0]] ? view.parts[0] : null;
  const words = category ? { ...KINDS.manga, ...CATEGORIES[category], page: `${CATEGORIES[category].name} Library` } : KINDS[kind];
  const state = memory[category ?? kind] ??= { status: null, text: '', genre: '', year: '', release: '', format: '', favorite: false, open: false };
  state.sort ??= store.settings.sort;
  const field = h('input', { type: 'search', value: state.text, placeholder: `Search ${words.name.toLowerCase()}...`, 'aria-label': `Search ${words.name}`,
    oninput: (event) => { state.text = event.target.value; draw(); } });

  const filters = ['genre', 'year', 'release', 'format'];
  const passes = (card) => (!state.text || matches(card, state.text)) && (!state.genre || card.genres.includes(state.genre))
    && (!state.year || String(card.year) === state.year) && (!state.release || card.release_status === state.release)
    && (!state.format || card.format === state.format) && (!state.favorite || card.favorite);

  function summary(all) {
    const count = (status) => all.filter((card) => card.status === status).length;
    if (kind === 'movie') return `${number(all.length)} movies · ${count('completed')} watched · ${count('planned')} in watchlist`;
    const chapters = kind === 'manga' ? ` · ${number(all.reduce((sum, card) => sum + card.progress, 0))} chapters read` : ` · ${count('completed')} completed`;
    if (kind === 'manga' && !category) {
      const kinds = Object.keys(CATEGORIES).map((name) => [name, all.filter((card) => card.category === name).length]).filter(([, n]) => n);
      if (kinds.length > 1) return `${number(all.length)} series · ${kinds.map(([name, n]) => `${number(n)} ${CATEGORIES[name].name.toLowerCase()}`).join(' · ')}${chapters}`;
    }
    return `${number(all.length)} ${words.many} · ${count('current')} ${kind === 'manga' ? 'reading' : 'watching'}${chapters}`;
  }

  function draw() {
    const all = cards(kind).filter((card) => !category || card.category === category);
    const found = all.filter(passes);
    const shown = sorted(state.status ? found.filter((card) => card.status === state.status) : found, state.sort);
    const values = (pick) => [...new Set(all.flatMap(pick))].filter(Boolean);
    const used = filters.filter((name) => state[name]).length + state.favorite;
    const set = (name) => (value) => { state[name] = value; draw(); };

    view.subtitle(summary(all));
    if (!all.length) {
      view.content([kindLinks(category ? `manga/${category}` : kind), empty(words.icon, `No ${words.name.toLowerCase()} in your library yet`, h('div', { class: 'actions' },
        h('a', { class: 'btn primary', href: `#/search?kind=${kind}` }, `Find ${words.name.toLowerCase()}`),
        h('a', { class: 'btn', href: `#/discover/${kind}` }, 'Discover'), button('Add by hand', () => addManual(kind, '', category))))].filter(Boolean));
      return;
    }
    const choice = (name, text, options) => select([['', text], ...options], state[name], set(name), { class: 'field slim', 'aria-label': text });
    view.content([
      kindLinks(category ? `manga/${category}` : kind),
      h('section', { class: 'head', style: 'flex-wrap: wrap' },
        h('div', { class: 'chips slide' }, chip(`All · ${found.length}`, !state.status, () => set('status')(null)),
          statusesOf(kind).map((status) => chip(`${statusName(kind, status)} · ${found.filter((card) => card.status === status).length}`,
            state.status === status, () => set('status')(status)))),
        h('div', { class: 'actions' },
          button(used ? `Filters · ${used}` : 'Filters', () => set('open')(!state.open), { symbol: 'filter_list', style: 'plain' }),
          select(SORTS.map(([key, name]) => [key, `Sort: ${name}`]), state.sort, set('sort'), { class: 'field slim', 'aria-label': 'Sort' }),
          iconButton(store.settings.view === 'grid' ? 'view_list' : 'grid_view', store.settings.view === 'grid' ? 'Show as list' : 'Show as grid',
            () => setting('view', store.settings.view === 'grid' ? 'list' : 'grid'), 'plain'))),
      (state.open || used > 0) && h('section', { class: 'actions', style: 'flex-wrap: wrap' },
        choice('genre', 'All genres', values((card) => card.genres).sort().map((name) => [name, name])),
        choice('year', 'All years', values((card) => card.year).sort((a, b) => b - a).map((year) => [String(year), String(year)])),
        kind !== 'movie' && choice('release', kind === 'tv' ? 'Any series status' : 'Any release status',
          Object.keys(RELEASES).filter((name) => values((card) => card.release_status).includes(name)).map((name) => [name, releaseName(kind, name)])),
        kind !== 'movie' && choice('format', 'All formats', values((card) => card.format).sort().map((name) => [name, name])),
        chip('Favorites', state.favorite, () => set('favorite')(!state.favorite)),
        used > 0 && button('Reset', () => { filters.forEach((name) => { state[name] = ''; }); state.favorite = false; draw(); }, { style: 'plain small' })),
      shown.length ? titles(shown, store.settings.view)
        : empty('search', state.text || used ? `No match among ${plural(all.length, 'title')}` : `Nothing under “${statusName(kind, state.status)}”`,
          state.text && h('a', { class: 'btn', href: `#/search?kind=${kind}&q=${encodeURIComponent(state.text)}` }, `Search “${state.text}” online`)),
    ].filter(Boolean), 'wide');
  }

  // The header is built only once, because a search field that is replaced loses the focus while typing.
  view.header(words.page, ' ', h('label', { class: 'find' }, icon('search'), field),
    button('Add', () => { location.hash = `#/search?kind=${kind}`; }, { symbol: 'add', style: 'primary' }));
  draw();
  return draw;
}
