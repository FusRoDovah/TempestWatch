// The people of a title: characters with their actors or voice actors, and the people who made it.

import { button, chip, h } from '../dom.js';

let language = 'Japanese'; // the voices chosen last, kept while TempestTrack is open
const FEW = { cast: 12, staff: 10 };
const open = { cast: false, staff: false };

const initials = (name) => (name ?? '').split(/[\s-]+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join('').toUpperCase();
const face = (source, name) => h('span', { class: 'cover thumb face mono' }, initials(name),
  source && h('img', { src: source, alt: '', loading: 'lazy', decoding: 'async', referrerpolicy: 'no-referrer', onerror: (event) => event.target.remove() }));

/** Panels for the credits of a title, or nothing. `redraw` draws the page again after a choice. */
export function peoplePanels(kind, credits, redraw) {
  if (!credits) return [];
  const { cast, staff } = credits;
  const drawn = (list, part) => (open[part] ? list : list.slice(0, FEW[part]));
  const more = (list, part) => list.length > FEW[part] && button(open[part] ? 'Show fewer' : `Show all ${list.length}`, () => { open[part] = !open[part]; redraw(); }, { style: 'small' });
  const panels = [];

  const voiced = cast.some((role) => role.actors.some((actor) => actor.language && actor.language !== 'Voice'));
  if (cast.length && voiced) {
    const languages = [...new Set(cast.flatMap((role) => role.actors.map((actor) => actor.language)))]
      .sort((one, other) => cast.filter((role) => role.actors.some((a) => a.language === other)).length - cast.filter((role) => role.actors.some((a) => a.language === one)).length);
    const chosen = languages.includes(language) ? language : languages[0];
    panels.push(h('section', { class: 'panel' },
      h('div', { class: 'head' }, h('h2', {}, 'Characters & Voice Actors'), h('span', { class: 'mono soft' }, `${cast.length} CHARACTERS`)),
      languages.length > 1 && h('div', { class: 'chips' }, languages.slice(0, 8).map((one) => chip(one, one === chosen, () => { language = one; redraw(); }))),
      h('div', { class: 'grid-2 people' }, drawn(cast, 'cast').map((role) => {
        const voices = role.actors.filter((actor) => actor.language === chosen);
        return h('div', { class: 'row tight person' }, face(role.image, role.name),
          h('span', { class: 'grow' }, h('span', { class: 'title one-line' }, role.name), h('span', { class: `mono one-line ${role.main ? 'accent' : 'faint'}` }, role.main ? 'MAIN' : 'SUPPORTING')),
          h('span', { class: 'grow end' }, h('span', { class: 'title one-line' }, voices.map((actor) => actor.name).join(', ') || '–'), h('span', { class: 'mono faint one-line' }, chosen.toUpperCase())),
          face(voices[0]?.image, voices[0]?.name));
      })), more(cast, 'cast')));
  } else if (cast.length) {
    const acted = cast.some((role) => role.actors.length);
    panels.push(h('section', { class: 'panel' },
      h('div', { class: 'head' }, h('h2', {}, acted ? 'Cast' : 'Characters'), h('span', { class: 'mono soft' }, `${cast.length} ${acted ? 'ROLES' : 'CHARACTERS'}`)),
      h('div', { class: 'grid-3 people' }, drawn(cast, 'cast').map((role) => (acted
        ? h('div', { class: 'row tight person' }, face(role.actors[0]?.image ?? role.image, role.actors[0]?.name),
          h('span', { class: 'grow' }, h('span', { class: 'title one-line' }, role.actors.map((actor) => actor.name).join(', ')),
            h('span', { class: 'small soft one-line' }, role.actors.some((actor) => actor.language === 'Voice') ? `voice of ${role.name}` : `as ${role.name}`)))
        : h('div', { class: 'row tight person' }, face(role.image, role.name), h('span', { class: 'grow' }, h('span', { class: 'title one-line' }, role.name),
          h('span', { class: `mono one-line ${role.main ? 'accent' : 'faint'}` }, role.main ? 'MAIN' : 'SUPPORTING')))))), more(cast, 'cast')));
  }

  if (staff.length) {
    const name = { manga: 'Authors & Staff', tv: 'Crew', movie: 'Crew' }[kind] ?? 'Staff';
    panels.push(h('section', { class: 'panel' },
      h('div', { class: 'head' }, h('h2', {}, name), h('span', { class: 'mono soft' }, `${staff.length} PEOPLE`)),
      h('div', { class: 'grid-3 people' }, drawn(staff, 'staff').map((person) => h('div', { class: 'row tight person' }, face(person.image, person.name),
        h('span', { class: 'grow' }, h('span', { class: 'title one-line' }, person.name), h('span', { class: 'mono accent two-lines' }, person.job.toUpperCase()))))),
      more(staff, 'staff')));
  }
  if (panels.length) panels.push(h('p', { class: 'small faint' }, `People from ${credits.service}`));
  return panels;
}
