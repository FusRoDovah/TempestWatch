import assert from 'node:assert/strict';
import test from 'node:test';
import { day, fold, matches, percent, progressText, size, soon, sorted, statusName } from '../tempesttrack/ui/js/format.js';

test('progress', () => {
  assert.equal(progressText({ kind: 'anime', progress: 18, units: 24 }), 'Ep 18 / 24');
  assert.equal(progressText({ kind: 'anime', progress: 1100, units: null }), 'Ep 1100');
  assert.equal(progressText({ kind: 'manga', progress: 76, units: null, volumes: 12 }), 'Ch 76 · Vol 12');
  assert.equal(progressText({ kind: 'tv', progress: 14, listed: 19, next_episode: { season: 2, number: 6 } }), 'Next S02 E06 · 14 / 19');
  assert.equal(progressText({ kind: 'movie', runtime: 166, year: 2024 }), '166 min · 2024');
  assert.equal(percent({ progress: 3, units: null }), null);
  assert.equal(percent({ progress: 30, units: 24 }), 100);
});

test('dates', () => {
  const now = new Date('2026-12-20T10:00');
  assert.equal(soon('2026-12-20', now), 'Today');
  assert.equal(soon('2026-12-21T18:00', now), 'Tomorrow 18:00');
  assert.equal(soon('2026-12-25', now), 'Fri');
  assert.equal(soon('2027-01-03', now), '3 Jan');
  assert.equal(day('2024'), '2024');
  assert.equal(day(null), null);
});

test('search ignores accents, case and punctuation', () => {
  const card = { name: 'Frieren: Beyond Journey’s End', names: ['葬送のフリーレン', 'Café'] };
  for (const text of ['journeys end', "JOURNEY'S", 'フリーレン', 'cafe', 'end frieren']) assert.ok(matches(card, text), text);
  assert.ok(!matches(card, 'slime') && !matches(card, '  '));
  assert.equal(fold('A & B!'), 'a b');
});

test('sorting and words', () => {
  const cards = [{ name: 'B 10', rating: 50 }, { name: 'B 2', rating: 50 }, { name: 'a', rating: 90 }];
  assert.deepEqual(sorted(cards, 'rating').map((card) => card.name), ['a', 'B 2', 'B 10']);
  assert.equal(statusName('manga', 'planned'), 'Plan to Read');
  assert.equal(statusName('movie', 'completed'), 'Watched');
  assert.equal(size(1_500_000), '1.5 MB');
});
