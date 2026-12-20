// The charts. Each has a tooltip for mouse and keyboard, and its numbers as a table.

import { h } from '../dom.js';
import { number } from '../format.js';

const SERIES = [['episode', 'Episodes', 's1'], ['chapter', 'Chapters', 's2'], ['movie', 'Movies', 's3']];

function tip(text) {
  const show = (event) => {
    document.getElementById('tip')?.remove();
    const box = h('div', { id: 'tip' }, text);
    document.body.append(box);
    const spot = event.currentTarget.getBoundingClientRect();
    box.style.left = `${Math.max(8, Math.min(spot.left + spot.width / 2 - box.offsetWidth / 2, innerWidth - box.offsetWidth - 8))}px`;
    box.style.top = `${Math.max(8, spot.top - box.offsetHeight - 6)}px`;
  };
  const hide = () => document.getElementById('tip')?.remove();
  return { onpointerenter: show, onpointerleave: hide, onfocus: show, onblur: hide, tabindex: '0', 'aria-label': text.replaceAll('\n', ', '), role: 'img' };
}
addEventListener('hashchange', () => document.getElementById('tip')?.remove());

const table = (head, rows) => h('details', {}, h('summary', {}, 'Show as table'), h('table', {},
  h('thead', {}, h('tr', {}, head.map((name, at) => h('th', { class: at ? 'number' : '' }, name)))),
  h('tbody', {}, rows.map((row) => h('tr', {}, row.map((value, at) => h('td', { class: at ? 'number' : '' }, typeof value === 'number' ? number(value) : value)))))));

/** Episodes, chapters and movies per day or month, stacked. */
export function activityChart(list, key) {
  const names = list.map((entry) => new Date(`${entry[key]}${key === 'month' ? '-01' : ''}T12:00`)
    .toLocaleDateString('en-GB', key === 'month' ? { month: 'short' } : { weekday: 'short' }));
  const sum = (entry) => SERIES.reduce((all, [unit]) => all + entry[unit], 0);
  const top = Math.max(1, ...list.map(sum));
  const used = SERIES.filter(([unit]) => list.some((entry) => entry[unit]));
  return h('div', { class: 'stack', style: 'gap: 14px' },
    h('div', { class: 'columns-chart' }, list.map((entry, at) => {
      const parts = SERIES.filter(([unit]) => entry[unit]).reverse();
      return h('div', { class: 'slot', ...tip([names[at], ...SERIES.map(([unit, name]) => `${name}: ${number(entry[unit])}`)].join('\n')) },
        sum(entry) > 0 && h('span', { class: 'cap' }, number(sum(entry))),
        parts.map(([unit, , style], place) => h('i', { class: `${style} ${place ? '' : 'first'}`, style: `height: max(2px, ${(entry[unit] / top) * 118}px)` })));
    })),
    h('div', { class: 'axis mono soft' }, names.map((name) => h('span', {}, name))),
    used.length > 1 && h('div', { class: 'legend small soft' }, used.map(([, name, style]) => h('span', {}, h('i', { class: style }), name))),
    used.length === 1 && h('p', { class: 'small soft' }, `Only ${used[0][1].toLowerCase()} in this time`),
    !used.length && h('p', { class: 'small soft' }, 'Nothing recorded in this time'),
    table([key === 'month' ? 'MONTH' : 'DAY', ...SERIES.map(([, name]) => name.toUpperCase())], list.map((entry, at) => [names[at], ...SERIES.map(([unit]) => entry[unit])])));
}

/** How often each whole rating was given. */
export function ratingChart(counts) {
  const top = Math.max(1, ...counts);
  return h('div', { class: 'stack', style: 'gap: 14px' },
    h('div', { class: 'columns-chart' }, counts.map((count, at) => h('div', { class: 'slot', ...tip(`Rating ${at + 1}: ${number(count)}`) },
      count > 0 && h('span', { class: 'cap' }, number(count)), count > 0 && h('i', { class: 's1 first', style: `height: max(2px, ${(count / top) * 118}px)` })))),
    h('div', { class: 'axis mono soft' }, counts.map((_, at) => h('span', {}, at + 1))),
    table(['RATING', 'TITLES'], counts.map((count, at) => [String(at + 1), count])));
}

/** Names with bars and their number. */
export function barList(rows, style = 's1') {
  const top = Math.max(1, ...rows.map(([, count]) => count));
  return h('div', { class: 'across' }, rows.flatMap(([name, count]) => [h('span', { class: 'small one-line' }, name),
    h('span', { class: 'track' }, h('i', { class: style, style: `width: ${(count / top) * 100}%` })), h('span', { class: 'mono soft', style: 'text-align: right' }, number(count))]));
}

/** A share of a whole. */
export function ringChart(part, whole, name) {
  const share = whole ? part / whole : 0;
  const around = 2 * Math.PI * 70;
  const box = h('div', { class: 'ring-chart' });
  const text = `${Math.round(share * 100)}%`;
  box.innerHTML = `<svg viewBox="0 0 156 156" role="img"><circle cx="78" cy="78" r="70" fill="none" stroke="var(--high)" stroke-width="14"/>
    <circle cx="78" cy="78" r="70" fill="none" stroke="var(--accent)" stroke-width="14" stroke-linecap="${share ? 'round' : 'butt'}" stroke-dasharray="${share * around} ${around}" transform="rotate(-90 78 78)"/>
    <text x="78" y="84" text-anchor="middle" fill="var(--text)" style="font: 700 34px 'Space Grotesk'">${text}</text>
    <text x="78" y="104" text-anchor="middle" fill="var(--soft)" style="font: 400 11px 'Space Mono'">${name}</text></svg>`;
  box.firstChild.setAttribute('aria-label', `${text} ${name.toLowerCase()}`);
  return box;
}
