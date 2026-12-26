// Metadata services, and the synchronisation with AniList.

import { call } from '../api.js';
import { attempt, button, confirm, dialog, h, icon, labelled, loading, notice, select, toast, toggle } from '../dom.js';
import { KINDS, ago, day, number, plural, score, statusName } from '../format.js';
import { android, reload, setting, store } from '../store.js';

const FIELDS = { status: 'Status', progress: 'Progress', volumes: 'Volumes', rating: 'Rating', repeats: 'Repeats', started: 'Started', completed: 'Completed' };

/** Wait for work in the background. `report` gets the numbers for a progress display. */
export async function finished(start, report = () => {}) {
  const { number: mine } = await start;
  for (;;) {
    const { job } = await call('status');
    if (job.number !== mine) throw new Error('The work was replaced by another one');
    if (!job.name) {
      if (job.error) throw new Error(job.error);
      return job.result;
    }
    report(job.done, job.total);
    await new Promise((resolve) => { setTimeout(resolve, 400); });
  }
}

const shown = (kind, field, value) => {
  if (value === null || value === undefined || value === '') return '–';
  if (field === 'status') return statusName(kind, value);
  if (field === 'rating') return score(value);
  return ['started', 'completed'].includes(field) ? day(value) : String(value);
};

/** Look first, then ask, then do it. */
export function syncDialog(user = null) {
  let plan = null;
  let working = false;
  const box = h('div', { class: 'stack', style: 'gap: 16px' }, loading(), h('p', { class: 'soft', style: 'text-align: center' }, 'Reading the lists. Large lists take a moment, because AniList limits the speed.'));
  const go = button('Sync now', run, { style: 'primary', disabled: true });
  const window_ = dialog(user ? `Import the list of ${user}` : 'Sync with AniList', (close) => ({ content: box, end: [button('Close', close), go] }),
    { wide: true, closed: () => { if (working) toast('The sync continues in the background'); } });

  function draw() {
    const c = plan.counts;
    const line = (symbol, count, text) => count > 0 && h('div', { class: 'row tight' }, icon(symbol, 'accent'), h('span', { class: 'grow' }, text), h('span', { class: 'title' }, number(count)));
    const nothing = !c.add_local && !c.add_remote && !c.change_local && !c.change_remote;
    go.textContent = user ? 'Import' : 'Sync now';
    go.disabled = nothing && (user !== null || store.synced);
    if (nothing && !go.disabled) go.textContent = 'Finish';
    const open = plan.steps.filter((step) => step.action !== 'skipped');
    const skipped = plan.steps.filter((step) => step.action === 'skipped');
    box.replaceChildren(...[
      h('div', { class: 'stack' }, line('download', c.add_local, 'New in your library'), line('edit', c.change_local, 'Changed in your library'),
        line('upload', c.add_remote, 'New on AniList'), line('edit', c.change_remote, 'Changed on AniList'), line('info', c.skipped, 'Left alone')),
      nothing && notice(`Everything is up to date: ${plural(c.same, 'title')}.`),
      !nothing && h('p', { class: 'small soft' }, 'Nothing is deleted on either side. A safety copy of your library is made first.'),
      open.length > 0 && h('details', { open: open.length <= 12 }, h('summary', {}, `Show the changes (${number(open.length + plan.more)})`), h('div', { class: 'stack scroll', style: 'max-height: 300px; margin-top: 8px' }, open.map((step) =>
        h('div', { class: 'row tight' }, h('div', { class: 'grow' }, h('span', { class: 'title one-line' }, step.name),
          h('span', { class: 'small soft' }, step.action === 'add_local' ? 'New in your library' : step.action === 'add_remote' ? 'New on AniList'
            : [...step.local.map((change) => `Here: ${FIELDS[change.field]} ${shown(step.kind, change.field, change.from)} → ${shown(step.kind, change.field, change.to)}`),
              ...step.remote.map((change) => `AniList: ${FIELDS[change.field]} ${shown(step.kind, change.field, change.from)} → ${shown(step.kind, change.field, change.to)}`)].join(' · '))),
        h('span', { class: 'mono faint' }, KINDS[step.kind].one.toUpperCase()))), plan.more > 0 && h('p', { class: 'small faint' }, `and ${number(plan.more)} more`))),
      skipped.length > 0 && h('details', {}, h('summary', {}, `Left alone (${number(skipped.length)})`), h('div', { class: 'stack scroll', style: 'max-height: 220px; margin-top: 8px' }, skipped.map((step) =>
        h('div', { class: 'row tight' }, h('div', { class: 'grow' }, h('span', { class: 'title one-line' }, step.name), h('span', { class: 'small soft' }, step.note)))))),
    ].filter(Boolean));
  }

  async function run() {
    go.disabled = true;
    working = true;
    const line = h('i', { style: 'width: 0' });
    const text = h('p', { class: 'soft' }, 'Saving…');
    box.replaceChildren(text, h('div', { class: 'bar thick' }, line), !user && button('Stop', () => call('cancel_job'), { style: 'small' }) || '');
    try {
      const result = await finished(call('apply_sync', { plan_id: plan.id }), (done, total) => {
        line.style.width = `${total ? (done / total) * 100 : 0}%`;
        text.textContent = `${number(done)} of ${plural(total, 'title')}`;
      });
      await reload();
      box.replaceChildren(h('p', {}, `Done: ${plural(result.done, 'title')}.`), ...(result.problems.length ? [notice(result.problems.join('\n'), true)] : []),
        h('p', { class: 'small soft' }, `Covers are loaded in the background and stay on this ${android() ? 'phone' : 'computer'}.`));
      if (!window_.isConnected) toast(`Sync finished: ${plural(result.done, 'title')}`);
    } catch (problem) {
      box.replaceChildren(notice(problem.message, true));
    }
    working = false;
  }

  finished(call('plan_sync', { user })).then((found) => { plan = found; draw(); }, (problem) => box.replaceChildren(notice(problem.message, true)));
  return window_;
}

function connectDialog(account, done) {
  const client = h('input', { class: 'field', inputmode: 'numeric', value: account.client_id, placeholder: 'The one of TempestTrack' });
  const token = h('input', { class: 'field', placeholder: 'Only if the browser could not come back by itself', autocomplete: 'off' });
  const state = h('div', {});
  let timer = 0;
  const address = h('input', { class: 'field', readonly: true, value: account.redirect, onfocus: (event) => event.target.select() });
  const ready = (user, close) => { clearInterval(timer); store.account = user; close(); toast(`Connected as ${user}`); done(); };
  dialog('Connect AniList', (close) => ({
    content: [
      h('p', { class: 'soft' }, 'AniList opens in your browser. Log in there and allow the access for TempestTrack. Your password stays with AniList.'), state,
      h('details', {}, h('summary', {}, 'The browser did not come back?'), h('div', { class: 'stack', style: 'margin-top: 8px' }, h('p', { class: 'small soft' }, 'Copy the whole address of the last page and paste it here.'),
        h('div', { class: 'actions' }, token, button('Use', async () => { const user = await attempt(() => call('finish_login', { token: token.value })); if (user) ready(user, close); })))),
      h('details', { open: Boolean(account.client_id) }, h('summary', {}, 'Use your own client ID'), h('div', { class: 'stack', style: 'margin-top: 8px' },
        h('p', { class: 'small soft' }, 'Only needed if the normal way does not work. Leave the field empty to use the one of TempestTrack.'),
        h('ol', { class: 'steps small' },
          h('li', {}, 'Open the ', h('a', { class: 'link', href: 'https://anilist.co/settings/developer' }, 'developer settings of AniList'), ' and choose “Create New Client”.'),
          h('li', {}, 'Enter any name and this redirect URL:', h('div', { class: 'actions', style: 'margin-top: 6px' }, address,
            button('Copy', async () => { address.select(); try { await navigator.clipboard.writeText(account.redirect); } catch { document.execCommand('copy'); } toast('Copied'); }))),
          h('li', {}, 'Enter the ID that AniList shows. The secret is not needed.')),
        labelled('Client ID', client))),
    ],
    end: [button('Cancel', close), button('Open AniList', async () => {
      state.replaceChildren();
      if (!await attempt(async () => { await call('start_login', { client_id: client.value }); return true; })) return;
      state.replaceChildren(notice('Allow the access in your browser, then come back here.'));
      clearInterval(timer);
      timer = setInterval(async () => {
        const { login } = await call('status').catch(() => ({ login: {} }));
        if (login.user) ready(login.user, close);
        else if (login.error) { clearInterval(timer); state.replaceChildren(notice(login.error, true)); }
      }, 1000);
    }, { style: 'primary' })],
  }), { closed: () => clearInterval(timer) });
}

export function providers(view) {
  let account = null;

  async function refresh() {
    try {
      [store.providers, account] = await Promise.all([call('providers'), call('account')]);
    } catch (problem) {
      view.problem(problem);
      return;
    }
    store.account = account.user;
    store.synced = Boolean(account.last);
    draw();
  }

  function anilist() {
    const name = h('input', { class: 'field', placeholder: 'AniList user name', 'aria-label': 'AniList user name', maxlength: '40' });
    const bring = h('form', { class: 'actions', onsubmit: (event) => { event.preventDefault(); if (name.value.trim()) syncDialog(name.value.trim()); } }, name, h('button', { class: 'btn' }, 'Look'));
    const problems = account.last?.problems ?? [];
    return h('section', { class: 'panel span-12' },
      h('div', { class: 'head' }, h('div', {}, h('h2', {}, 'AniList Sync'), h('span', { class: 'mono faint' }, 'ANIME & MANGA LISTS · BOTH DIRECTIONS')),
        h('span', { class: `mono ${account.user ? 'good' : 'faint'}` }, account.user ? `CONNECTED AS ${account.user.toUpperCase()}` : 'NOT CONNECTED')),
      account.user ? [
        h('p', { class: 'soft' }, 'Status, progress, volumes, ratings, repeats and dates are kept the same on both sides. You see every change before the first sync. Notes are not sent, because AniList shows them publicly.'),
        h('div', { class: 'actions', style: 'flex-wrap: wrap' }, button('Sync now', () => syncDialog().addEventListener('close', refresh), { style: 'primary', symbol: 'sync' }),
          button('Disconnect', async () => {
            if (!await confirm('Disconnect AniList?', `Both lists stay as they are. The access is deleted from this ${android() ? 'phone' : 'computer'}.`, 'Disconnect')) return;
            if (await attempt(async () => { await call('disconnect'); return true; })) { const boot = await call('boot'); store.settings = boot.settings; refresh(); }
          }),
          h('span', { class: 'small soft' }, account.last ? `Last sync ${ago(account.last.at)} · ${plural(account.linked, 'title')} linked` : 'Not synced yet')),
        problems.length > 0 && notice(`Last time not everything worked:\n${problems.join('\n')}`, true),
        h('div', { class: 'grid-2' },
          account.last ? toggle('Sync automatically', 'After changes, at the start and every 30 minutes', store.settings.sync_auto, (on) => setting('sync_auto', on))
            : h('div', { class: 'row tight small soft' }, 'After the first sync you can switch on the automatic one here.'),
          h('div', { class: 'row tight' }, h('span', { class: 'grow' }, 'If both sides changed'), select([['newest', 'The newest change wins'], ['local', 'TempestTrack wins'], ['remote', 'AniList wins']], store.settings.sync_prefer, (value) => setting('sync_prefer', value), { class: 'field slim', 'aria-label': 'If both sides changed' })))]
        : [h('p', { class: 'soft' }, 'Connect your account to keep your anime and manga lists the same here and on AniList.'),
          h('div', { class: 'actions' }, button('Connect AniList', () => connectDialog(account, refresh), { style: 'primary', symbol: 'link' })),
          h('p', { class: 'soft' }, 'Or bring your public list over once, without an account. You see a preview first. Your entries are only read there.'), bring],
      h('p', { class: 'small faint' }, 'For MyAnimeList, import its list file in the ', h('a', { class: 'link', href: '#/settings' }, 'settings'), '. You can also export one there that MyAnimeList reads.'));
  }

  function keyDialog(provider) {
    const field = h('input', { class: 'field', type: 'password', autocomplete: 'off', placeholder: provider.ready ? 'A key is stored' : '' });
    dialog(`Key for ${provider.name}`, (close) => {
      const save = async (key) => {
        const found = await attempt(() => call('set_key', { provider: provider.id, key }));
        if (found) { close(); toast(key ? 'The key works' : 'Key deleted'); refresh(); }
      };
      return {
        content: [h('ol', { class: 'steps' }, h('li', {}, 'Create a free account at ', h('a', { class: 'link', href: 'https://www.themoviedb.org/signup' }, 'TMDB'), '.'),
          h('li', {}, 'Ask for a key for personal use in the ', h('a', { class: 'link', href: 'https://www.themoviedb.org/settings/api' }, 'API settings'), '.'), h('li', {}, 'Paste the key or the read access token here.')),
        labelled(provider.key_name, field), h('p', { class: 'small soft' }, `${android() ? 'The key is stored encrypted on this phone.' : 'Windows encrypts the key for your user account.'} It is never part of a backup.`)],
        end: [provider.ready && button('Delete key', () => save(''), { style: 'danger' }), button('Check and save', () => field.value.trim() && save(field.value), { style: 'primary' })].filter(Boolean),
      };
    });
    field.focus();
  }

  function draw() {
    const { settings } = store;
    const about = { kitsu: 'Covers, descriptions, genres, episode titles and related titles. Used for anime and manga.', anilist: 'Also has studios and the exact time of the next episode. Available once your account is connected.', tvmaze: 'Shows with all seasons and episodes, and when they air.', tmdb: 'Posters, descriptions, length and recommendations for movies. Needs a free key of your own.' };
    const state = (provider) => (!settings.online ? ['OFF', 'warm'] : provider.ready ? ['READY', 'good'] : provider.key_name ? ['KEY MISSING', 'warm'] : ['NOT CONNECTED', 'faint']);
    view.header('Metadata Providers', 'Sources of covers and details, and list sync', button('Delete cached answers', async () => {
      if (await attempt(async () => { await call('clear_cache'); return true; })) toast('Search results and shelves will be loaded again');
    }, { symbol: 'refresh' }));
    view.content([
      !settings.online && notice('Connections to metadata services are switched off.', false, button('Switch on', async () => { await setting('online', true); draw(); })),
      h('div', { class: 'columns' }, anilist(), store.providers.map((provider) => {
        const [text, style] = state(provider);
        return h('section', { class: 'panel span-6' },
          h('div', { class: 'head' }, h('div', {}, h('h2', {}, provider.name), h('span', { class: 'mono faint' }, provider.kinds.map((kind) => KINDS[kind].name).join(' & ').toUpperCase())), h('span', { class: `mono ${style}` }, text)),
          h('p', { class: 'soft grow' }, about[provider.id]),
          h('div', { class: 'head' }, h('span', { class: 'small soft' }, `${plural(provider.titles, 'title')} of your library`), provider.key_name && button(provider.ready ? 'Change key' : 'Add key', () => keyDialog(provider), { style: provider.ready ? '' : 'primary', symbol: provider.ready ? 'key' : null })),
          h('p', { class: 'small faint' }, provider.credit, ' · ', h('a', { class: 'link', href: provider.website }, provider.website.replace('https://', '').replace('www.', ''))));
      }),
      h('section', { class: 'panel span-12' }, h('h2', {}, 'Preferences'), h('div', { class: 'grid-2' },
        h('div', { class: 'row tight' }, h('span', { class: 'grow' }, 'Preferred for anime and manga'), select([['kitsu', 'Kitsu'], ['anilist', account.user ? 'AniList' : 'AniList (when connected)']], settings.anime_provider, (value) => setting('anime_provider', value), { class: 'field slim', 'aria-label': 'Preferred for anime and manga' })),
        h('div', { class: 'row tight' }, h('span', { class: 'grow' }, 'Update titles that can still change'), select([['daily', 'Every day'], ['weekly', 'Every week'], ['never', 'Only by hand']], settings.refresh, (value) => setting('refresh', value), { class: 'field slim', 'aria-label': 'Update titles that can still change' }))))),
    ].filter(Boolean));
  }

  view.header('Metadata Providers', 'Sources of covers and details, and list sync');
  view.content(loading());
  refresh();
  return () => account && draw();
}

