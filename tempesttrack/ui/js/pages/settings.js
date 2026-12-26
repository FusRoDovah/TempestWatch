// Settings, import, export and the storage on this computer.

import { call, fileData } from '../api.js';
import { attempt, button, confirm, dialog, h, icon, loading, notice, select, toast, toggle } from '../dom.js';
import { KINDS, SORTS, number, plural, size } from '../format.js';
import { android, cards, load, setting, store } from '../store.js';
import { devicesPanel } from './devices.js';
import { playerPanel, readingPanel } from './player.js';
import { videoPanel } from './videos.js';

export function settings(view) {
  let storage = null;
  let background = null;
  let looks = null; // the Tempest themes and Track's own choice

  const picker = h('input', { type: 'file', accept: '.json,.xml,.gz', onchange: async () => {
    const [file] = picker.files;
    picker.value = '';
    if (!file) return;
    const found = await attempt(async () => call('read_import', { name: file.name, data: await fileData(file) }));
    if (found) showImport(found);
  } });

  function showImport(found) {
    const backup = found.type === 'backup';
    const kinds = Object.entries(found.kinds).map(([kind, count]) => `${number(count)} ${KINDS[kind].name}`).join(' · ');
    const fact = (text, value) => h('div', { class: 'row tight' }, h('span', { class: 'grow' }, text), h('span', { class: 'title' }, number(value)));
    dialog(backup ? 'Restore a backup' : 'Import a list of MyAnimeList', (close) => {
      const run = async (mode, question) => {
        if (question && !await confirm(...question)) return;
        const count = await attempt(() => call('apply_import', { mode }));
        if (count === undefined) return;
        close();
        await load();
        toast(`${plural(count, 'title')} ${mode === 'replace' ? 'restored' : 'imported'}${backup ? '' : '. Covers and details are loaded in the background.'}`);
        refresh();
      };
      return {
        content: [h('p', { class: 'mono soft' }, found.name), h('div', { class: 'stack' }, fact(`Titles in the file: ${kinds}`, found.total), fact('New for your library', found.new), fact('Already in your library', found.known), backup && fact('Collections', found.lists)),
          found.sample.length > 0 && h('p', { class: 'small soft' }, `New: ${found.sample.join(', ')}${found.new > found.sample.length ? ' …' : ''}`),
          h('p', { class: 'small soft' }, 'Nothing has been changed yet. A safety copy of your library is made first.')],
        end: [
          backup ? button('Replace my library', () => run('replace', ['Replace the whole library?', `Your ${plural(found.current, 'title')}, collections and settings are replaced by the backup. The safety copy stays in the data folder.`, 'Replace']), { style: 'danger' })
            : found.known > 0 && button('Import, and overwrite known titles', () => run('overwrite', ['Overwrite known titles?', `Status, progress and rating of ${plural(found.known, 'title')} are taken from the file.`, 'Overwrite'])),
          button(backup ? 'Add what is missing' : 'Import new titles', () => run('add'), { style: 'primary', disabled: !found.new && !(backup && found.lists) })].filter(Boolean),
      };
    });
  }

  async function save(form) {
    const done = await attempt(() => call('export', { form }));
    if (done) toast(`Saved to ${done.path}${done.missing ? `. ${plural(done.missing, 'title')} without an id of MyAnimeList left out.` : ''}`);
  }

  async function showRemoved() {
    const list = await attempt(() => call('removed'));
    if (!list) return;
    dialog('Removed titles', (close) => ({
      content: list.length ? h('div', { class: 'stack' }, list.map((title) => h('div', { class: 'row tight' }, h('span', { class: 'grow one-line' }, title.name), h('span', { class: 'mono faint' }, KINDS[title.kind].one.toUpperCase()),
        button('Restore', async (event) => { const pressed = event.currentTarget; if (await attempt(() => call('restore_title', { title_id: title.id }))) { pressed.disabled = true; await load(); refresh(); } }, { style: 'small' })))) : h('p', { class: 'soft' }, 'There are no removed titles.'),
      end: [list.length > 0 && button('Delete for good', async () => {
        if (!await confirm('Delete for good?', `${plural(list.length, 'title')} with progress, ratings and notes. If they are still on AniList, the next sync brings them back.`, 'Delete')) return;
        if (await attempt(async () => { await call('purge_removed'); return true; })) { close(); refresh(); }
      }, { style: 'danger' }), button('Close', close)].filter(Boolean),
    }));
  }

  const panel = (name, text, ...children) => h('section', { class: 'panel' }, h('div', {}, h('h2', {}, name), text && h('p', { class: 'small soft' }, text)), children);
  const pick = (text, key, choices) => h('div', { class: 'row tight' }, h('span', { class: 'grow' }, text), select(choices, store.settings[key], (value) => setting(key, value), { class: 'field slim', 'aria-label': text }));
  const place = android() ? 'phone' : 'computer';
  const flip = (text, hint, key) => toggle(text, hint, store.settings[key], (on) => setting(key, on));

  /** Which Tempest theme Track uses. The same themes and settings are shared by every Tempest app. */
  function tempestPick() {
    if (!looks) return null;
    const fixed = looks.mode === 'global';
    const choices = [['', `Follow the global theme (${looks.globalName})`], ...looks.themes.map((one) => [one.id, one.name])];
    const control = select(choices, looks.own ?? '', async (value) => {
      const state = await attempt(() => call('set_tempest_theme', { theme: value || null }));
      if (state) { looks = state; window.tempestThemeChanged(); }
      draw();
    }, { class: 'field slim', 'aria-label': 'Tempest theme for TempestTrack', disabled: fixed });
    return h('div', { class: 'row tight', title: fixed ? 'TempestHome is set to use one theme for every app' : null },
      h('span', { class: 'grow' }, 'Tempest theme for Track'), control);
  }

  // Built once, because they load and keep their own state.
  const devices = devicesPanel(view, panel);
  const videos = !android() && videoPanel(view);
  let jump = view.parts[0] === 'devices';

  async function refresh() {
    [storage, background, looks] = await Promise.all([attempt(() => call('storage')), attempt(() => call('background')), attempt(() => call('tempest_themes'))]);
    draw();
  }

  function draw() {
    if (!storage || !background) return;
    const { settings: now } = store;
    view.header('Settings', 'Visible categories, local backups & tracker preferences', button('Export JSON Backup', () => save('json'), { style: 'primary', symbol: 'download' }));
    const pages = [['dashboard', 'Dashboard'], ...now.kinds.map((kind) => [kind, KINDS[kind].page]), ['lists', 'My Lists'], ['discover', 'Discover'], ['statistics', 'Statistics']];
    view.content([
      android() && devices,
      panel('Library Categories', 'Choose which media types appear in your library and dashboard.', h('div', { class: 'grid-2' }, Object.keys(KINDS).map((kind) =>
        toggle(`${KINDS[kind].name} (${number(cards(kind).length)})`, null, now.kinds.includes(kind), async (on, box) => {
          const kinds = on ? [...now.kinds, kind] : now.kinds.filter((one) => one !== kind);
          if (!kinds.length) { box.checked = true; toast('At least one category has to stay', { failed: true }); return; }
          if (!kinds.includes(now.start_page) && now.start_page in KINDS) await setting('start_page', 'dashboard');
          await setting('kinds', kinds);
        })))),
      panel('General', null, h('div', { class: 'grid-2' }, pick('Open at the start', 'start_page', pages), pick('Library view', 'view', [['grid', 'Grid'], ['list', 'List']]))),
      panel('Appearance', null, h('div', { class: 'grid-2' }, pick('Theme', 'theme', [['dark', 'Dark'], ['light', 'Light'], ['system', android() ? 'Like the phone' : 'Like Windows'], ['tempest', 'Tempest theme']]), pick('Size of covers', 'card_size', [['small', 'Small'], ['normal', 'Normal'], ['large', 'Large']]),
        now.theme === 'tempest' && tempestPick(),
        flip(now.theme === 'tempest' ? 'Background art of the theme' : 'Slimes in the background', null, 'ornaments'), flip('Animations', null, 'motion'))),
      panel('Library and Progress', null, h('div', { class: 'grid-2' }, pick('Sort by', 'sort', SORTS), pick('New titles start as', 'add_status', [['planned', 'Planned'], ['current', 'Watching / Reading'], ['completed', 'Completed'], ['paused', 'On Hold']]),
        flip('Complete automatically', 'When the last episode or chapter of a finished title is marked', 'auto_complete'), flip('Fill in dates', 'Started and completed, when they happen', 'auto_dates'))),
      panel('Dashboard', 'Sections and their order are set on the dashboard itself.', h('div', { class: 'actions' }, h('a', { class: 'btn', href: '#/dashboard' }, icon('dashboard'), 'Open the dashboard'))),
      panel('Metadata and Sync', 'Services, keys, refresh and AniList are on their own page.', h('div', { class: 'grid-2' }, pick('Country for TV schedules', 'country', [['US', 'United States'], ['GB', 'United Kingdom'], ['DE', 'Germany'], ['FR', 'France'], ['CA', 'Canada'], ['AU', 'Australia'], ['JP', 'Japan'], ['KR', 'South Korea'], ['ES', 'Spain'], ['IT', 'Italy'], ['NL', 'Netherlands'], ['SE', 'Sweden'], ['BR', 'Brazil']]),
        h('a', { class: 'row tight', href: '#/providers' }, h('span', { class: 'grow' }, 'Providers and AniList sync'), icon('chevron_right')))),
      panel('Notifications', android() ? 'The phone tells you when something new is out. While the app is closed it looks about once an hour, so a message can come a little later.' : 'Windows tells you when something new is out. TempestTrack has to be running for this, also without its window.', h('div', { class: 'grid-2' },
        pick('New releases of', 'notify', [['watching', 'What I watch and read'], ['planned', 'That, and what I plan'], ['off', 'Nothing']]),
        h('div', { class: 'row tight' }, h('span', { class: 'grow' }, 'See how it looks'), button('Show one', () => attempt(() => call('test_notice')), { style: 'small', disabled: !background.window })),
        !android() && flip('Keep running when closed', 'The window closes, the icon next to the clock stays. Quit with a right click on it', 'background'),
        !android() && toggle('Start with Windows', background.possible ? 'Without a window, only as the icon next to the clock' : 'Not possible when started from source', background.autostart, async (on, box) => {
          const state = await attempt(() => call('set_autostart', { on }));
          if (state) background = state; else box.checked = !on;
        })),
      ),
      videos,
      !android() && devices,
      !android() && playerPanel(view, panel, flip),
      !android() && readingPanel(view, panel, flip),
      panel('Privacy', `Your library, notes and history stay on this ${place}${android() ? ', and on your computer if you connect it' : ', and on your phone if you connect it'}. Only search words and the titles you look up go to the services, and list entries go to AniList if you connect it.`,
        flip('Connect to metadata services', 'Switch this off to use TempestTrack completely offline', 'online'),
        !android() && flip('Share with TempestHome', 'What you are watching and upcoming episode releases, for the dashboard and calendar of TempestHome. Stays on this computer, in the shared Tempest folder', 'home_share')),
      panel('Import and Export', 'JSON contains everything and can be restored. CSV is for spreadsheets. MyAnimeList files work in both directions.', h('div', { class: 'actions', style: 'flex-wrap: wrap' },
        button('Import or restore…', () => picker.click(), { style: 'primary', symbol: 'upload' }), button('JSON backup', () => save('json'), { symbol: 'download' }), button('CSV table', () => save('csv'), { symbol: 'download' }),
        button('Anime for MyAnimeList', () => save('mal-anime'), { symbol: 'download' }), button('Manga for MyAnimeList', () => save('mal-manga'), { symbol: 'download' }))),
      h('section', { class: 'panel' }, h('div', { class: 'head' }, h('div', {}, h('h2', {}, 'Local SQLite Storage'), h('p', { class: 'small soft' }, 'All tracking history is stored locally with zero cloud dependency.')),
        h('span', { class: 'mono good' }, `${size(storage.database + storage.covers)} USED`)),
      h('div', { class: 'row' }, h('span', { class: 'grow mono one-line', title: storage.file }, android() ? 'Only this app can open it' : storage.file), button('Verify DB', async () => {
        const problems = await attempt(() => call('verify'));
        if (problems) problems.length ? toast(`Problems found: ${problems.slice(0, 3).join(', ')}`, { failed: true }) : toast('The database is fine');
      }, { style: 'small' }), !android() && button('Open folder', () => attempt(() => call('open_folder')), { style: 'small' })),
      h('p', { class: 'small soft' }, `Library ${size(storage.database)} · Covers ${size(storage.covers)} · ${plural(storage.copies.length, 'safety copy', 'safety copies')} in the folder “backups”, made daily and before every sync, import and update`),
      h('div', { class: 'actions' }, button(`Removed titles (${storage.removed})`, showRemoved, { symbol: 'delete' }))),
      !store.settings.online && notice('TempestTrack is offline. Covers that are not stored yet cannot be shown.'),
      h('p', { class: 'small faint' }, `TempestTrack ${store.version} · Data from Kitsu, AniList, TVmaze (CC BY-SA 4.0) and TMDB. This product uses the TMDB API but is not endorsed or certified by TMDB.`),
    ].filter(Boolean), 'narrow');
    if (jump) { jump = false; document.getElementById('devices')?.scrollIntoView(); }
  }

  view.header('Settings', 'Visible categories, local backups & tracker preferences');
  view.content(loading());
  refresh();
  return draw;
}
