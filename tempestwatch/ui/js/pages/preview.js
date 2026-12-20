// A title that is not in the library yet.

import { call } from '../api.js';
import { backdrop, button, cover, h, loading } from '../dom.js';
import { KINDS, day, releaseName, score, statusName, statusesOf } from '../format.js';
import { quickAdd, store } from '../store.js';
import { peoplePanels } from './people.js';

export function preview(view) {
  const [provider, kind, id] = view.parts;
  let item = null;
  let credits = null;

  function draw() {
    if (!item) return;
    if (store.cards.has(item.title_id)) { location.replace(`#/title/${item.title_id}`); return; }
    const facts = [['Status', releaseName(kind, item.release_status)], ['Released', day(item.start_date) ?? item.year],
      [`${KINDS[kind].unit[0].toUpperCase()}${KINDS[kind].unit.slice(1)}s`, kind !== 'movie' && (item.episode_count > 0 && kind === 'tv' ? item.episode_count : item.units)],
      ['Volumes', item.volumes], ['Length', item.runtime && `${item.runtime} min`], [kind === 'tv' ? 'Network' : 'Studio', item.studio],
      ['Public score', item.site_score && `${score(item.site_score)} / 10`], ['Also known as', item.names.slice(0, 12).join(' · ')]];
    view.header(h('div', { class: 'actions' }, button('Back', () => history.back(), { symbol: 'arrow_back' }), h('span', { class: 'mono accent' }, 'NOT IN YOUR LIBRARY')), null,
      item.page_url && h('a', { class: 'btn', href: item.page_url }, 'Open at the service'));
    view.content([
      h('section', { class: 'banner tall' }, backdrop(item), h('div', { class: 'veil' }), h('div', { class: 'inner' }, h('div', { class: 'left' }, cover(item, 'poster'),
        h('div', { class: 'info' }, h('span', { class: 'mono accent' }, [KINDS[kind].one, item.format !== 'Movie' && item.format, item.year].filter(Boolean).join(' · ').toUpperCase()), h('h1', {}, item.name),
          h('div', { class: 'actions', style: 'margin-top: 12px; flex-wrap: wrap' }, statusesOf(kind).map((status) =>
            button(statusName(kind, status), () => quickAdd(item, status), { style: status === 'planned' ? 'primary' : '', symbol: 'add' }))))))),
      h('div', { class: 'columns top' },
        h('section', { class: 'panel span-7' }, h('h2', {}, 'Description'), h('p', { class: 'description soft' }, item.description || 'The service has no description.')),
        h('section', { class: 'panel span-5' }, h('h2', {}, 'Information'), item.genres.length > 0 && h('div', { class: 'tags' }, item.genres.map((genre) => h('span', {}, genre))),
          h('dl', { class: 'facts' }, facts.filter(([, value]) => value).flatMap(([name, value]) => [h('dt', {}, name), h('dd', {}, String(value))]))),
        item.relations.length > 0 && h('section', { class: 'panel span-12' }, h('h2', {}, 'Related Titles'), h('div', { class: 'grid-3' }, item.relations.map((other) =>
          h('a', { class: 'row tight', href: `#/preview/${other.provider}/${other.kind}/${other.external_id}` }, cover(other, 'thumb'), h('span', { class: 'grow' },
            h('span', { class: 'mono accent one-line' }, `${other.relation} · ${KINDS[other.kind].one}`.toUpperCase()), h('span', { class: 'title two-lines' }, other.name)))))),
        h('div', { class: 'span-12 stack wide-gap' }, peoplePanels(kind, credits, draw)))]);
  }

  view.header('Loading…', null, button('Back', () => history.back(), { symbol: 'arrow_back' }));
  view.content(loading());
  call('credits', { provider, kind, external_id: id }).then((reply) => { credits = reply; if (item && view.current()) draw(); }, () => {});
  call('preview', { provider, kind, external_id: id }).then((reply) => { item = reply; if (view.current()) draw(); }, (problem) => {
    view.header('Title', null, button('Back', () => history.back(), { symbol: 'arrow_back' }));
    view.problem(problem);
  });
  return draw;
}
