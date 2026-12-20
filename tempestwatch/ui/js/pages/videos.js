// Video files on this computer: their folders, the player, and which files belong to a title.

import { call } from '../api.js';
import { attempt, button, chip, dialog, empty, h, icon, iconButton, labelled, notice, toast } from '../dom.js';
import { number, plural } from '../format.js';
import { reload } from '../store.js';

/** A part of the settings that keeps itself up to date. */
export function videoPanel(view) {
  const box = h('section', { class: 'panel' });
  let timer = 0;
  const change = async (name, values) => { const state = await attempt(() => call(name, values)); if (state) draw(state); };

  async function refresh() {
    const state = await attempt(() => call('videos'));
    if (state && view.current()) draw(state);
  }

  function draw(state) {
    const { player } = state;
    box.replaceChildren(
      h('div', {}, h('h2', {}, 'Video Files'), h('p', { class: 'small soft' }, 'Choose the folders with your videos. Episodes and movies of your library then get a play button. The files are only read, never changed.')),
      ...state.folders.map((folder) => h('div', { class: 'row tight' }, icon('folder_open', folder.there ? 'accent' : 'faint'),
        h('span', { class: 'grow' }, h('span', { class: 'mono one-line', title: folder.path }, folder.path), !folder.there && h('span', { class: 'small warm' }, 'Not connected right now')),
        iconButton('close', `Forget ${folder.path}`, async () => { await change('remove_video_folder', { path: folder.path }); await reload(); }, 'plain'))),
      h('div', { class: 'actions', style: 'flex-wrap: wrap' }, button('Add folder…', () => change('add_video_folder'), { style: state.folders.length ? '' : 'primary', symbol: 'add' }),
        state.folders.length > 0 && button('Look again', async () => { await attempt(() => call('look_for_videos')); setTimeout(refresh, 300); }, { symbol: 'refresh', disabled: state.scanning }),
        state.folders.length > 0 && h('span', { class: 'small soft' }, state.scanning ? 'Looking for videos…' : `${plural(state.files, 'video')}, ${number(state.known)} recognised as episodes or movies`)),
      h('div', { class: 'row tight' }, h('span', { class: 'grow' }, h('span', {}, 'Play with'), h('span', { class: 'small soft one-line', title: player?.path }, player ? player.name : 'The player that Windows uses for videos'),
        player && !player.there && h('span', { class: 'small warm' }, 'This program is not there any more')),
        player && button('Use the one of Windows', () => change('windows_player'), { style: 'small' }),
        button('Choose a program…', () => change('choose_player'), { style: 'small' })),
      h('p', { class: 'small faint' }, 'For TempestPlayer, choose its TempestPlayer.exe. Folders and player belong to this computer and are not part of a backup.'));
    clearTimeout(timer);
    if (view.current()) timer = setTimeout(refresh, state.scanning ? 1000 : 5000);
  }
  refresh();
  return box;
}

/** For names that differ from the title, or files that count on from an earlier season. */
export async function chooseFiles(title) {
  const state = await attempt(() => call('title_videos', { title_id: title.id }));
  if (!state) return;
  const film = title.kind === 'movie';
  const search = h('input', { class: 'field', type: 'search', placeholder: 'Search the names of the files', 'aria-label': 'Search the names of the files', oninput: () => draw() });
  const first = h('input', { class: 'field', type: 'number', min: '1', max: '100001', value: String((state.chosen?.shift ?? 0) + 1) });
  const list = h('div', { class: 'stack' });
  let draw = () => {};
  dialog('Choose video files', (close) => {
    const save = async (name, values) => {
      if (!await attempt(async () => { await call(name, { title_id: title.id, ...values }); return true; })) return;
      close();
      await reload();
      toast(name === 'unlink_videos' ? 'The files are found by their names again' : 'Saved');
    };
    const pick = (group) => {
      const start = Math.round(Number(first.value));
      save('link_videos', { files: group?.id ?? null, shift: group && !film && start > 0 ? start - 1 : 0 });
    };
    draw = () => {
      const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
      const found = state.groups.filter((group) => words.every((word) => `${group.title} ${group.folder}`.toLowerCase().includes(word)))
        .sort((a, b) => b.used - a.used);
      list.replaceChildren(...found.slice(0, 80).map((group) => h('div', { class: 'row tight' }, icon('video_library', group.used ? 'accent' : 'faint'),
        h('div', { class: 'grow' }, h('span', { class: 'title one-line' }, group.title + (group.kind === 'film' ? group.year ? ` (${group.year})` : '' : group.season === 0 ? ' · Specials' : ` · Season ${group.season}`)),
          h('span', { class: 'small soft one-line', title: group.folder }, [group.kind !== 'film' && `${plural(group.count, 'episode')}, ${group.first === group.last ? group.first : `${group.first}–${group.last}`}`, group.folder].filter(Boolean).join(' · '))),
        chip(group.used ? 'In use ✓' : 'Use', group.used, () => pick(group)))));
      if (!found.length) list.append(empty('video_library', state.groups.length ? 'No file has this in its name' : 'No episodes or movies were recognised in your folders yet'));
    };
    draw();
    return {
      content: [!state.groups.length && notice('Add the folders with your videos in the settings, under “Video Files”.'), search,
        title.kind === 'anime' && h('div', {}, labelled('Number of the first episode in the files', first), h('p', { class: 'small soft', style: 'margin-top: 6px' }, 'Normally 1. If the files count on from an earlier season, for example 25.')), list],
      end: [state.chosen && button('Find by name', () => save('unlink_videos', {})), state.spots.length > 0 && button('No files', () => pick(null)), button('Cancel', close)].filter(Boolean),
    };
  }, { wide: true });
  search.focus();
}
