// The fixed lists, the collections of the user, and the page of one list.

import { call } from '../api.js';
import { attempt, backdrop, button, chip, confirm, cover, dialog, empty, h, iconButton, labelled, loading, menu, toast } from '../dom.js';
import { matches, plural, sorted } from '../format.js';
import { nextButton, titleCard, titleRow, titleTable, titles } from '../parts.js';
import { store, visible } from '../store.js';

function edit(list, done) {
  const name = h('input', { class: 'field', required: true, maxlength: '100', value: list?.name ?? '' });
  const description = h('textarea', { class: 'field', rows: '3', maxlength: '1000' }, list?.description ?? '');
  const form = h('form', { class: 'stack', style: 'gap: 14px' }, labelled('Name', name), labelled('Description', description));
  dialog(list ? 'Edit collection' : 'New collection', (close) => {
    const save = async () => {
      if (!form.reportValidity()) return;
      const values = { name: name.value, description: description.value };
      const saved = await attempt(() => (list ? call('update_list', { list_id: list.id, changes: values }) : call('create_list', values)));
      if (saved) { close(); done(saved); }
    };
    form.addEventListener('submit', (event) => { event.preventDefault(); save(); });
    return { content: form, end: [button('Cancel', close), button(list ? 'Save' : 'Create', save, { style: 'primary' })] };
  });
  name.focus();
}

export function lists(view) {
  let data = null;
  const tile = (list) => {
    const picture = [list.cover_title_id, ...list.titles].map((id) => store.cards.get(id)).find((card) => card?.cover || card?.banner);
    return h('a', { class: 'collection', href: `#/list/${list.id}` }, picture && backdrop(picture), h('div', { class: 'veil' }), h('div', { class: 'inner' },
      h('div', { class: 'head' }, h('span', { class: 'mono accent' }, list.fixed ? 'LIST' : 'COLLECTION'), h('span', { class: 'mono soft' }, list.count)),
      h('h2', { class: 'one-line' }, list.name), h('p', { class: 'small soft two-lines' }, list.description)));
  };
  const create = () => edit(null, (list) => { location.hash = `#/list/${list.id}`; });
  async function refresh() {
    try { data = await call('lists'); } catch (problem) { view.problem(problem); return; }
    const next = sorted(visible().filter((card) => card.status === 'planned' && card.favorite), 'added').concat(sorted(visible().filter((card) => card.status === 'planned' && !card.favorite), 'added')).slice(0, 4);
    view.header('My Lists', `${plural(data.own.length, 'collection')} · Watchlists & favorites`, button('New Collection', create, { style: 'primary', symbol: 'add' }));
    view.content([
      h('section', { class: 'grid-3' }, data.fixed.map(tile)),
      h('div', { class: 'head' }, h('h2', {}, 'Collections')),
      data.own.length ? h('section', { class: 'grid-3' }, data.own.map(tile)) : h('div', { class: 'panel' }, empty('collections_bookmark', 'Group titles of all categories as you like', button('New collection', create))),
      next.length > 0 && h('section', { class: 'panel' }, h('div', { class: 'head' }, h('h2', {}, 'Next in Your Plans'), h('a', { class: 'mono accent', href: '#/list/watchlist' }, 'Watchlist')), h('div', { class: 'grid-2' }, next.map((card) => titleRow(card))))]);
  }
  view.content(loading());
  refresh();
  return refresh;
}

export function list(view) {
  const [id] = view.parts;
  let data = null;
  const cards = () => data.titles.map((one) => store.cards.get(one)).filter(Boolean);
  const send = async (name, values) => { if (await attempt(async () => { await call(name, { list_id: id, ...values }); return true; })) await refresh(); };
  const put = (title, inside) => send('put_in_list', { title_id: title, inside });

  function choose() {
    const field = h('input', { class: 'field', type: 'search', placeholder: 'Search your library', 'aria-label': 'Search your library', oninput: () => draw_() });
    const box = h('div', { class: 'stack' });
    const draw_ = () => {
      const all = sorted(visible(), 'name').filter((card) => !field.value.trim() || matches(card, field.value)).slice(0, 40);
      box.replaceChildren(...(all.length ? all.map((card) => h('div', { class: 'row tight' }, cover(card, 'thumb'), h('span', { class: 'grow title one-line' }, card.name),
        chip(data.titles.includes(card.id) ? 'Added ✓' : 'Add', data.titles.includes(card.id), async () => { await put(card.id, !data.titles.includes(card.id)); draw_(); }))) : [empty('search', 'Nothing found in your library')]));
    };
    draw_();
    dialog(`Add to ${data.name}`, (close) => ({ content: [field, box], end: button('Done', close, { style: 'primary' }) }));
    field.focus();
  }

  function move(at, by) {
    const order = cards().map((card) => card.id);
    [order[at], order[at + by]] = [order[at + by], order[at]];
    return send('reorder_list', { title_ids: order });
  }

  function more(anchor) {
    menu(anchor, [
      ['edit', 'Edit name and description', () => edit(data, refresh)],
      data.titles.length > 0 && ['add_photo_alternate', 'Choose the cover', () => dialog('Choose the cover', (close) => ({
        content: h('div', { class: 'cards few' }, cards().map((card) => h('button', { type: 'button', class: 'card', 'aria-label': card.name, onclick: () => { close(); send('update_list', { changes: { cover_title_id: card.id } }); } }, cover(card)))),
        end: button('Automatic', () => { close(); send('update_list', { changes: { cover_title_id: null } }); }) }), { wide: true })],
      ['delete', 'Delete collection', async () => {
        if (!await confirm('Delete collection?', `${data.name}\n\nThe titles stay in your library.`, 'Delete')) return;
        if (await attempt(async () => { await call('delete_list', { list_id: id }); return true; })) {
          location.hash = '#/lists';
          toast(`${data.name} deleted`, { action: 'Undo', run: async () => { await attempt(() => call('restore_list', { list_id: id })); location.hash = `#/list/${id}`; } });
        }
      }]]);
  }

  async function refresh() {
    try { data = await call('list', { list_id: id }); } catch (problem) { view.header('List'); view.problem(problem); return; }
    const all = cards();
    const asList = data.fixed ? store.settings.view === 'list' : data.layout === 'list';
    view.header(h('div', {}, h('h1', {}, data.name)), `${plural(all.length, 'title')}${data.description ? ` · ${data.description}` : ''}`,
      button('My Lists', () => { location.hash = '#/lists'; }, { symbol: 'arrow_back' }),
      !data.fixed && [iconButton(asList ? 'grid_view' : 'view_list', asList ? 'Show as grid' : 'Show as list, to change the order', () => send('update_list', { changes: { layout: asList ? 'grid' : 'list' } })),
        button('Add titles', choose, { style: 'primary', symbol: 'add' }), iconButton('more_horiz', 'More actions', (event) => more(event.currentTarget))]);
    if (!all.length) {
      view.content(empty('format_list_bulleted', 'This list is empty', data.fixed ? h('a', { class: 'btn', href: '#/search' }, 'Find titles') : button('Add titles', choose)));
    } else if (asList && !data.fixed) {
      view.content(titleTable(all, (card, at) => [nextButton(card),
        at > 0 && iconButton('arrow_upward', `Move ${card.name} up`, () => move(at, -1), 'plain small'), at < all.length - 1 && iconButton('arrow_downward', `Move ${card.name} down`, () => move(at, 1), 'plain small'),
        iconButton('close', `Take ${card.name} out of the list`, () => put(card.id, false), 'plain small')]), 'wide');
    } else view.content(titles(all, asList ? 'list' : 'grid', titleCard), 'wide');
  }
  view.content(loading());
  refresh();
  return refresh;
}
