// What the pages know: settings and the cards of the library. Every change goes through here.

import { call } from './api.js';
import { attempt, toast } from './dom.js';
import { KINDS, statusName } from './format.js';

export const store = { cards: new Map(), files: new Map(), waiting: [], settings: {}, providers: [], account: null, version: '', platform: 'windows' };
const listeners = new Set();

/** The app on a phone. It has no video files, no other Tempest apps and no window. */
export const android = () => store.platform === 'android';
export const onChange = (listener) => listeners.add(listener);
export const changed = () => listeners.forEach((listener) => listener());
export const cards = (kind) => [...store.cards.values()].filter((card) => !kind || card.kind === kind);
export const visible = () => cards().filter((card) => store.settings.kinds.includes(card.kind));

export async function load() {
  const boot = await call('boot');
  Object.assign(store, { settings: boot.settings, providers: boot.providers, account: boot.account, version: boot.version, platform: boot.platform });
  await reload();
}

export async function reload() {
  const [library, files, waiting] = await Promise.all([call('library'), call('playable'), call('player_waiting')]);
  store.cards = new Map(library.map((card) => [card.id, card]));
  store.waiting = waiting;
  store.files = new Map(Object.entries(files).map(([id, spots]) => [id, new Set(spots)]));
  changed();
}

/** Take over a card that Python sent back. */
export function put(card) {
  store.cards.set(card.id, { ...store.cards.get(card.id), ...card });
  changed();
  return card;
}

export async function setting(key, value) {
  const settings = await attempt(() => call('set_setting', { key, value }));
  if (settings) store.settings = settings;
  changed();
  return Boolean(settings);
}

export async function update(id, changes) {
  const card = await attempt(() => call('update', { title_id: id, changes }));
  return card && put(card);
}

export async function step(card, amount) {
  const found = await attempt(() => call('step', { title_id: card.id, amount }));
  if (!found) return;
  put(found);
  if (found.status === 'completed' && card.status !== 'completed') toast(`${found.name} completed`);
  else if (found.progress === card.progress && amount > 0) toast(`There are no more ${KINDS[card.kind].unit}s yet`);
  else if (amount > 0) {
    toast(`${found.name} · ${KINDS[card.kind].short} ${found.progress}`, { action: 'Undo', run: async () => {
      const back = await attempt(() => call('step', { title_id: card.id, amount: -amount }));
      if (back) put(back);
      if (back && card.status !== back.status) await update(card.id, { status: card.status });
    } });
  }
}

export async function watchMovie(card) {
  const found = await attempt(() => call('add_viewing', { title_id: card.id }));
  if (found) { put(found); toast(`${found.name} marked as watched today`); }
}

export async function remove(card) {
  const done = await attempt(async () => { await call('remove', { title_id: card.id }); return true; });
  if (!done) return false;
  store.cards.delete(card.id);
  changed();
  toast(`${card.name} removed`, { action: 'Undo', run: async () => {
    if (await attempt(() => call('restore_title', { title_id: card.id }))) await reload();
  } });
  return true;
}

/** Add a title that a service found. Returns its id. */
export async function quickAdd(found, status = null) {
  const added = await attempt(() => call('add', { provider: found.provider, kind: found.kind, external_id: found.external_id, status }));
  if (!added) return null;
  toast(added.new ? `${added.card.name}: ${statusName(found.kind, added.card.status)}` : `${added.card.name} is already in your library`,
    { action: 'Open', run: () => { location.hash = `#/title/${added.id}`; } });
  found.title_id = added.id;
  put(added.card);
  return added.id;
}

// Video files. A spot is "3" for an episode of an anime, "2:3" with the season of a show, and "1" for a movie.

export const spotName = (spot) => (spot.includes(':') ? `S${spot.split(':')[0]} E${spot.split(':')[1]}` : `Ep ${spot}`);

/** What would be watched next, if there is a file for it. */
export function nextFile(card) {
  const spot = card.kind === 'movie' ? '1' : card.kind === 'tv' ? card.next_episode && `${card.next_episode.season}:${card.next_episode.number}` : `${card.progress + 1}`;
  return store.files.get(card.id)?.has(spot) ? spot : null;
}

let playing = null;
export async function play(card, spot) {
  const player = await attempt(() => call('play', { title_id: card.id, spot }));
  if (player === undefined) return;
  playing = { id: card.id, spot, at: Date.now(), progress: card.progress, progressed: card.progressed_at };
  toast(`${card.kind === 'movie' ? card.name : `${card.name} · ${spotName(spot)}`} opens${player ? ` in ${player}` : ''}`);
}

async function watched({ id, spot }) {
  const [season, number] = spot.split(':').map(Number);
  const card = store.cards.get(id);
  if (card.kind === 'movie') return watchMovie(card);
  const found = await attempt(() => (card.kind === 'tv' ? call('mark_episodes', { title_id: id, season, number, watched: true })
    : call('update', { title_id: id, changes: { progress: season } })));
  return found && put(found);
}

/** Players do not say whether an episode was finished, so ask when the user comes back after a while. */
addEventListener('focus', () => {
  const last = playing;
  const card = last && store.cards.get(last.id);
  if (!last || Date.now() - last.at < 180000) return;
  playing = null;
  // Already marked, for example by TempestPlayer or the sync with AniList.
  if (!card || card.progress !== last.progress || card.progressed_at !== last.progressed) return;
  toast(`Finished ${card.kind === 'movie' ? card.name : `${card.name} ${spotName(last.spot)}`}?`, { action: 'Mark as watched', run: () => watched(last), time: 30000 });
});
