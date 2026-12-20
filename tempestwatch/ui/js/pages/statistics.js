// Numbers about the user's own activity. Estimates say that they are estimates.

import { call } from '../api.js';
import { empty, h, loading } from '../dom.js';
import { KINDS, duration, number, plural } from '../format.js';
import { kindChips, titleRow } from '../parts.js';
import { store } from '../store.js';
import { activityChart, barList, ratingChart, ringChart } from './charts.js';

let chosen = null;

export function statistics(view) {
  let data = null;

  async function refresh() {
    try {
      data = await call('statistics');
    } catch (problem) {
      view.problem(problem);
      return;
    }
    draw();
  }

  function draw() {
    view.header('Statistics', 'Personal watch time, reading pace & completion metrics');
    if (!data.total) {
      view.content(empty('bar_chart', 'Add titles to your library to see statistics'));
      return;
    }
    const kinds = store.settings.kinds.includes(chosen) ? [chosen] : store.settings.kinds;
    if (!store.settings.kinds.includes(chosen)) chosen = null;
    const sum = (field, among = kinds) => kinds.filter((kind) => among.includes(kind)).reduce((all, kind) => all + data.kinds[kind][field], 0);
    const minutes = sum('minutes', ['anime', 'tv', 'movie']);
    const guessed = sum('guessed', ['anime', 'tv', 'movie']);
    const tile = (name, value, text, style = '') => h('div', { class: 'tile' }, h('span', { class: 'mono soft' }, name), h('span', { class: `value ${style}` }, value), h('span', { class: 'small soft' }, text));
    const panel = (name, note, width, ...children) => h('section', { class: `panel ${width}` }, h('div', { class: 'head' }, h('h2', {}, name), note && h('span', { class: 'mono soft' }, note)), children);

    const tiles = [
      kinds.some((kind) => kind !== 'manga') && tile('TIME WATCHED · ESTIMATE', `≈ ${duration(minutes)}`, guessed ? `${number(guessed)} without a known length use an average` : 'From the listed lengths', 'accent'),
      kinds.some((kind) => ['anime', 'tv'].includes(kind)) && tile('EPISODES', number(sum('units', ['anime', 'tv'])), 'Exact, with rewatches'),
      kinds.includes('manga') && tile('CHAPTERS', number(data.kinds.manga.units), `${plural(data.kinds.manga.volumes, 'volume')} · ≈ ${duration(data.kinds.manga.minutes)} of reading`, 'violet'),
      kinds.includes('movie') && tile('MOVIES WATCHED', number(data.kinds.movie.units), `${plural(data.kinds.movie.repeats, 'rewatch', 'rewatches')} included`, 'good'),
      !chosen && tile('MEAN SCORE', data.mean?.toFixed(1) ?? '–', `Across ${number(data.rated)} rated`, 'warm'),
    ].filter(Boolean);
    const genres = new Map();
    for (const kind of kinds) for (const [genre, count] of data.genres[kind]) genres.set(genre, (genres.get(genre) ?? 0) + count);
    const recent = data.recent.map((id) => store.cards.get(id)).filter((card) => card && kinds.includes(card.kind)).slice(0, 4);

    view.content([
      kindChips(chosen, 'Everything', (kind) => { chosen = kind; draw(); }),
      h('section', { class: 'tiles' }, tiles),
      h('div', { class: 'columns' },
        panel('Completion Rate', `${sum('completed')} / ${sum('titles')}`, 'span-5', ringChart(sum('completed'), sum('titles'), 'COMPLETED')),
        !chosen && panel('Last 7 Days', 'Exact', 'span-7', activityChart(data.week, 'day')),
        panel('Genres', 'Titles you started', chosen ? 'span-7' : 'span-5', genres.size ? barList([...genres].sort((a, b) => b[1] - a[1]).slice(0, 10)) : empty('category', 'No genres known yet')),
        !chosen && panel('Last 12 Months', 'Exact', 'span-7', activityChart(data.months, 'month')),
        !chosen && panel('My Ratings', `Mean ${data.mean?.toFixed(1) ?? '–'}`, 'span-5', data.rated ? ratingChart(data.ratings) : empty('star', 'Nothing rated yet')),
        !chosen && panel('By Category', null, 'span-7', h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'CATEGORY'), ['TITLES', 'COMPLETED', 'EPISODES / CHAPTERS', 'REPEATS'].map((name) => h('th', { class: 'number' }, name)))),
          h('tbody', {}, kinds.map((kind) => h('tr', {}, h('td', {}, KINDS[kind].name), ['titles', 'completed', 'units', 'repeats'].map((field) => h('td', { class: 'number' }, number(data.kinds[kind][field])))))))),
        panel('Recently Completed', null, 'span-12', recent.length ? h('div', { class: 'grid-2' }, recent.map((card) => titleRow(card))) : empty('check_circle', 'Nothing completed yet')))]);
  }

  view.content(loading());
  refresh();
  return refresh;
}
