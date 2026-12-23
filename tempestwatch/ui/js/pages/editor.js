// Dialogs to add a title by hand, to correct its data, and to connect it with a service.

import { call } from '../api.js';
import { attempt, button, chip, cover, dialog, empty, h, labelled, loading, select, toast } from '../dom.js';
import { CATEGORIES, KINDS, RELEASES, releaseName, statusName, statusesOf } from '../format.js';
import { put, store } from '../store.js';

const count = (value) => (value === '' ? null : Number(value));

/** The fields of a title. Returns the elements and a function that reads them. */
function fields(kind, title = {}) {
  const input = (value, props = {}) => h('input', { class: 'field', value: value ?? '', ...props });
  const whole = (value, max = 100000) => input(value, { type: 'number', min: '1', max: String(max), step: '1' });
  const all = {
    name: input(title.name, { required: true, maxlength: '500' }),
    ...(kind === 'manga' ? { category: select(Object.entries(CATEGORIES).map(([key, c]) => [key, c.one]), title.category ?? 'manga') } : {}),
    year: whole(title.year, 2200),
    start_date: input(title.start_date, { placeholder: '2024-05-31', pattern: '\\d{4}(-\\d\\d(-\\d\\d)?)?', title: 'A date such as 2024-05-31, a month such as 2024-05, or a year' }),
    ...(kind === 'movie' ? {} : { units: whole(title.units) }),
    ...(kind === 'manga' ? { volumes: whole(title.total_volumes) } : { runtime: whole(title.runtime, 5000) }),
    ...(kind === 'movie' ? {} : { release_status: select([['', 'Unknown'], ...Object.keys(RELEASES).map((key) => [key, releaseName(kind, key)])], title.release_status) }),
    studio: input(title.studio, { maxlength: '300' }),
    genres: input((title.genres ?? []).join(', '), { placeholder: 'Fantasy, Drama' }),
    description: h('textarea', { class: 'field', rows: '5', maxlength: '20000' }, title.description ?? ''),
  };
  const names = {
    name: 'Title', category: 'Category', year: 'Year', start_date: 'Release date', units: `Number of ${KINDS[kind].unit}s, if known`, volumes: 'Number of volumes, if known',
    runtime: kind === 'movie' ? 'Length in minutes' : 'Minutes per episode', release_status: kind === 'tv' ? 'Series status' : 'Release status',
    studio: { manga: 'Magazine or publisher', tv: 'Network' }[kind] ?? 'Studio', genres: 'Genres, separated by commas', description: 'Description',
  };
  const short = Object.keys(all).filter((key) => !['name', 'genres', 'description'].includes(key));
  const form = h('form', { class: 'stack', style: 'gap: 14px', onsubmit: (event) => event.preventDefault() },
    labelled(names.name, all.name), h('div', { class: 'grid-2' }, short.map((key) => labelled(names[key], all[key]))),
    labelled(names.genres, all.genres), labelled(names.description, all.description));
  const read = () => {
    if (!form.reportValidity()) return null;
    const values = {};
    for (const [key, element] of Object.entries(all)) {
      const value = element.value.trim();
      if (element.type === 'number') values[key] = count(value);
      else if (key === 'genres') values[key] = [...new Set(value.split(',').map((name) => name.trim()).filter(Boolean))];
      else if (key === 'category') { if (value !== (title.id ? title.category : 'manga')) values[key] = value; }
      else if (key === 'start_date' || key === 'release_status') values[key] = value || null;
      else values[key] = value;
    }
    return values;
  };
  return { form, read, first: all.name };
}

export function addManual(kind = store.settings.kinds[0], name = '', category = null) {
  let parts;
  let status = 'planned';
  const box = h('div', { class: 'stack', style: 'gap: 14px' });
  const draw = () => {
    const old = parts?.first.value ?? name;
    parts = fields(kind, { name: old, category });
    if (!statusesOf(kind).includes(status)) status = 'planned';
    const picker = h('div', { class: 'chips' });
    const pick = () => picker.replaceChildren(...statusesOf(kind).map((key) => chip(statusName(kind, key), key === status, () => { status = key; pick(); })));
    pick();
    box.replaceChildren(h('div', { class: 'chips' }, Object.keys(KINDS).map((key) => chip(KINDS[key].one, key === kind, () => { kind = key; draw(); }))), parts.form, picker);
  };
  draw();
  dialog('Add a title by hand', (close) => ({
    content: box,
    end: [button('Cancel', close), button('Add to library', async () => {
      const values = parts.read();
      if (!values) return;
      const added = await attempt(() => call('add_manual', { kind, fields: values, status }));
      if (!added) return;
      close();
      put(added.card);
      if (!added.new) toast('This title was already in your library');
      location.hash = `#/title/${added.id}`;
    }, { style: 'primary' })],
  }));
  parts.first.focus();
}

export function editTitle(title, done) {
  const parts = fields(title.kind, title);
  dialog('Edit title', (close) => ({
    content: [title.source !== 'manual' && h('p', { class: 'small soft' }, 'Your corrections stay when the data is refreshed. Enter the original value again to take one back.'), parts.form],
    end: [button('Cancel', close), button('Save', async () => {
      const values = parts.read();
      if (!values) return;
      const before = { ...title, volumes: title.total_volumes };
      const edits = Object.fromEntries(Object.entries(values).filter(([key, value]) =>
        JSON.stringify(value || null) !== JSON.stringify((key === 'genres' ? [...(before.genres ?? [])] : before[key]) || null)));
      if (Object.keys(edits).length) {
        const card = await attempt(() => call('update', { title_id: title.id, changes: { edits } }));
        if (!card) return;
        put(card);
      }
      close();
      done();
    }, { style: 'primary' })],
  }));
}

/** Look for the title at the service of its category and take over the data. */
export function findMetadata(title, done) {
  const results = h('div', { class: 'stack' });
  const field = h('input', { class: 'field', type: 'search', value: title.name, 'aria-label': 'Title' });
  dialog('Find metadata', (close) => {
    const look = async () => {
      results.replaceChildren(loading());
      try {
        const reply = await call('search', { text: field.value, kinds: [title.kind] });
        const found = reply.results[title.kind];
        results.replaceChildren(...(reply.problems[title.kind] ? [empty('error', reply.problems[title.kind])] : found.length ? found.map((item) =>
          h('div', { class: 'row tight' }, cover(item, 'thumb'),
            h('div', { class: 'grow' }, h('span', { class: 'title one-line' }, item.name), h('span', { class: 'small soft' }, [item.year, item.format, item.studio].filter(Boolean).join(' · '))),
            button('Use this', async (event) => {
              event.currentTarget.disabled = true;
              const ok = await attempt(() => call('connect_title', { title_id: title.id, provider: item.provider, kind: item.kind, external_id: item.external_id }));
              if (ok) { close(); toast('Metadata updated'); done(); }
            }, { style: 'small', disabled: Boolean(item.title_id) && item.title_id !== title.id }))) : [empty('search', 'Nothing found')]));
      } catch (problem) {
        results.replaceChildren(empty('error', problem.message));
      }
    };
    look();
    return { content: [h('form', { class: 'actions', onsubmit: (event) => { event.preventDefault(); look(); } }, field, h('button', { class: 'btn primary' }, 'Search')), results] };
  }, { wide: true });
}
