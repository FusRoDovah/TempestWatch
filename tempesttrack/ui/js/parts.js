// Pieces that several pages share.

import { button, chip, cover, h, icon, iconButton, menu } from './dom.js';
import { KINDS, percent, progressText, score, statusName, statusesOf } from './format.js';
import { nextFile, play, quickAdd, remove, spotName, step, store, update, watchMovie } from './store.js';

export const titleLink = (card) => `#/title/${card.id}`;
const foundLink = (found, card) => (card ? titleLink(card) : `#/preview/${found.provider}/${found.kind}/${found.external_id}`);

/** The button that fits best: one more, start, or watched. */
export function nextButton(card, small = true) {
  const own = { style: small ? 'small' : '' };
  if (card.kind === 'movie') {
    return card.status === 'planned' ? button('Watched', () => watchMovie(card), { ...own, title: 'Mark as watched today' }) : null;
  }
  if (card.status === 'completed') return null;
  if (card.status === 'current') {
    return button(`+1 ${KINDS[card.kind].short}`, () => step(card, 1),
      { style: `${own.style} ${card.kind === 'manga' ? 'violet' : 'primary'}`, title: `${card.name}: one more ${KINDS[card.kind].unit}` });
  }
  return button(card.progress ? 'Resume' : 'Start', () => update(card.id, { status: 'current' }), own);
}

/** Plays the next episode or the movie, if its file is on this computer. */
export function playButton(card, small = true) {
  const spot = card.status === 'completed' && card.kind !== 'movie' ? null : nextFile(card);
  const text = card.kind === 'movie' ? 'Play' : spot && `Play ${spotName(spot)}`;
  if (!spot) return null;
  return small ? iconButton('play_circle', card.kind === 'movie' ? `Play ${card.name}` : `${text} of ${card.name}`, () => play(card, spot), 'plain')
    : button(text, () => play(card, spot), { symbol: 'play_circle' });
}

const STATUS_ICONS = { current: 'play_circle', completed: 'check_circle', planned: 'bookmark', paused: 'schedule', dropped: 'close' };

export function titleMenu(anchor, card) {
  menu(anchor, [
    ['open_in_new', 'Open', () => { location.hash = titleLink(card); }],
    nextFile(card) && card.status !== 'completed' && ['play_circle', card.kind === 'movie' ? 'Play' : `Play ${spotName(nextFile(card))}`, () => play(card, nextFile(card))],
    ...statusesOf(card.kind).filter((status) => status !== card.status).map((status) =>
      [STATUS_ICONS[status], statusName(card.kind, status), () => update(card.id, { status })]),
    card.kind !== 'movie' && card.progress > 0 && ['remove', `One ${KINDS[card.kind].unit} less`, () => step(card, -1)],
    ['favorite', card.favorite ? 'Remove from Favorites' : 'Add to Favorites', () => update(card.id, { favorite: !card.favorite })],
    ['delete', 'Remove from library', () => remove(card)],
  ]);
}

const withMenu = (card) => ({ oncontextmenu: (event) => {
  event.preventDefault();
  titleMenu({ getBoundingClientRect: () => new DOMRect(event.clientX, event.clientY, 0, 0), focus() {} }, card);
} });

export function titleCard(card) {
  const done = percent(card);
  const end = nextButton(card) ?? (card.kind === 'movie'
    ? card.repeats > 0 && h('span', { class: 'mono good' }, `${card.repeats + 1}× seen`)
    : done !== null && h('span', { class: 'mono good' }, `${done}%`));
  return h('article', { class: `card ${card.status === 'current' ? 'current' : ''}`, ...withMenu(card) },
    h('a', { href: titleLink(card), tabindex: '-1', 'aria-hidden': 'true' },
      cover(card),
      h('span', { class: `tag top ${card.status}` }, statusName(card.kind, card.status).toUpperCase()),
      card.favorite && h('span', { class: 'tag heart' }, icon('favorite', 'full')),
      card.rating && h('span', { class: 'tag score' }, `${score(card.rating)} ★`)),
    h('div', { class: 'body' },
      h('a', { class: 'title two-lines', href: titleLink(card), title: card.name }, card.name),
      h('div', { class: 'foot' },
        h('span', { class: `mono one-line status ${card.kind === 'manga' && card.status === 'current' ? 'paused' : card.status}` },
          progressText(card)),
        end)));
}

export function titleRow(card, ...end) {
  const done = card.kind === 'movie' ? null : percent(card);
  return h('div', { class: 'row', ...withMenu(card) },
    h('a', { href: titleLink(card), tabindex: '-1', 'aria-hidden': 'true' }, cover(card, 'thumb')),
    h('div', { class: 'grow' },
      h('a', { class: 'title one-line', href: titleLink(card), title: card.name }, card.name),
      h('span', { class: `mono one-line ${{ manga: 'violet', tv: 'good' }[card.kind] ?? 'accent'}` },
        [progressText(card), done !== null && `${done}%`].filter(Boolean).join(' · '))),
    ...(end.length ? end : [playButton(card) ?? '', nextButton(card) ?? '']));
}

/** A table of titles. `actions(card, index)` replaces the usual buttons at the end. */
export function titleTable(list, actions = null) {
  const usual = (card) => [nextButton(card), iconButton('more_horiz', `Actions for ${card.name}`, (event) => titleMenu(event.currentTarget, card), 'plain')];
  return h('div', { class: 'panel tight' }, h('table', { class: 'titles-table' },
    h('thead', {}, h('tr', {}, h('th', {}, 'TITLE'), h('th', {}, 'STATUS'), h('th', {}, 'PROGRESS'), h('th', { class: 'number' }, 'RATING'),
      h('th', {}, h('span', { class: 'sr' }, 'Actions')))),
    h('tbody', {}, list.map((card, at) => h('tr', withMenu(card),
      h('td', {}, h('a', { href: titleLink(card), class: 'cell' }, h('span', { class: 'tiny' }, cover(card, 'thumb')),
        h('span', { class: 'grow' }, h('span', { class: 'title' }, card.name),
          h('span', { class: 'small faint one-line phone-hide' }, [KINDS[card.kind].one, card.year, card.format !== 'Movie' && card.format].filter(Boolean).join(' · ')),
          h('span', { class: `mono phone-only status ${card.status}` }, progressText(card))))),
      h('td', {}, h('span', { class: `mono status ${card.status}` }, statusName(card.kind, card.status))),
      h('td', {}, h('span', { class: 'mono' }, progressText(card))),
      h('td', { class: 'number mono' }, score(card.rating) ?? '–'),
      h('td', {}, h('div', { class: 'actions end-side' }, (actions ?? usual)(card, at))))))));
}

/** Titles as cards or as a table. Long libraries are built while scrolling. */
export function titles(list, view, build = titleCard) {
  if (view === 'list') {
    const box = h('div', { class: 'stack' });
    let shown = 150;
    const draw = () => box.replaceChildren(titleTable(list.slice(0, shown)),
      ...(list.length > shown ? [button(`Show more (${list.length - shown})`, () => { shown += 300; draw(); })] : []));
    draw();
    return box;
  }
  const box = h('section', { class: 'cards' });
  let at = 0;
  const more = () => {
    box.append(...list.slice(at, at + 60).map((card) => build(card)));
    at += 60;
    if (at >= list.length) return;
    const end = h('div', {});
    box.append(end);
    new IntersectionObserver((seen, watcher) => {
      if (!seen.some((entry) => entry.isIntersecting)) return;
      watcher.disconnect();
      end.remove();
      more();
    }, { root: document.getElementById('main'), rootMargin: '1200px' }).observe(end);
  };
  more();
  return box;
}

/** A search result or a title from Discover. */
export function foundCard(found) {
  const card = store.cards.get(found.title_id);
  const add = async (event, status = null) => {
    const pressed = event?.currentTarget;
    if (pressed) pressed.disabled = true;
    if (!await quickAdd(found, status) && pressed) pressed.disabled = false;
  };
  const facts = [found.studio, found.year, found.units && found.kind !== 'movie' && `${found.units} ${found.kind === 'manga' ? 'Ch' : 'Eps'}`,
    found.format !== 'Movie' && found.format];
  return h('article', { class: 'card' },
    h('a', { href: foundLink(found, card), tabindex: '-1', 'aria-hidden': 'true' }, cover(found),
      h('span', { class: 'tag top' }, KINDS[found.kind].one.toUpperCase()),
      found.site_score && h('span', { class: 'tag score', title: 'Public score' }, `${score(found.site_score)} ★`)),
    h('div', { class: 'body' },
      h('a', { class: 'title two-lines', href: foundLink(found, card), title: found.name }, found.name),
      h('span', { class: 'small soft one-line' }, found.because ? `You like ${found.because}` : facts.filter(Boolean).slice(0, 3).join(' · ')),
      h('div', { class: 'foot' }, card
        ? h('span', { class: `mono status ${card.status}` }, `${statusName(card.kind, card.status)} ✓`)
        : [button(['Add', h('span', { class: 'phone-hide' }, ' to library')], add, { style: 'small', symbol: 'add' }),
          iconButton('more_horiz', `Choose a status for ${found.name}`, (event) => menu(event.currentTarget, statusesOf(found.kind).map((status) =>
            [STATUS_ICONS[status], statusName(found.kind, status), () => add(null, status)])), 'plain small')])));
}

export function bar(card, style = '') {
  const done = percent(card);
  return done === null ? null : h('div', {
    class: `bar ${card.kind === 'manga' ? 'violet-bar' : ''} ${style}`, role: 'progressbar', 'aria-label': 'Progress',
    'aria-valuenow': String(done), 'aria-valuemin': '0', 'aria-valuemax': '100',
  }, h('i', { style: `width: ${done}%` }));
}

export const searchPill = (text = 'Search...') =>
  h('a', { class: 'find', href: '#/search' }, icon('search'), text, h('span', { class: 'mono' }, 'Ctrl K'));

export const kindChips = (chosen, all, choose) => h('div', { class: 'chips' },
  all && chip(all, chosen === null, () => choose(null)),
  store.settings.kinds.map((kind) => chip(KINDS[kind].name, chosen === kind, () => choose(kind))));
