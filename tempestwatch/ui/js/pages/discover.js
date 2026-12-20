// Shelves of a service: what is popular, new or coming up.

import { call } from '../api.js';
import { backdrop, button, chip, empty, h, icon, loading, select } from '../dom.js';
import { KINDS, ago, score } from '../format.js';
import { foundCard, kindChips } from '../parts.js';
import { quickAdd, store } from '../store.js';

const memory = { kind: null, genre: '', year: '' };

export function discover(view) {
  const asked = view.parts[0];
  const kind = KINDS[asked] ? asked : store.settings.kinds.includes(memory.kind) ? memory.kind : store.settings.kinds[0];
  if (memory.kind !== kind) Object.assign(memory, { kind, genre: '', year: '' });
  let shelf = null;
  let section = null;
  let found = null;
  let problem = null;
  let turn = 0;

  async function load() {
    const mine = ++turn;
    found = problem = null;
    draw();
    try {
      const reply = await call('discover', { kind, section, genre: memory.genre || null, year: Number(memory.year) || null });
      if (mine === turn) found = reply;
    } catch (failed) {
      if (mine === turn) problem = failed.message;
    }
    if (mine === turn) draw();
  }

  function feature() {
    const first = found?.results.find((item) => item.banner_url && item.description && !store.cards.has(item.title_id));
    if (!first || memory.genre || memory.year) return null;
    return h('section', { class: 'banner' }, backdrop(first), h('div', { class: 'veil' }), h('div', { class: 'inner' }, h('div', { class: 'info' },
      h('span', { class: 'mono accent' }, [shelf.sections.find((one) => one.id === section).name, KINDS[kind].one].join(' · ').toUpperCase()),
      h('h1', { style: 'font-size: 28px; line-height: 34px' }, first.name),
      h('p', { class: 'mono soft' }, [first.year, first.genres.slice(0, 4).join(', '), first.site_score && `${score(first.site_score)} ★`].filter(Boolean).join(' · ')),
      h('p', { class: 'description short soft' }, first.description),
      h('div', { class: 'actions', style: 'margin-top: 12px' }, button('Add to library', () => quickAdd(first), { style: 'primary' }),
        h('a', { class: 'btn', href: `#/preview/${first.provider}/${first.kind}/${first.external_id}` }, 'Details')))));
  }

  function draw() {
    if (!shelf) return;
    const thisYear = new Date().getFullYear();
    view.content([
      h('div', { class: 'head', style: 'flex-wrap: wrap' }, kindChips(kind, null, (next) => { location.hash = `#/discover/${next}`; }),
        h('span', { class: 'mono faint' }, shelf.provider, found && ` · Loaded ${ago(found.at * 1000)}`)),
      shelf.ready && h('div', { class: 'head', style: 'flex-wrap: wrap' },
        h('div', { class: 'chips' }, shelf.sections.map((one) => chip(one.name, one.id === section, () => { section = one.id; load(); }))),
        h('div', { class: 'actions' },
          select([['', 'All genres'], ...shelf.genres.map((name) => [name, name])], memory.genre, (value) => { memory.genre = value; load(); }, { class: 'field slim', 'aria-label': 'Genre' }),
          select([['', 'All years'], ...Array.from({ length: 60 }, (_, at) => [String(thisYear + 1 - at), String(thisYear + 1 - at)])], memory.year, (value) => { memory.year = value; load(); }, { class: 'field slim', 'aria-label': 'Year' }))),
      !shelf.ready ? empty('key', 'Movies come from TMDB, which asks every user for a free key of their own.', h('a', { class: 'btn primary', href: '#/providers' }, 'Add the key'))
        : problem ? empty('wifi_off', problem, button('Try again', load))
          : !found ? loading()
            : !found.results.length ? empty('search', 'Nothing found')
              : [feature(), h('section', { class: 'cards' }, found.results.map((item) => foundCard(item)))],
      h('p', { class: 'small faint' }, shelf.credit, ' · ', h('a', { class: 'link', href: shelf.website }, shelf.website.replace('https://', ''))),
    ].filter(Boolean), 'wide');
  }

  view.header('Discover', 'What is popular, new and coming up', h('a', { class: 'find', href: '#/search' }, icon('search'), 'Search online...', h('span', { class: 'mono' }, 'Ctrl K')));
  view.content(loading());
  call('shelves', { kind }).then((reply) => {
    shelf = reply;
    section = reply.sections[0].id;
    if (reply.ready) load(); else draw();
  }, (failed) => view.problem(failed));
  return draw;
}
