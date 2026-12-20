// What the pages know: settings and the cards of the library. Every change goes through here.

import { call } from './api.js';
import { attempt, toast } from './dom.js';
import { KINDS, statusName } from './format.js';

export const store = { cards: new Map(), settings: {}, providers: [], account: null, version: '' };
const listeners = new Set();

export const onChange = (listener) => listeners.add(listener);
export const changed = () => listeners.forEach((listener) => listener());
export const cards = (kind) => [...store.cards.values()].filter((card) => !kind || card.kind === kind);
export const visible = () => cards().filter((card) => store.settings.kinds.includes(card.kind));

export async function load() {
  const boot = await call('boot');
  Object.assign(store, { settings: boot.settings, providers: boot.providers, account: boot.account, version: boot.version });
  await reload();
}

export async function reload() {
  store.cards = new Map((await call('library')).map((card) => [card.id, card]));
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
