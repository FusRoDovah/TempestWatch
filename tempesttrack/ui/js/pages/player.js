// What TempestPlayer played that belongs to no title of the library yet. Nothing is added without the user.

import { call } from '../api.js';
import { attempt, button, confirm, cover, dialog, empty, h, labelled, loading, notice, toast } from '../dom.js';
import { KINDS, matches, plural } from '../format.js';
import { cards, reload, store } from '../store.js';

const KINDS_OF = { film: ['movie', 'anime'], episode: ['anime', 'tv'] };

/** "Episodes 1–3" or the film. */
function watchedText(row) {
  if (row.kind === 'film') return row.year ? `Film (${row.year})` : 'Film';
  const numbers = row.first === row.last ? `Episode ${row.first}` : `Episodes ${row.first}–${row.last}`;
  return row.season > 1 ? `Season ${row.season} · ${numbers}` : row.season === 0 ? `Specials · ${numbers}` : numbers;
}

/** A line for the dashboard while something waits. */
export function playerNotice() {
  const count = store.waiting.length;
  if (!count) return null;
  return h('div', { class: 'span-12' }, notice(`TempestPlayer played ${plural(count, 'title')} that ${count === 1 ? 'is' : 'are'} not in your library yet.`, false,
    button('Choose titles', askPlayer, { style: 'small primary' })));
}

export function askPlayer() {
  dialog('Watched in TempestPlayer', (close) => {
    const box = h('div', { class: 'stack' });
    const draw = () => {
      if (!store.waiting.length) { close(); return; }
      box.replaceChildren(h('p', { class: 'small soft' }, 'Say which title of your library each one is, or find and add it. Episodes that follow are then counted by themselves.'),
        ...store.waiting.map((row) => h('div', { class: 'row tight' },
          h('div', { class: 'grow' }, h('span', { class: 'title one-line', title: row.title }, row.title), h('span', { class: 'small soft one-line' }, watchedText(row))),
          button('Choose…', () => chooseTitle(row, draw), { style: 'small primary' }),
          button('Not for my library', async () => {
            if (await answer(row, null)) draw();
          }, { style: 'small', title: 'Not asked again. The settings can undo this.' }))));
    };
    draw();
    return { content: box, end: button('Later', close) };
  }, { wide: true });
}

async function answer(row, titleId, shift = 0) {
  const left = await attempt(() => call('player_choose', { kind: row.kind, key: row.key, season: row.season, title_id: titleId, shift }));
  if (left === undefined) return false;
  await reload();
  if (titleId) toast(left ? `${plural(left, 'episode')} of it the title does not have` : 'Counted');
  return true;
}

function chooseTitle(row, done) {
  const kinds = KINDS_OF[row.kind].filter((kind) => store.settings.kinds.includes(kind));
  const field = h('input', { class: 'field', type: 'search', value: row.title, 'aria-label': 'Title', placeholder: 'Title',
    oninput: () => { clearTimeout(timer); timer = setTimeout(look, 450); drawOwn(); } });
  const first = h('input', { class: 'field', type: 'number', min: '1', max: '100001', value: '1' });
  const own = h('div', { class: 'stack' });
  const online = h('div', { class: 'stack' });
  let timer = 0;
  let turn = 0;
  let closeIt = () => {};

  const pick = async (titleId) => {
    const start = Math.round(Number(first.value));
    if (await answer(row, titleId, row.kind === 'film' || !(start > 0) ? 0 : start - 1)) { closeIt(); done(); }
  };
  const line = (item, action) => h('div', { class: 'row tight' }, cover(item, 'thumb'),
    h('div', { class: 'grow' }, h('span', { class: 'title one-line' }, item.name),
      h('span', { class: 'small soft one-line' }, [KINDS[item.kind].one, item.year, item.format].filter(Boolean).join(' · '))), action);

  function drawOwn() {
    const found = cards().filter((card) => kinds.includes(card.kind) && matches(card, field.value)).slice(0, 8);
    own.replaceChildren(h('h3', { class: 'mono soft' }, 'IN YOUR LIBRARY'), ...(found.length ? found.map((card) => line(card, button('This one', () => pick(card.id), { style: 'small primary' })))
      : [h('p', { class: 'small soft' }, 'No title of your library has this name.')]));
  }

  async function look() {
    const text = field.value.trim();
    if (text.length < 2 || !store.settings.online) { online.replaceChildren(); return; }
    const mine = ++turn;
    online.replaceChildren(loading());
    const reply = await call('search', { text, kinds }).catch(() => null);
    if (mine !== turn) return;
    const found = reply ? Object.values(reply.results).flat().filter((item) => !store.cards.has(item.title_id)).slice(0, 12) : [];
    online.replaceChildren(h('h3', { class: 'mono soft' }, 'ADD TO YOUR LIBRARY'), ...(found.length ? found.map((item) => line(item, button('Add this one', async (event) => {
      event.currentTarget.disabled = true;
      const added = await attempt(() => call('add', { provider: item.provider, kind: item.kind, external_id: item.external_id, status: 'planned' }));
      if (added) await pick(added.id); else event.currentTarget.disabled = false;
    }, { style: 'small' }))) : [empty('search_off', reply ? 'Nothing found' : 'The services could not be reached')]));
  }

  dialog(`Which title is “${row.title}”?`, (close) => {
    closeIt = close;
    return {
      content: [h('p', { class: 'small soft' }, watchedText(row)), field,
        row.kind !== 'film' && h('div', {}, labelled('Number of the first episode of the title', first),
          h('p', { class: 'small soft', style: 'margin-top: 6px' }, 'Normally 1. If the website counts on from an earlier season, for example 25.')),
        own, online],
      end: button('Cancel', close),
    };
  }, { wide: true });
  drawOwn();
  look();
  field.focus();
}

/** For the settings: whether TempestPlayer is connected, and undoing "Not for my library". */
export function playerPanel(view, panel, flip) {
  const box = h('div', { class: 'stack' });
  async function refresh() {
    const state = await attempt(() => call('player'));
    if (!state || !view.current()) return;
    box.replaceChildren(...[
      h('div', { class: 'row tight' }, h('span', { class: 'grow' }, state.connected ? 'TempestPlayer is connected' : 'Waiting for TempestPlayer'),
        h('span', { class: `mono ${state.connected ? 'good' : 'faint'}` }, state.connected ? 'CONNECTED' : 'OFF')),
      !state.connected && h('p', { class: 'small soft' }, 'Switch on “Sync with TempestTrack” in the settings of TempestPlayer. Older versions call it “Sync with TempestWatch”.'),
      h('div', { class: 'actions', style: 'flex-wrap: wrap' },
        store.waiting.length > 0 && button(`Choose titles (${store.waiting.length})`, askPlayer, { style: 'small primary' }),
        state.ignored > 0 && button(`Ask again about ${plural(state.ignored, 'title')}`, async () => {
        if (!await confirm('Ask again?', 'Titles you said are not for your library are asked about again the next time they are played.', 'Ask again', false)) return;
        if (await attempt(async () => { await call('player_ask_again'); return true; })) refresh();
      }, { style: 'small' }))].filter(Boolean));
  }
  refresh();
  return panel('TempestPlayer', 'Episodes and films you finish in TempestPlayer are counted here, and what you watched here is marked there. Progress is never taken back. Both programs only need to be installed on this computer.',
    flip('Sync with TempestPlayer', null, 'player_sync'),
    flip('Add new shows and films', 'When something you finish is not in your library yet and exactly one title of that name is found online. Everything unclear waits for you to choose', 'player_add'), box);
}

/** For the settings: titles that TempestRead follows online and that AniList does not know. */
export function readingPanel(view, panel, flip) {
  const line = h('div', { class: 'row tight' });
  (async () => {
    const state = await attempt(() => call('reading'));
    if (!state || !view.current()) return;
    line.replaceChildren(h('span', { class: 'grow' }, state.connected ? `TempestRead is connected · ${plural(state.titles, 'title')} from there` : 'Waiting for TempestRead'),
      h('span', { class: `mono ${state.connected ? 'good' : 'faint'}` }, state.connected ? 'CONNECTED' : 'OFF'));
  })();
  return panel('TempestRead', 'Titles you follow online in TempestRead that AniList does not know are added here as manga, manhwa, manhua, webtoons or light novels, with the chapters you read. Titles on AniList come through your AniList account instead. Progress is never taken back.',
    flip('Sync with TempestRead', null, 'read_sync'), line);
}
