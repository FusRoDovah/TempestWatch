// Everything about one title: its data from a service, and what the user recorded.

import { call, fileData } from '../api.js';
import { attempt, backdrop, button, chip, confirm, cover, h, icon, iconButton, labelled, loading, menu, toast } from '../dom.js';
import { CATEGORIES, KINDS, ago, day, duration, number, percent, plural, releaseName, score, soon, statusName, statusesOf, total } from '../format.js';
import { editTitle, findMetadata } from './editor.js';
import { bar, playButton } from '../parts.js';
import { peoplePanels } from './people.js';
import { chooseFiles } from './videos.js';
import { android, play, put, remove, store, update } from '../store.js';

export function title(view) {
  const [id] = view.parts;
  let item = null;
  let lists = null;
  let season = null;
  let whole = false;
  let mine = null; // the card this page has already drawn
  let credits = null;

  async function refresh() {
    try {
      [item, lists] = await Promise.all([call('title', { title_id: id }), call('lists')]);
    } catch (problem) {
      view.header('Title', null, button('Back', () => history.back(), { symbol: 'arrow_back' }));
      view.problem(problem);
      return;
    }
    mine = store.cards.get(id);
    draw();
    if (!credits) loadCredits();
  }

  /** Asked once for the page, and quietly: the page is complete without them. */
  async function loadCredits() {
    try {
      credits = await call('credits', { title_id: id }) ?? false;
    } catch {
      credits = false;
    }
    if (credits) draw();
  }

  /** Send a change and show the result. */
  const act = async (name, values) => {
    const card = await attempt(() => call(name, values));
    if (card) put(card);
    return card;
  };
  const save = (changes) => update(id, changes);
  /** Save a text field without drawing the page again, which would swallow a click that just left the field. */
  const saveQuietly = async (changes) => {
    const card = await attempt(() => call('update', { title_id: id, changes }));
    if (card) { mine = { ...mine, ...card }; store.cards.set(id, mine); Object.assign(item, changes); }
    return card;
  };

  function banner() {
    const top = [item.category && CATEGORIES[item.category]?.one, item.studio, item.year, item.format !== 'Movie' && item.format].filter(Boolean).join(' · ');
    return h('section', { class: 'banner tall' }, backdrop(item), h('div', { class: 'veil' }), h('div', { class: 'inner' },
      h('div', { class: 'left' }, cover(item, 'poster'), h('div', { class: 'info' },
        h('span', { class: 'mono accent' }, top.toUpperCase()), h('h1', {}, item.name),
        item.description && h('p', { class: 'description short soft' }, item.description))),
      h('div', { class: 'actions' }, playButton({ ...item, ...store.cards.get(id) }, false), item.rating && h('span', { class: 'pill warm mono' }, `${score(item.rating)} ★`),
        h('span', { class: `pill mono status ${item.status}` }, statusName(item.kind, item.status).toUpperCase()))));
  }

  const statuses = () => h('div', { class: 'segments' }, statusesOf(item.kind).map((status) =>
    chip({ current: item.kind === 'manga' ? 'Reading' : 'Watching', paused: 'Hold', planned: item.kind === 'movie' ? 'Watchlist' : 'Plan', completed: item.kind === 'movie' ? 'Watched' : 'Done', dropped: 'Dropped' }[status],
      item.status === status, () => save({ status }))));

  function counter(name, value, all, change, style = '') {
    const field = h('input', { type: 'number', min: '0', value, 'aria-label': name, onchange: (event) => change(Math.max(0, Math.round(Number(event.target.value) || 0))) });
    return h('div', { class: 'head' }, button('−1', () => change(value - 1), { style: 'round big', disabled: value < 1, title: `One ${name} less` }),
      h('div', { class: 'counter' }, h('div', {}, field, h('span', {}, ` / ${all ?? '?'}`)), h('div', { class: `mono ${style || 'accent'}` }, name.toUpperCase())),
      button('+1', () => change(value + 1), { style: `round big ${style ? 'violet' : 'primary'}`, title: `One more ${name}` }));
  }

  function tracking() {
    const words = KINDS[item.kind];
    const done = percent(item);
    const progress = (value) => {
      if (Math.abs(value - item.progress) === 1) return act('step', { title_id: id, amount: value - item.progress });
      return save({ progress: value });
    };
    return h('section', { class: 'panel' },
      h('div', { class: 'head' }, h('h2', {}, item.kind === 'movie' ? 'Viewings' : 'Tracking Progress'), h('span', { class: 'mono good' }, item.rewatching ? `RUN ${item.repeats + 2}` : 'SAVED LOCAL')),
      item.kind === 'movie' ? viewings() : [
        counter(words.unit, item.progress, total(item), progress), bar(item, 'thick'),
        done !== null && h('span', { class: 'mono accent', style: 'text-align: center' }, `${done}% COMPLETE`),
        item.kind === 'manga' && counter('volume', item.volumes, item.total_volumes, (value) => save({ volumes: value }), 'violet')],
      statuses(),
      item.status === 'completed' && item.kind !== 'movie' && button(item.kind === 'manga' ? 'Read again' : 'Watch again', () => act('start_again', { title_id: id }), { symbol: 'replay' }));
  }

  function viewings() {
    const picked = h('input', { type: 'date', class: 'field', value: new Date().toLocaleDateString('sv'), max: new Date().toLocaleDateString('sv'), 'aria-label': 'Date of the viewing' });
    return [
      h('div', { class: 'actions' }, picked, button('Add viewing', () => act('add_viewing', { title_id: id, at: picked.value === new Date().toLocaleDateString('sv') ? null : picked.value }), { style: 'primary', symbol: 'add' })),
      item.history.length ? h('div', { class: 'stack' }, item.history.map((entry, at) => h('div', { class: 'row tight' }, icon('check_circle', 'full good'),
        h('span', { class: 'grow' }, entry.at ? day(entry.at) : 'Date unknown', at === item.history.length - 1 && item.history.length > 1 && h('span', { class: 'small faint' }, ' · first time')),
        iconButton('delete', 'Remove this viewing', () => act('remove_viewing', { history_id: entry.id }), 'plain')))) : h('p', { class: 'soft' }, 'Not watched yet')];
  }

  function personal() {
    const shown = h('span', { class: 'mono warm' }, item.rating ? `${score(item.rating)} ★` : 'Not rated');
    const date = (key, text) => labelled(text, h('input', { class: 'field', value: item[key] ?? '', placeholder: 'YYYY-MM-DD', title: 'A date such as 2024-05-31, a month such as 2024-05, or a year', onchange: async (event) => { if (!await saveQuietly({ [key]: event.target.value.trim() || null })) event.target.value = item[key] ?? ''; } }));
    return h('section', { class: 'panel' },
      h('div', { class: 'head' }, h('h2', {}, 'My Entry'), h('span', { class: 'mono faint' }, `ADDED ${day(item.added_at).toUpperCase()}`)),
      h('label', { class: 'labelled' }, h('span', { class: 'head' }, 'Rating', h('span', { class: 'actions' }, shown, item.rating && iconButton('close', 'Remove rating', () => save({ rating: null }), 'plain small'))),
        h('input', { type: 'range', min: '1', max: '100', value: item.rating ?? 50, class: item.rating ? '' : 'unset', 'aria-label': 'Rating', oninput: (event) => { event.target.className = ''; shown.textContent = `${score(Number(event.target.value))} ★`; }, onchange: (event) => save({ rating: Number(event.target.value) }) })),
      h('div', { class: 'grid-3' }, item.kind !== 'movie' && date('started', 'Started'), item.kind !== 'movie' && date('completed', 'Completed'),
        item.kind !== 'movie' && labelled(item.kind === 'manga' ? 'Times read again' : 'Times rewatched', h('input', { class: 'field', type: 'number', min: '0', value: item.repeats, onchange: (event) => save({ repeats: Math.max(0, Math.round(Number(event.target.value) || 0)) }) }))),
      labelled('Notes', h('textarea', { class: 'field', rows: '4', maxlength: '50000', placeholder: 'Only for you', onchange: (event) => saveQuietly({ notes: event.target.value }) }, item.notes)),
      h('div', { class: 'chips' }, lists.own.map((list) => chip(list.name, item.lists.includes(list.id), () => putInList(list, !item.lists.includes(list.id)))),
        h('a', { class: 'chip', href: '#/lists' }, lists.own.length ? 'Manage lists' : 'Create a list')));
  }

  async function putInList(list, inside) {
    const ok = await attempt(async () => { await call('put_in_list', { list_id: list.id, title_id: id, inside }); return true; });
    if (ok) { toast(inside ? `Added to ${list.name}` : `Removed from ${list.name}`); refresh(); }
  }

  function showEpisodes() {
    const seasons = [...new Set(item.episodes.map((episode) => episode.season))];
    season ??= item.next_episode?.season ?? seasons[0];
    const list = item.episodes.filter((episode) => episode.season === season);
    const seen = list.filter((episode) => episode.watched).length;
    const today = new Date().toLocaleDateString('sv');
    const name = (number_) => (number_ === 0 ? 'Specials' : `Season ${number_}`);
    return h('section', { class: 'panel' },
      h('div', { class: 'head' }, h('h2', {}, 'Episode Checklist'), h('span', { class: 'mono soft' }, `${name(season)} · ${seen} / ${list.length} Eps`)),
      h('div', { class: 'head' }, h('div', { class: 'chips' }, seasons.map((one) => chip(one === 0 ? 'Specials' : `S${one}`, one === season, () => { season = one; draw(); }))),
        button(seen < list.length ? 'Mark season as watched' : 'Unmark season', () => act('mark_episodes', { title_id: id, season, number: null, watched: seen < list.length }), { style: 'small' })),
      h('div', { class: 'stack scroll' }, list.map((episode) => {
        const next = item.next_episode?.season === season && item.next_episode?.number === episode.number;
        const later = episode.air_date && episode.air_date > today;
        const text = episode.watched ? `WATCHED${episode.at ? ` ${day(episode.at).toUpperCase()}` : ''}` : later ? soon(episode.air_date).toUpperCase() : next ? 'UP NEXT' : day(episode.air_date)?.toUpperCase();
        return playable(`${season}:${episode.number}`, h('button', { type: 'button', class: `row tight episode ${episode.watched ? 'seen' : next ? 'next' : ''}`, 'aria-pressed': String(Boolean(episode.watched)), onclick: () => act('mark_episodes', { title_id: id, season, number: episode.number, watched: !episode.watched }) },
          h('span', { class: 'grow' }, h('span', { class: `mono one-line ${episode.watched ? 'good' : next ? 'accent' : 'faint'}` }, [`EP ${episode.number}`, text].filter(Boolean).join(' · ')), h('span', { class: 'title one-line' }, episode.name || `Episode ${episode.number}`)),
          icon(episode.watched ? 'check_circle' : later ? 'schedule' : next ? 'play_circle' : 'radio_button_unchecked', `big ${episode.watched ? 'full good' : next ? 'accent' : 'faint'}`)));
      })));
  }

  const playable = (spot, row) => (store.files.get(id)?.has(spot)
    ? h('div', { class: 'with-play' }, row, iconButton('play_circle', `Play episode ${spot.split(':').at(-1)}`, () => play(item, spot), 'plain')) : row);

  /** Anime is counted, so the list shows the episodes around the current one. */
  function animeEpisodes() {
    const names = new Map(item.episodes.map((episode) => [episode.number, episode]));
    const last = Math.max(total(item) ?? 0, ...names.keys(), item.next_unit ?? 0, item.progress);
    if (!last) return null;
    const from = whole ? 1 : Math.max(1, Math.min(item.progress - 1, last - 5));
    const to = whole ? last : Math.min(last, from + 5);
    const now = new Date().toLocaleDateString('sv');
    return h('section', { class: 'panel' },
      h('div', { class: 'head' }, h('h2', {}, 'Episode Checklist'), h('span', { class: 'mono soft' }, total(item) ? `${total(item)} Eps` : 'Total unknown')),
      h('div', { class: 'stack scroll' }, Array.from({ length: Math.min(to - from + 1, 2000) }, (_, at) => from + at).map((number_) => {
        const episode = names.get(number_);
        const seen = number_ <= item.progress;
        const later = (item.next_unit && number_ >= item.next_unit && item.release_status !== 'finished') || (episode?.air_date > now);
        const next = number_ === item.progress + 1 && !later;
        const when = number_ === item.next_unit && item.next_at ? soon(item.next_at).toUpperCase() : 'SCHEDULED';
        return playable(String(number_), h('button', { type: 'button', class: `row tight episode ${seen ? 'seen' : next ? 'next' : ''}`, 'aria-pressed': String(seen), title: seen ? `Set progress to ${number_ - 1}` : `Set progress to ${number_}`, onclick: () => save({ progress: seen ? number_ - 1 : number_ }) },
          h('span', { class: 'grow' }, h('span', { class: `mono one-line ${seen ? 'good' : next ? 'accent' : 'faint'}` }, `EP ${number_}${seen ? ' · WATCHED' : next ? ' · UP NEXT' : later ? ` · ${when}` : ''}`), h('span', { class: 'title one-line' }, episode?.name || `Episode ${number_}`)),
          icon(seen ? 'check_circle' : later ? 'schedule' : next ? 'play_circle' : 'radio_button_unchecked', `big ${seen ? 'full good' : next ? 'accent' : 'faint'}`)));
      })),
      (whole || to - from + 1 < last) && button(whole ? 'Show fewer' : `Show all ${last} episodes`, () => { whole = !whole; draw(); }, { style: 'small' }));
  }

  function information() {
    const service = (name) => store.providers.find((provider) => provider.id === name)?.name ?? { mal: 'MyAnimeList', imdb: 'IMDb' }[name] ?? name;
    const link = ({ provider, external_id: value }) => ({
      anilist: `https://anilist.co/${item.kind}/${value}`, mal: `https://myanimelist.net/${item.kind}/${value}`, kitsu: `https://kitsu.app/${item.kind}/${value}`,
      tvmaze: `https://www.tvmaze.com/shows/${value}`, tmdb: `https://www.themoviedb.org/movie/${value}`, imdb: `https://www.imdb.com/title/${value}/` }[provider]);
    const facts = [
      ['Category', [KINDS[item.kind].one, item.format !== 'Movie' && item.format].filter(Boolean).join(' · ')], ['Status', releaseName(item.kind, item.release_status)],
      ['Released', [day(item.start_date) ?? item.year, item.end_date && item.end_date !== item.start_date && day(item.end_date)].filter(Boolean).join(' – ')],
      ['Next release', item.next_at && item.next_at >= new Date().toISOString().slice(0, item.next_at.length) && [item.next_unit && `${KINDS[item.kind].short} ${item.next_unit}`, soon(item.next_at)].filter(Boolean).join(' · ')],
      [{ manga: 'Magazine', tv: 'Network' }[item.kind] ?? 'Studio', item.studio], ['Length', item.runtime && (item.kind === 'movie' ? `${item.runtime} min` : `${item.runtime} min per episode`)],
      ['Public score', item.site_score && `${score(item.site_score)} / 10`], ['Country', item.country],
      ['Also known as', item.names.length > 0 && h('span', { class: 'small' }, item.names.slice(0, 12).join(' · '))],
      ['Listed at', item.ids.length > 0 && h('span', { class: 'actions', style: 'flex-wrap: wrap' }, item.ids.filter(link).map((one) => h('a', { class: 'link', href: link(one) }, service(one.provider))))],
      ['Data from', item.source === 'manual' ? 'You' : item.fetched_at ? `${service(item.source)}, ${ago(item.fetched_at)}` : 'Waiting to be loaded'],
      ['Corrected by you', item.edited.length > 0 && item.edited.map((key) => ({ units: `${KINDS[item.kind].unit}s`, cover_file: 'cover', name: 'title', start_date: 'release date', release_status: 'release status' }[key] ?? key)).join(', ')]];
    return h('section', { class: 'panel' }, h('h2', {}, 'Information'),
      item.genres.length > 0 && h('div', { class: 'tags' }, item.genres.map((genre) => h('span', {}, genre))),
      h('dl', { class: 'facts' }, facts.filter(([, value]) => value).flatMap(([name, value]) => [h('dt', {}, name), h('dd', {}, value)])),
      item.description.length > 200 && h('details', {}, h('summary', {}, 'Full description'), h('p', { class: 'description soft', style: 'margin-top: 8px' }, item.description)));
  }

  function related() {
    const list = item.relations.filter((other) => other.kind in KINDS);
    return list.length > 0 && h('section', { class: 'panel' }, h('h2', {}, 'Related Titles'), h('div', { class: 'grid-3' }, list.map((other) =>
      h('a', { class: 'row tight', href: other.title_id ? `#/title/${other.title_id}` : `#/preview/${other.provider}/${other.kind}/${other.external_id}` }, cover(other, 'thumb'),
        h('span', { class: 'grow' }, h('span', { class: 'mono accent one-line' }, `${other.relation.toUpperCase()} · ${KINDS[other.kind].one.toUpperCase()}`), h('span', { class: 'title two-lines' }, other.name),
          other.title_id && h('span', { class: 'mono good' }, 'In library ✓'))))));
  }

  function past() {
    if (item.kind === 'movie') return null;
    const text = (entry) => (entry.season !== null ? `S${entry.season} E${entry.first}` : `${KINDS[item.kind].short} ${entry.first === entry.last ? entry.first : `${entry.first}–${entry.last}`}`);
    const dated = item.history.filter((entry) => entry.at);
    if (!dated.length) return null;
    const days = Map.groupBy(dated, (entry) => day(entry.at));
    const length = item.runtime && item.progress ? ` · about ${duration(item.progress * item.runtime)}` : '';
    return h('section', { class: 'panel' }, h('div', { class: 'head' }, h('h2', {}, item.kind === 'manga' ? 'Reading History' : 'Watch History'), h('span', { class: 'mono soft' }, `${plural(item.progress, KINDS[item.kind].unit)}${length}`)),
      h('div', { class: 'stack scroll', style: 'max-height: 280px' }, [...days].map(([date, entries]) => h('div', { class: 'row tight' }, h('span', { class: 'mono soft', style: 'width: 92px' }, date),
        h('span', { class: 'grow small' }, entries.map(text).reverse().join(', ')), entries[0].round > 0 && h('span', { class: 'mono violet' }, `RUN ${number(entries[0].round + 1)}`)))));
  }

  function more(anchor) {
    const picker = h('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp,image/gif', onchange: async () => {
      const file = picker.files[0];
      if (file && await attempt(async () => call('set_cover', { title_id: id, data: await fileData(file) }))) await reloadCard();
    } });
    menu(anchor, [
      ['edit', 'Edit title', () => editTitle(item, refresh)],
      ['add_photo_alternate', 'Use own cover', () => picker.click()],
      item.edited.includes('cover_file') && ['undo', 'Use original cover', async () => { if (await attempt(() => call('set_cover', { title_id: id, data: null }))) await reloadCard(); }],
      item.source !== 'manual' && ['refresh', 'Refresh metadata', async () => { if (await attempt(() => call('refresh', { title_id: id }))) { toast('Metadata is up to date'); await reloadCard(); } }],
      item.kind !== 'manga' && !android() && ['folder_open', 'Choose video files', () => chooseFiles(item)],
      ['link', 'Find metadata', () => findMetadata(item, reloadCard)],
      item.page_url?.startsWith('https://') && ['open_in_new', 'Open at the service', () => attempt(() => call('open_link', { url: item.page_url }))],
      ['delete', 'Remove from library', async () => {
        if (await confirm('Remove from library?', `${item.name}\n\nYour progress, rating and notes are kept until you clean up removed titles in the settings.`, 'Remove') && await remove(item)) history.length > 1 ? history.back() : location.replace(`#/${item.kind}`);
      }]]);
  }

  async function reloadCard() {
    const card = (await attempt(() => call('library', { kind: item.kind })))?.find((one) => one.id === id);
    if (card) put(card); else refresh();
  }

  function draw() {
    if (!view.current()) return;
    view.active(item.kind);
    view.header(h('div', { class: 'actions' }, button(KINDS[item.kind].name, () => { location.hash = `#/${item.kind}`; }, { symbol: 'arrow_back' }),
      h('span', { class: 'mono accent' }, [KINDS[item.kind].one, item.format !== 'Movie' && item.format].filter(Boolean).join(' · ').toUpperCase())), null,
      h('button', { type: 'button', class: 'btn', 'aria-pressed': String(item.favorite), onclick: () => save({ favorite: !item.favorite }) }, icon('favorite', item.favorite ? 'full warm' : ''), item.favorite ? 'Favorite' : 'Add to Favorites'),
      iconButton('more_horiz', 'More actions', (event) => more(event.currentTarget)));
    document.title = `${item.name} – TempestTrack`;
    const checklist = item.kind === 'tv' && item.episodes.length ? showEpisodes() : item.kind === 'anime' ? animeEpisodes() : null;
    view.content([banner(), h('div', { class: 'columns top' },
      h('div', { class: 'stack wide-gap span-5' }, tracking(), personal()),
      h('div', { class: 'stack wide-gap span-7' }, [checklist, information(), past()].filter(Boolean)),
      h('div', { class: 'span-12 stack wide-gap' }, peoplePanels(item.kind, credits, draw), related()))]);
  }

  view.content(loading());
  refresh();
  return () => { if (store.cards.has(id) && store.cards.get(id) !== mine) refresh(); };
}
