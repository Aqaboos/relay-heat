const assert = require('node:assert/strict');
const test = require('node:test');
const { boothDay, topScoresFor, retainLeaderboards } = require('../rules.js');

const midnight = new Date(2026, 11, 1).getTime();
const noon = new Date(2026, 11, 1, 12).getTime();
const nextMidnight = new Date(2026, 11, 2).getTime();

test('Today starts at local midnight and does not carry scores into the next day', () => {
  assert.notEqual(boothDay(midnight - 1), boothDay(midnight));
  assert.equal(boothDay(midnight), boothDay(noon));
  assert.notEqual(boothDay(noon), boothDay(nextMidnight));

  const earlier = { initials: 'OLD', score: 500, recordedAt: midnight - 1 };
  const first = { initials: 'NEW', score: 100, recordedAt: midnight };
  const scores = [earlier, first];
  assert.deepEqual(topScoresFor(scores, 'today', noon), [first]);
  assert.deepEqual(topScoresFor(scores, 'today', nextMidnight), []);
  assert.deepEqual(topScoresFor(scores, 'all', nextMidnight), [earlier, first]);
});

test('both views rank equal scores by earliest recorded time', () => {
  const early = { initials: 'A', score: 50, recordedAt: midnight + 1 };
  const late = { initials: 'B', score: 50, recordedAt: midnight + 2 };
  const high = { initials: 'C', score: 75, recordedAt: midnight + 3 };
  const scores = [late, early, high];
  const expected = [high, early, late];
  assert.deepEqual(topScoresFor(scores, 'today', noon), expected);
  assert.deepEqual(topScoresFor(scores, 'all', noon), expected);
});

test('storage keeps both top eights even when historical scores are all higher', () => {
  const historical = Array.from({ length: 10 }, (_, index) => ({
    initials: `H${index}`, score: 1_000 - index, recordedAt: midnight - 1,
  }));
  const daily = Array.from({ length: 10 }, (_, index) => ({
    initials: `D${index}`, score: 100 - index, recordedAt: midnight,
  }));
  const scores = [...daily, ...historical];
  const retained = retainLeaderboards(scores, noon);
  assert.equal(retained.length, 16);
  assert.deepEqual(topScoresFor(retained, 'today', noon), daily.slice(0, 8));
  assert.deepEqual(topScoresFor(retained, 'all', noon), historical.slice(0, 8));

  const retainedNextDay = retainLeaderboards(retained, nextMidnight);
  assert.deepEqual(retainedNextDay, historical.slice(0, 8));
});

test('a score ranking in both views is stored only once', () => {
  const score = { initials: 'WIN', score: 100, recordedAt: midnight };
  assert.deepEqual(retainLeaderboards([score], noon), [score]);
});
