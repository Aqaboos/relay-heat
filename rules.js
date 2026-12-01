'use strict';

const RelayRules = (() => {
  const ROUND_MS = 45_000;
  const BEAT_MS = 3_000;
  const BEATS = ROUND_MS / BEAT_MS;
  const HEAT_LIMIT = 6;
  const BOOTH_SEED = 193142;

  const cool = [
    { title: 'Service loop', points: 55, heat: -2 },
    { title: 'Air channel', points: 40, heat: -3 },
    { title: 'Bypass', points: 65, heat: -1 },
  ];
  const rush = [
    { title: 'Quick cut', points: 130, heat: 2 },
    { title: 'Slipstream', points: 215, heat: 4 },
    { title: 'Overdrive', points: 275, heat: 5 },
    { title: 'Power lane', points: 170, heat: 3 },
  ];

  function routesFor(seed, beat) {
    let signal = Math.imul((seed ^ (beat + 1)) >>> 0, 0x9e3779b1);
    signal ^= signal >>> 16;
    const faster = rush[(signal >>> 0) % rush.length];
    const second = beat % 4 === 2
      ? rush[((signal >>> 0) + 1) % rush.length]
      : cool[(signal >>> 8) % cool.length];
    return signal & 16 ? [faster, second] : [second, faster];
  }

  function createRound(startedAt, seed = BOOTH_SEED) {
    return {
      startedAt, seed, banked: 0, cargo: 0, heat: 0, lastBeat: -1,
      feedback: 'Pick a route or bank this signal.',
    };
  }

  function roundView(round, now) {
    const elapsed = Math.max(0, now - round.startedAt);
    const remaining = Math.max(0, ROUND_MS - elapsed);
    const beat = Math.min(BEATS - 1, Math.floor(elapsed / BEAT_MS));
    const ended = remaining === 0;
    return {
      beat, remaining, ended,
      canAct: !ended && now >= round.startedAt && beat > round.lastBeat,
      signalRemaining: ended ? 0 : 1 - (elapsed % BEAT_MS) / BEAT_MS,
      routes: routesFor(round.seed, beat),
    };
  }

  function previewRoute(round, route) {
    const heat = Math.max(0, round.heat + route.heat);
    return { heat, overheats: heat > HEAT_LIMIT };
  }

  function act(round, choice, now) {
    const view = roundView(round, now);
    if (!view.canAct) return round;
    const lastBeat = view.beat;
    if (choice === 'bank') {
      return {
        ...round, lastBeat, banked: round.banked + round.cargo, cargo: 0, heat: 0,
        feedback: round.cargo ? `Banked ${round.cargo} points. Heat cleared.` : 'Heat cleared.',
      };
    }
    const route = view.routes[['left', 'right'].indexOf(choice)];
    if (!route) return round;
    const { heat, overheats } = previewRoute(round, route);
    if (overheats) {
      return {
        ...round, lastBeat, heat: 0, cargo: 0,
        feedback: `Overheated. Lost ${round.cargo} at-risk points.`,
      };
    }
    return {
      ...round, lastBeat, heat, cargo: round.cargo + route.points,
      feedback: `+${route.points} at-risk points. Heat ${heat} of ${HEAT_LIMIT}.`,
    };
  }

  const LEADERBOARD_LIMIT = 8;

  function boothDay(timestamp) {
    const date = new Date(timestamp);
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${date.getFullYear()}-${month}-${day}`;
  }

  function topScoresFor(scores, mode, now) {
    const day = boothDay(now);
    const eligible = mode === 'today'
      ? scores.filter(entry => boothDay(entry.recordedAt) === day)
      : scores.slice();
    return eligible.sort((a, b) => b.score - a.score || a.recordedAt - b.recordedAt)
      .slice(0, LEADERBOARD_LIMIT);
  }

  function retainLeaderboards(scores, now) {
    const allTime = topScoresFor(scores, 'all', now);
    const today = topScoresFor(scores, 'today', now);
    return [...new Set([...allTime, ...today])];
  }

  return {
    ROUND_MS, BEAT_MS, BEATS, HEAT_LIMIT, BOOTH_SEED, createRound, roundView, previewRoute, act,
    boothDay, topScoresFor, retainLeaderboards,
  };
})();

if (typeof module !== 'undefined' && module.exports) module.exports = RelayRules;
