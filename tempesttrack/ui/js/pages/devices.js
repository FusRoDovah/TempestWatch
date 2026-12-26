// The settings for the sync between a phone and a computer. The computer shows a code, the phone enters it.

import { call } from '../api.js';
import { attempt, button, confirm, dialog, h, icon, labelled, notice, toast } from '../dom.js';
import { ago, plural } from '../format.js';
import { android, reload } from '../store.js';
import { finished } from './providers.js';

/** On the computer. */
function showCode(state, done) {
  const known = new Set(state.devices.map((one) => one.id));
  const left = h('span', { class: 'mono soft' });
  let timer = 0;
  dialog('Connect a phone', (close) => {
    const tell = (now) => { left.textContent = `VALID FOR ${Math.max(1, Math.ceil(now.left / 60))} MIN · WAITING FOR THE PHONE`; };
    tell(state);
    timer = setInterval(async () => {
      const now = await call('devices').catch(() => null);
      if (!now) return;
      const found = now.devices.find((one) => !known.has(one.id));
      if (found) { close(); toast(`${found.name} is connected`); } else if (!now.code) { close(); toast('The code is no longer valid', { failed: true }); } else tell(now);
    }, 1500);
    return { content: [
      h('ol', { class: 'steps' }, h('li', {}, 'Install TempestTrack on the phone. It has to be in the same Wi-Fi as this computer.'),
        h('li', {}, 'Open “More”, then “Sync with your computer”, then “Connect a computer”.'), h('li', {}, 'Enter this code there:')),
      h('div', { class: 'pair-code', 'aria-label': 'Code' }, state.code.match(/.{1,4}/g).join('-')), h('div', { style: 'text-align: center' }, left),
      h('p', { class: 'small soft' }, 'If the phone does not find the computer by itself, enter this address: ', h('span', { class: 'mono accent' }, state.addresses.join(' or ') || 'no network found')),
      h('p', { class: 'small soft' }, 'Windows may ask whether TempestTrack may be reached in your network. The sync needs that, for private networks.')],
    end: button('Cancel', close) };
  }, { closed: () => { clearInterval(timer); attempt(() => call('close_pairing')).then(done); } });
}

/** On the phone. */
function connect(done) {
  const address = h('input', { class: 'field', inputmode: 'decimal', autocomplete: 'off', placeholder: 'Such as 192.168.1.20' });
  const code = h('input', { class: 'field pair-field', autocomplete: 'off', autocapitalize: 'characters', spellcheck: 'false', placeholder: 'XXXX-XXXX-XXXX', maxlength: '20' });
  const found = h('div', { class: 'stack' });
  const problem = h('div', {});
  let open = true;
  dialog('Connect a computer', (close) => {
    async function look() {
      found.replaceChildren(h('p', { class: 'small soft', role: 'status' }, 'Looking for your computer…'));
      const list = await call('find_computers').catch(() => []);
      if (!open) return;
      if (list.length && !address.value) address.value = list[0].address;
      found.replaceChildren(...(list.length ? list.map((one) => h('button', { type: 'button', class: 'row tight', onclick: () => { address.value = one.address; code.focus(); } },
        icon('check_circle', 'good'), h('span', { class: 'grow title one-line' }, one.name), h('span', { class: 'mono soft' }, one.address)))
        : [notice('No computer found by itself. Is the code open there, and is the phone in the same Wi-Fi? You can also enter the address the computer shows.', false, button('Look again', look, { style: 'small' }))]));
    }
    const go = button('Connect', async () => {
      go.disabled = true;
      problem.replaceChildren();
      try {
        const name = await call('pair', { address: address.value, code: code.value });
        close();
        toast(`Connected with ${name}`);
        await done(true);
      } catch (failed) {
        problem.replaceChildren(notice(failed.message, true));
        go.disabled = false;
      }
    }, { style: 'primary' });
    look();
    return { content: [h('p', { class: 'soft' }, 'On the computer, open the settings of TempestTrack, then “Phone sync”, then “Connect a phone”. It shows a code.'),
      found, labelled('Code', code), labelled('Address of the computer', address), problem], end: [button('Cancel', close), go] };
  }, { closed: () => { open = false; } });
}

export function devicesPanel(view, panel) {
  const box = h('div', { class: 'stack' });
  const phone = android();
  let busy = false;

  async function sync() {
    busy = true;
    refresh();
    const result = await attempt(() => finished(call('sync_devices')));
    busy = false;
    if (result) {
      await reload();
      const parts = [result.here && `${plural(result.here, 'change')} here`, result.there && `${plural(result.there, 'change')} on ${result.name}`].filter(Boolean);
      toast(parts.length ? `Synced: ${parts.join(', ')}` : 'Synced. Everything was the same already.');
      if (result.left.length) dialog('Not synced', (close) => ({ content: [h('p', { class: 'soft' }, 'These titles are twice on this phone, but only once on the computer:'), h('p', {}, result.left.join(', '))], end: button('Close', close) }));
    }
    refresh();
  }

  async function refresh() {
    const state = await attempt(() => call('devices'));
    if (!state || !view.current()) return;
    box.replaceChildren(...[
      state.problem && notice(state.problem, true),
      ...state.devices.map((one) => h('div', { class: 'row tight' }, icon('sync', one.synced_at ? 'good' : 'faint'),
        h('div', { class: 'grow' }, h('span', { class: 'title one-line' }, one.name), h('span', { class: 'small soft' }, busy ? 'Syncing…' : one.synced_at ? `Last sync ${ago(one.synced_at)}` : 'Not synced yet')),
        phone && button('Sync now', sync, { style: 'small primary', disabled: busy }),
        button('Disconnect', async () => {
          if (!await confirm(`Disconnect ${one.name}?`, `Both libraries stay as they are, but changes no longer go from one to the other.${phone ? '' : ' The phone has to be connected again with a new code.'}`, 'Disconnect')) return;
          await attempt(() => call('forget_device', { device_id: one.id }));
          refresh();
        }, { style: 'small', disabled: busy }))),
      (!phone || !state.devices.length) && h('div', { class: 'actions' }, button(phone ? 'Connect a computer' : 'Connect a phone', async () => {
        if (phone) { connect(async () => { await refresh(); await sync(); }); return; }
        const opened = await attempt(() => call('open_pairing'));
        if (opened) showCode(opened, refresh);
      }, { style: state.devices.length ? '' : 'primary', symbol: 'link' })),
    ].filter(Boolean));
  }
  refresh();
  const section = panel(phone ? 'Computer Sync' : 'Phone Sync', phone
    ? 'Keeps this phone and TempestTrack on your computer the same: titles, progress, history, ratings, notes and lists. It goes directly over your own Wi-Fi, encrypted and without a cloud. The computer has to be on, with TempestTrack running.'
    : 'Keeps TempestTrack on your Android phone and on this computer the same: titles, progress, history, ratings, notes and lists. It goes directly over your own Wi-Fi, encrypted and without a cloud. The phone syncs by itself while TempestTrack runs here.', box,
  h('p', { class: 'small faint' }, 'Settings, accounts and covers you chose yourself are not synced.'));
  section.id = 'devices';
  return section;
}
