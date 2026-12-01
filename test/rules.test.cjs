const assert = require('node:assert/strict');
const test = require('node:test');
const { createRound, roundView, previewRoute, act } = require('../rules.js');

const startedAt = 100_000;
const seed = 42;
const beatLength = 3_000;
const roundLength = 45_000;

function positiveHeatRoute(round) {
  const routes = roundView(round, startedAt).routes;
  const index = routes.findIndex(({ heat }) => heat > 0 && heat <= 6);
  assert.notEqual(index, -1, 'the opening beat has a usable positive-heat route');
  return { ...routes[index], choice: index === 0 ? 'left' : 'right' };
}

test('the same seed produces the same routes throughout each round', () => {
  const first = createRound(startedAt, seed);
  const laterStart = startedAt + roundLength;
  const second = createRound(laterStart, seed);

  for (let elapsed = 0; elapsed < roundLength; elapsed += beatLength) {
    const { routes } = roundView(first, startedAt + elapsed);
    assert.equal(routes.length, 2);
    assert.deepEqual(routes, roundView(second, laterStart + elapsed).routes);
    for (const { title, points, heat } of routes) {
      assert.equal(typeof title, 'string');
      assert.ok(title.trim().length > 0);
      assert.ok(Number.isFinite(points) && points >= 0);
      assert.ok(Number.isFinite(heat));
    }
  }
});

test('beats advance at three seconds and the round ends at forty-five seconds', () => {
  const round = createRound(startedAt, seed);
  const opening = roundView(round, startedAt);
  assert.equal(roundView(round, startedAt - 1).canAct, false);
  assert.equal(opening.beat, 0);
  assert.equal(opening.canAct, true);
  assert.equal(roundView(round, startedAt + beatLength - 1).beat, 0);
  assert.equal(roundView(round, startedAt + beatLength).beat, 1);

  const finalBeat = roundView(round, startedAt + roundLength - 1);
  assert.equal(finalBeat.beat, 14);
  assert.equal(finalBeat.ended, false);
  assert.ok(finalBeat.remaining > 0 && finalBeat.remaining < opening.remaining);

  const finished = roundView(round, startedAt + roundLength);
  assert.equal(finished.ended, true);
  assert.equal(finished.canAct, false);
  assert.equal(finished.remaining, 0);
});

test('a route adds cargo and heat and cannot be chosen twice in one beat', () => {
  const round = createRound(startedAt, seed);
  const route = positiveHeatRoute(round);
  assert.strictEqual(act(round, 'invalid', startedAt), round);

  const carrying = act(round, route.choice, startedAt);
  assert.notStrictEqual(carrying, round);
  assert.equal(carrying.cargo, route.points);
  assert.equal(carrying.heat, route.heat);
  assert.equal(carrying.banked, 0);
  assert.equal(carrying.lastBeat, 0);
  assert.equal(round.cargo, 0);
  assert.equal(roundView(carrying, startedAt + 1).canAct, false);
  assert.strictEqual(act(carrying, 'bank', startedAt + beatLength - 1), carrying);
  assert.strictEqual(act(carrying, route.choice, startedAt + 1), carrying);
  assert.equal(roundView(carrying, startedAt + beatLength).canAct, true);
});

test('banking transfers existing cargo, clears heat, and consumes the next beat', () => {
  const round = createRound(startedAt, seed);
  const route = positiveHeatRoute(round);
  const carrying = act(round, route.choice, startedAt);
  const banked = act(carrying, 'bank', startedAt + beatLength);

  assert.equal(banked.banked, carrying.cargo);
  assert.equal(banked.cargo, 0);
  assert.equal(banked.heat, 0);
  assert.equal(banked.lastBeat, 1);
  assert.strictEqual(act(banked, route.choice, startedAt + beatLength), banked);
});

test('heat at six is allowed and an overload clears cargo without reducing the bank', () => {
  const round = createRound(startedAt, seed);
  const route = positiveHeatRoute(round);
  const loaded = { ...round, banked: 12, cargo: 8, heat: 6 - route.heat };

  const atLimit = act(loaded, route.choice, startedAt);
  assert.equal(atLimit.heat, 6);
  assert.equal(atLimit.cargo, loaded.cargo + route.points);
  assert.equal(atLimit.banked, 12);

  const overloaded = act({ ...loaded, heat: 6 }, route.choice, startedAt);
  assert.equal(overloaded.heat, 0);
  assert.equal(overloaded.cargo, 0);
  assert.equal(overloaded.banked, 12);
  assert.equal(overloaded.lastBeat, 0);
});

test('a cooling route still earns cargo and cannot drop heat below zero', () => {
  const round = { ...createRound(startedAt, seed), heat: 1 };
  const routes = roundView(round, startedAt).routes;
  const index = routes.findIndex(({ heat }) => heat < 0);
  assert.notEqual(index, -1, 'the opening beat offers a cooling route');
  const cooled = act(round, index === 0 ? 'left' : 'right', startedAt);
  assert.equal(cooled.heat, 0);
  assert.equal(cooled.cargo, routes[index].points);
});

test('route forecasts agree with applied moves for every signal and starting heat', () => {
  for (let elapsed = 0; elapsed < roundLength; elapsed += beatLength) {
    const now = startedAt + elapsed;
    for (let heat = 0; heat <= 6; heat++) {
      const round = { ...createRound(startedAt), heat, banked: 70, cargo: 40 };
      const { routes } = roundView(round, now);
      for (const [index, choice] of ['left', 'right'].entries()) {
        const route = routes[index];
        const forecast = previewRoute(round, route);
        const result = act(round, choice, now);
        assert.deepEqual(forecast, {
          heat: Math.max(0, heat + route.heat),
          overheats: heat + route.heat > 6,
        });
        assert.equal(result.heat, forecast.overheats ? 0 : forecast.heat);
        assert.equal(result.cargo, forecast.overheats ? 0 : round.cargo + route.points);
        assert.equal(result.banked, round.banked);
      }
    }
  }
});

test('a finished round cannot bank late cargo and a fresh round clears prior state', () => {
  const round = { ...createRound(startedAt, seed), banked: 12, cargo: 8, heat: 4, lastBeat: 13 };
  const finishedAt = startedAt + roundLength;
  assert.equal(roundView(round, finishedAt - 1).canAct, true);
  assert.strictEqual(act(round, 'bank', finishedAt), round);
  assert.equal(round.banked, 12);

  const fresh = createRound(finishedAt, seed);
  assert.equal(fresh.banked, 0);
  assert.equal(fresh.cargo, 0);
  assert.equal(fresh.heat, 0);
  assert.equal(roundView(fresh, finishedAt).canAct, true);
});
