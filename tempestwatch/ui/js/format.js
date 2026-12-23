// Words and numbers as people read them. Pure functions, see tests/format.test.mjs.

export const KINDS = {
  anime: { name: 'Anime', one: 'Anime', page: 'Anime Library', icon: 'live_tv', short: 'Ep', unit: 'episode', many: 'series' },
  manga: { name: 'Manga', one: 'Manga', page: 'Manga Library', icon: 'menu_book', short: 'Ch', unit: 'chapter', many: 'series' },
  tv: { name: 'TV Shows', one: 'TV Show', page: 'TV Shows Library', icon: 'tv', short: 'Ep', unit: 'episode', many: 'shows' },
  movie: { name: 'Movies', one: 'Movie', page: 'Movies Library', icon: 'movie', short: '', unit: 'viewing', many: 'movies' },
};
/** What is read is one kind, "manga", shown in these categories (from the format and the country, or chosen).
    The icon font holds only the icons in use (see css/fonts.css), so they share the manga icon. */
export const CATEGORIES = {
  manga: { name: 'Manga', one: 'Manga', icon: 'menu_book' },
  manhwa: { name: 'Manhwa', one: 'Manhwa', icon: 'menu_book' },
  manhua: { name: 'Manhua', one: 'Manhua', icon: 'menu_book' },
  webtoon: { name: 'Webtoons', one: 'Webtoon', icon: 'menu_book' },
  lightnovel: { name: 'Light Novels', one: 'Light Novel', icon: 'menu_book' },
};
export const STATUSES = ['current', 'completed', 'planned', 'paused', 'dropped'];
export const RELEASES = { ongoing: 'Ongoing', finished: 'Finished', upcoming: 'Upcoming', canceled: 'Canceled', hiatus: 'On hiatus' };

export function statusName(kind, status) {
  if (kind === 'movie') return status === 'completed' ? 'Watched' : 'Watchlist';
  const read = kind === 'manga';
  return {
    current: read ? 'Reading' : 'Watching', completed: 'Completed', planned: read ? 'Plan to Read' : 'Plan to Watch',
    paused: 'On Hold', dropped: 'Dropped',
  }[status];
}
export const statusesOf = (kind) => (kind === 'movie' ? ['completed', 'planned'] : STATUSES);
export const releaseName = (kind, status) => (kind === 'tv' && status === 'finished' ? 'Ended' : RELEASES[status] ?? null);

export const score = (rating) => (rating ? (rating / 10).toFixed(1) : null);
export const number = (value) => Number(value ?? 0).toLocaleString('en-US');
export const plural = (count, word, words = `${word}s`) => `${number(count)} ${count === 1 ? word : words}`;

/** How many episodes or chapters there are, if that is known. */
export const total = (card) => card.listed || card.units || null;
export function percent(card) {
  const all = total(card);
  return all ? Math.min(100, Math.round((card.progress / all) * 100)) : null;
}

const two = (value) => String(value).padStart(2, '0');

/** "Ep 18 / 24", "Next S02 E06 · 14 / 19", "Ch 76 · Vol 12", "166 min · 2024" */
export function progressText(card) {
  if (card.kind === 'movie') return [card.runtime && `${card.runtime} min`, card.year].filter(Boolean).join(' · ') || 'Movie';
  const all = total(card);
  if (card.kind === 'tv' && card.listed) {
    if (!card.next_episode || !card.progress) return `${card.progress} / ${all} Eps`;
    return `Next S${two(card.next_episode.season)} E${two(card.next_episode.number)} · ${card.progress} / ${all}`;
  }
  const text = `${KINDS[card.kind].short} ${card.progress}${all ? ` / ${all}` : ''}`;
  return card.kind === 'manga' && card.volumes ? `${text} · Vol ${card.volumes}` : text;
}

const moment = (value) => new Date(value.length === 10 ? `${value}T12:00` : value);

/** A full date, a month or a year, depending on what is known. */
export function day(value) {
  if (!value) return null;
  if (value.length === 4) return value;
  if (value.length === 7) return new Date(`${value}-01T12:00`).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' });
  return moment(value).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

/** "Today 18:00", "Fri 18:00", "3 Jan" */
export function soon(value, now = new Date()) {
  const when = moment(value);
  const days = Math.round((new Date(when).setHours(0, 0, 0, 0) - new Date(now).setHours(0, 0, 0, 0)) / 86400000);
  const time = value.length === 10 ? '' : ` ${when.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}`;
  if (days === 0) return `Today${time}`;
  if (days === 1) return `Tomorrow${time}`;
  if (days > 1 && days < 7) return `${when.toLocaleDateString('en-GB', { weekday: 'short' })}${time}`;
  return when.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
}

export function ago(value, now = Date.now()) {
  const time = new Date(value).getTime();
  const minutes = Math.round((now - time) / 60000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 1440) return `${Math.round(minutes / 60)} h ago`;
  return day(new Date(time).toISOString());
}

export function duration(minutes) {
  if (minutes < 60) return `${Math.round(minutes)} min`;
  const hours = minutes / 60;
  return hours < 10 ? `${hours.toFixed(1)} h` : `${number(Math.round(hours))} h`;
}

export function size(bytes) {
  if (bytes < 1000) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB'];
  let value = bytes;
  let unit = -1;
  do { value /= 1000; unit += 1; } while (value >= 999.5 && unit < units.length - 1);
  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${units[unit]}`;
}

/** Case, accents and punctuation do not matter when searching. */
export const fold = (text) => text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/['’`]/g, '')
  .replace(/[^\p{L}\p{N}]+/gu, ' ').trim();

export function matches(card, text) {
  const words = fold(text).split(' ').filter(Boolean);
  const names = [card.name, ...(card.names ?? [])].map(fold);
  return words.length > 0 && names.some((name) => words.every((word) => name.includes(word)));
}

const text = (value) => String(value ?? '');
const SORTERS = {
  progress: (a, b) => text(b.progressed_at ?? b.added_at).localeCompare(text(a.progressed_at ?? a.added_at)),
  name: () => 0,
  rating: (a, b) => (b.rating ?? 0) - (a.rating ?? 0),
  site: (a, b) => (b.site_score ?? 0) - (a.site_score ?? 0),
  added: (a, b) => text(b.added_at).localeCompare(text(a.added_at)),
  year: (a, b) => text(b.start_date ?? b.year).localeCompare(text(a.start_date ?? a.year)),
};
export const SORTS = [['progress', 'Recent Progress'], ['name', 'Title'], ['rating', 'My Rating'], ['added', 'Date Added'],
  ['year', 'Release Date'], ['site', 'Public Score']];
export const sorted = (cards, by) => [...cards].sort((a, b) =>
  SORTERS[by](a, b) || a.name.localeCompare(b.name, 'en', { numeric: true, sensitivity: 'base' }));
