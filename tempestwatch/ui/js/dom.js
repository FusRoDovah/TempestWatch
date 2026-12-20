// Small helpers to build the page. Text always goes in as text, so titles cannot inject HTML.

export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props ?? {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith('on')) element.addEventListener(key.slice(2), value);
    else if (key === 'value' || key === 'checked') element[key] = value;
    else element.setAttribute(key, value === true ? '' : value);
  }
  element.append(...children.flat(3).filter((child) => child !== null && child !== undefined && child !== false && child !== ''));
  return element;
}

export const icon = (name, style = '') => h('span', { class: `icon ${style}`, 'aria-hidden': 'true' }, name);

export const button = (label, onclick, { style = '', symbol = null, title = null, disabled = false } = {}) =>
  h('button', { type: 'button', class: `btn ${style}`, onclick, title, disabled }, symbol && icon(symbol), label);

export const iconButton = (symbol, label, onclick, style = '') =>
  h('button', { type: 'button', class: `btn round ${style}`, title: label, 'aria-label': label, onclick }, icon(symbol));

export const chip = (label, on, onclick) => h('button', { type: 'button', class: 'chip', 'aria-pressed': String(on), onclick }, label);

export const select = (choices, value, onchange, props = {}) => {
  const element = h('select', { class: 'field', ...props, onchange: (event) => onchange?.(event.target.value) },
    choices.map(([key, text]) => h('option', { value: key }, text)));
  element.value = value ?? '';
  return element;
};

export const labelled = (text, control) => h('label', { class: 'labelled' }, h('span', {}, text), control);

export const toggle = (text, hint, checked, onchange) =>
  h('label', { class: 'row tight' },
    h('span', { class: 'grow' }, text, hint && h('span', { class: 'small soft', style: 'display: block' }, hint)),
    h('input', { type: 'checkbox', class: 'switch', checked, onchange: (event) => onchange(event.target.checked, event.target) }));

export const empty = (symbol, text, ...more) => h('div', { class: 'empty' }, icon(symbol, 'huge'), h('p', {}, text), ...more);
export const loading = () => h('div', { class: 'loading', role: 'status', 'aria-label': 'Loading' });
export const notice = (text, bad = false, ...more) =>
  h('div', { class: `notice ${bad ? 'bad-line' : ''}`, role: bad ? 'alert' : null },
    icon(bad ? 'error' : 'info', bad ? 'bad' : 'accent'), h('span', { class: 'grow' }, text), ...more);

const SYMBOLS = { anime: 'live_tv', manga: 'menu_book', tv: 'tv', movie: 'movie' };

export function cover(title, style = '') {
  const box = h('span', { class: `cover ${style}` }, icon(SYMBOLS[title.kind], 'big'));
  const source = title.cover ?? title.cover_url;
  if (source) {
    box.append(h('img', { src: source, alt: '', loading: 'lazy', decoding: 'async', referrerpolicy: 'no-referrer', onerror: (event) => event.target.remove() }));
  }
  return box;
}

/** The wide picture behind a title, or its blurred cover if there is none. */
export function backdrop(title) {
  const picture = (source, style, failed) => h('img', { class: `picture ${style}`, src: source, alt: '', referrerpolicy: 'no-referrer', onerror: failed });
  const source = title.cover ?? title.cover_url;
  const blurred = () => (source ? picture(source, 'blurred', (event) => event.target.remove()) : h('span', {}));
  return title.banner_url ? picture(title.banner_url, '', (event) => event.target.replaceWith(blurred())) : blurred();
}

// Messages

let timer = 0;
export function toast(text, { failed = false, action = null, run = null, time = null } = {}) {
  const box = document.getElementById('toast');
  box.className = failed ? 'failed' : '';
  box.replaceChildren(icon(failed ? 'error' : 'check_circle'), h('span', {}, text),
    ...(action ? [button(action, () => { box.hidden = true; run(); }, { style: 'small' })] : []));
  box.hidden = false;
  // A message behind an open dialog would not be visible.
  ([...document.querySelectorAll('dialog[open]')].at(-1) ?? document.body).append(box);
  clearTimeout(timer);
  timer = setTimeout(() => { box.hidden = true; }, time ?? (failed || action ? 8000 : 3500));
}

/** Run something and show its problem. Returns undefined if it failed. */
export async function attempt(work) {
  try {
    return await work();
  } catch (problem) {
    toast(problem.message, { failed: true });
    return undefined;
  }
}

/** A dialog. `build(close)` returns the content and the buttons at the end. */
export function dialog(title, build, { wide = false, closed = null } = {}) {
  const box = h('dialog', { class: wide ? 'wide' : '', 'aria-label': title });
  const close = () => box.close();
  const { content, end } = build(close);
  box.append(
    h('div', { class: 'head' }, h('h2', {}, title), iconButton('close', 'Close', close, 'plain')),
    h('div', { class: 'inside' }, content), ...(end ? [h('div', { class: 'end' }, end)] : []));
  box.addEventListener('close', () => {
    if (box.contains(document.getElementById('toast'))) document.body.append(document.getElementById('toast'));
    box.remove();
    closed?.();
  });
  let outside = false;
  box.addEventListener('pointerdown', (event) => { outside = event.target === box; });
  box.addEventListener('click', (event) => { if (event.target === box && outside) close(); });
  document.body.append(box);
  box.showModal();
  return box;
}

export const confirm = (title, text, label, danger = true) => new Promise((resolve) => {
  let answer = false;
  dialog(title, (close) => ({
    content: h('p', { class: 'soft', style: 'white-space: pre-line' }, text),
    end: [button('Cancel', close), button(label, () => { answer = true; close(); }, { style: danger ? 'danger' : 'primary' })],
  }), { closed: () => resolve(answer) });
});

/** A small menu at a button. Entries: [icon, text, action]. */
export function menu(anchor, entries) {
  document.querySelector('.menu')?.remove();
  const box = h('div', { class: 'menu', role: 'menu' });
  const away = (event) => { if (!box.contains(event.target)) close(false); };
  const close = (focus) => {
    box.remove();
    document.removeEventListener('pointerdown', away, true);
    if (focus) anchor.focus();
  };
  box.append(...entries.filter(Boolean).map(([symbol, text, run]) =>
    h('button', { type: 'button', role: 'menuitem', onclick: () => { close(true); run(); } }, icon(symbol), text)));
  box.addEventListener('keydown', (event) => {
    const all = [...box.children];
    const at = all.indexOf(document.activeElement);
    if (event.key === 'Escape') { event.stopPropagation(); close(true); }
    if (event.key === 'ArrowDown') { event.preventDefault(); all[(at + 1) % all.length].focus(); }
    if (event.key === 'ArrowUp') { event.preventDefault(); all[(at - 1 + all.length) % all.length].focus(); }
  });
  document.body.append(box);
  const spot = anchor.getBoundingClientRect();
  box.style.left = `${Math.max(8, Math.min(spot.left, innerWidth - box.offsetWidth - 8))}px`;
  box.style.top = `${spot.bottom + box.offsetHeight + 12 > innerHeight ? Math.max(8, spot.top - box.offsetHeight - 4) : spot.bottom + 4}px`;
  box.firstElementChild?.focus();
  document.addEventListener('pointerdown', away, true);
}
