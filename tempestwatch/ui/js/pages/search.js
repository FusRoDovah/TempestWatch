// Search in the library and at the services at the same time.

import { call } from '../api.js';
import { button, empty, h, icon, loading } from '../dom.js';
import { KINDS, matches, plural, sorted } from '../format.js';
import { addManual } from './editor.js';
import { foundCard, kindChips, titleRow } from '../parts.js';
import { store, visible } from '../store.js';

const memory = { text: '', kind: null, reply: null, key: '' };

export function search(view) {
  if (view.query.has('kind')) memory.kind = view.query.get('kind');
  if (view.query.has('q')) memory.text = view.query.get('q');
  if (!store.settings.kinds.includes(memory.kind)) memory.kind = null;
  let busy = false;
  let problem = null;
  let timer = 0;
  let turn = 0;
  const field = h('input', { type: 'search', value: memory.text, placeholder: 'Title, also in other languages', 'aria-label': 'Search', style: 'width: min(420px, 40vw)',
    oninput: () => { memory.text = field.value; clearTimeout(timer); timer = setTimeout(ask, 450); draw(); },
    onkeydown: (event) => { if (event.key === 'Enter') { clearTimeout(timer); ask(); } } });

  async function ask() {
    const text = memory.text.trim();
    const key = `${memory.kind}:${text}`;
    if (text.length < 2 || !store.settings.online || (key === memory.key && memory.reply)) return;
    const mine = ++turn;
    busy = true;
    problem = null;
    draw();
    try {
      const reply = await call('search', { text, kinds: memory.kind ? [memory.kind] : store.settings.kinds });
      if (mine !== turn) return;
      Object.assign(memory, { reply, key });
    } catch (failed) {
      if (mine !== turn) return;
      problem = failed.message;
      memory.reply = null;
    }
    busy = false;
    draw();
  }

  function online() {
    if (!store.settings.online) return [empty('wifi_off', 'Connections to metadata services are switched off in the settings')];
    if (problem) return [empty('wifi_off', problem, button('Try again', ask))];
    if (busy) return [loading()];
    if (!memory.reply || memory.key !== `${memory.kind}:${memory.text.trim()}`) return [];
    const { results, problems } = memory.reply;
    // The services also answer with titles that are only remotely similar. Categories with a real match come first.
    const fits = ([, list]) => list.slice(0, 5).some((item) => matches(item, memory.text));
    return Object.entries(results).sort((a, b) => fits(b) - fits(a)).map(([kind, list]) => (list.length || problems[kind]) && h('section', { class: 'stack', style: 'gap: 16px' },
      h('div', { class: 'head' }, h('h2', {}, KINDS[kind].name), h('span', { class: 'mono faint' }, list.length ? plural(list.length, 'result') : '')),
      problems[kind] ? h('div', { class: 'notice' }, icon('info', 'accent'), h('span', { class: 'grow' }, problems[kind]), kind === 'movie' && h('a', { class: 'btn', href: '#/providers' }, 'Providers'))
        : h('div', { class: 'cards few' }, list.slice(0, memory.kind ? 40 : 12).map((item) => foundCard(item)))));
  }

  function draw() {
    const text = memory.text.trim();
    const own = text ? sorted(visible().filter((card) => (!memory.kind || card.kind === memory.kind) && matches(card, text)), 'progress') : [];
    const shown = online().filter(Boolean);
    view.content([
      h('div', { class: 'head', style: 'flex-wrap: wrap' }, kindChips(memory.kind, 'All', (kind) => { memory.kind = kind; draw(); ask(); }),
        button('Add by hand', () => addManual(memory.kind ?? undefined, text), { symbol: 'add' })),
      !text && empty('search', 'Search your library and the metadata services'),
      own.length > 0 && h('section', { class: 'stack', style: 'gap: 16px' }, h('div', { class: 'head' }, h('h2', {}, 'In Your Library'), h('span', { class: 'mono faint' }, plural(own.length, 'title'))),
        h('div', { class: 'grid-2' }, own.slice(0, 10).map((card) => titleRow(card)))),
      ...(text ? shown : []),
      text.length > 1 && !busy && !problem && !shown.length && !own.length && memory.reply && memory.key.endsWith(`:${text}`)
        && empty('search', `Nothing found for “${text}”`, button('Add by hand', () => addManual(memory.kind ?? undefined, text), { style: 'primary' })),
    ].filter(Boolean));
  }

  view.header('Search', 'Your library and the metadata services', h('label', { class: 'find' }, icon('search'), field));
  draw();
  ask();
  field.focus();
  field.setSelectionRange(field.value.length, field.value.length);
  return draw;
}
