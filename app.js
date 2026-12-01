'use strict';

const byId = id => document.getElementById(id);
const {
  BEATS, HEAT_LIMIT, createRound, roundView, previewRoute, act,
  boothDay, topScoresFor, retainLeaderboards,
} = RelayRules;
const displayOnly = new URLSearchParams(location.search).get('display') === '1';
const legacyScoreKey = 'relay-heat:scores:v1';
const scoreKey = 'relay-heat:scores:v2';
const scoreFilters = { today: byId('scores-today'), all: byId('scores-all') };
const sitePath = location.pathname.replace(/index\.html$/, '').replace(/\/?$/, '/');
const liveIntervalMs = 250;
const liveTimeoutMs = 2500;
const routeButtons = [byId('left'), byId('right')];
const bankButton = byId('bank');
const inputButtons = [...routeButtons, bankButton];
const timer = byId('clock');
const signalTime = byId('signal-time');
const heatBars = Array.from({ length: HEAT_LIMIT }, () => document.createElement('i'));
byId('heat-meter').append(...heatBars);

let round = null;
let screen = 'briefing';
let frame = 0;
let renderedBeat = -1;
let renderedState = null;
let recorded = false;
let volatileScores = [];
let storageUnavailable = false;
let scorePeriod = 'today';
let scoreDay;
let scoreRollover = 0;
let broadcastAt = -Infinity;
let spectatorTimeout = 0;

function openLiveChannel() {
  try {
    return new BroadcastChannel(`relay-heat:live:${sitePath}`);
  } catch {
    return null;
  }
}

const liveChannel = openLiveChannel();

function publishLive(now, force = false) {
  if (!liveChannel || (!force && now - broadcastAt < liveIntervalMs)) return;
  const view = round ? roundView(round, now) : null;
  const playing = screen === 'arena' && !view.ended;
  const completed = screen === 'finish' || (screen === 'arena' && view.ended);
  broadcastAt = now;
  liveChannel.postMessage({
    kind: 'relay-status',
    mode: playing ? 'playing' : completed ? 'complete' : 'idle',
    remaining: playing ? view.remaining : 0,
    signal: playing ? view.beat + 1 : BEATS,
    heat: playing ? round.heat : 0,
    banked: round?.banked ?? 0,
    cargo: playing ? round.cargo : 0,
  });
}

function showSpectator(update) {
  const modes = {
    idle: 'Waiting for a player',
    playing: 'Relay in progress',
    complete: 'Relay complete',
  };
  const label = modes[update.mode];
  if (typeof label !== 'string') return;
  clearTimeout(spectatorTimeout);
  byId('live-stats').hidden = update.mode === 'idle';
  if (byId('live-state').textContent !== label) byId('live-state').textContent = label;
  if (update.mode === 'idle') return;

  byId('live-clock').textContent = (Math.ceil(update.remaining / 100) / 10).toFixed(1);
  byId('live-signal').textContent = `${update.signal} / ${BEATS}`;
  byId('live-heat').textContent = `${update.heat} / ${HEAT_LIMIT}`;
  byId('live-banked').textContent = update.banked.toLocaleString('en-US');
  byId('live-cargo').textContent = update.cargo.toLocaleString('en-US');
  if (update.mode === 'playing') {
    spectatorTimeout = setTimeout(() => showSpectator({ mode: 'idle' }), liveTimeoutMs);
  }
}

function parseScores(contents) {
  if (contents === null) return null;
  try {
    const parsed = JSON.parse(contents);
    if (!Array.isArray(parsed)) return null;
    return parsed.filter(item => item && /^[A-Z0-9]{1,3}$/.test(item.initials)
      && Number.isSafeInteger(item.score) && item.score > 0
      && Number.isFinite(item.recordedAt));
  } catch {
    return null;
  }
}

function getScores() {
  if (storageUnavailable) return volatileScores;
  try {
    return parseScores(localStorage.getItem(scoreKey))
      ?? parseScores(localStorage.getItem(legacyScoreKey))
      ?? [];
  } catch {
    storageUnavailable = true;
    return volatileScores;
  }
}

function scheduleScoreRollover(now) {
  clearTimeout(scoreRollover);
  const midnight = new Date(now);
  midnight.setHours(24, 0, 0, 0);
  scoreRollover = setTimeout(showScores, midnight.getTime() - now);
}

function showScores() {
  const now = Date.now();
  scoreDay = boothDay(now);
  scheduleScoreRollover(now);
  const scores = topScoresFor(getScores(), scorePeriod, now);
  const items = scores.map((entry, index) => {
    const item = document.createElement('li');
    const rank = document.createElement('span');
    const initials = document.createElement('span');
    const score = document.createElement('strong');
    rank.textContent = String(index + 1).padStart(2, '0');
    initials.textContent = entry.initials;
    score.textContent = entry.score.toLocaleString('en-US');
    item.append(rank, initials, score);
    return item;
  });
  byId('leaderboard').replaceChildren(...items);
  const empty = byId('scores-empty');
  empty.textContent = scorePeriod === 'today' ? 'No scores yet today.' : 'The first score is up for grabs.';
  empty.hidden = !!items.length;
}

function setScreen(next) {
  screen = next;
  for (const id of ['briefing', 'arena', 'finish']) byId(id).hidden = id !== next;
}

function showChoices(view) {
  const finalSignal = view.beat === BEATS - 1;
  const cargo = round.cargo.toLocaleString('en-US');
  view.routes.forEach((route, index) => {
    const button = routeButtons[index];
    const { heat, overheats } = previewRoute(round, route);
    const delta = route.heat < 0 ? String(route.heat) : `+${route.heat}`;
    button.classList.toggle('risk', overheats);
    button.querySelector('.route-title').textContent = route.title;
    button.querySelector('.route-stats').textContent = `+${route.points} pts · Heat ${delta}`;
    const outcome = overheats
      ? `Overheats · lose ${cargo} points`
      : finalSignal ? 'Unbanked at the buzzer' : `Heat ${heat} / ${HEAT_LIMIT} after route.`;
    button.querySelector('.route-outcome').textContent = outcome;
  });
}

function signalPrompt(view) {
  if (!view.canAct) return round.feedback;
  if (view.beat !== BEATS - 1) return 'Choose one route or bank this signal.';
  const cargo = round.cargo.toLocaleString('en-US');
  return round.cargo
    ? `Final signal. Bank ${cargo} points before the buzzer.`
    : 'Final signal. Only banked points count.';
}

function renderRound(now) {
  const view = roundView(round, now);
  if (view.ended) {
    endRound();
    return;
  }
  timer.textContent = (Math.ceil(view.remaining / 100) / 10).toFixed(1);
  timer.classList.toggle('urgent', view.remaining <= 6000);
  signalTime.value = view.signalRemaining;
  const newSignal = renderedBeat !== view.beat;
  const changed = newSignal || renderedState !== round;
  if (newSignal) showChoices(view);
  if (changed) {
    byId('signal-label').textContent = `Signal ${view.beat + 1} / ${BEATS}`;
    byId('heat-number').textContent = `${round.heat} / ${HEAT_LIMIT}`;
    heatBars.forEach((bar, index) => bar.classList.toggle('on', index < round.heat));
    byId('banked').textContent = round.banked.toLocaleString('en-US');
    byId('cargo').textContent = round.cargo.toLocaleString('en-US');
    bankButton.querySelector('.bank-label').textContent = view.canAct && round.cargo
      ? `Bank ${round.cargo.toLocaleString('en-US')}` : 'Bank';
    const feedback = byId('feedback');
    const prompt = signalPrompt(view);
    if (feedback.textContent !== prompt) feedback.textContent = prompt;
    inputButtons.forEach(button => button.setAttribute('aria-disabled', String(!view.canAct)));
    renderedBeat = view.beat;
    renderedState = round;
  }
  publishLive(now, changed);
  frame = requestAnimationFrame(renderRound);
}

function startRound() {
  if (screen !== 'briefing') return;
  round = createRound(performance.now());
  renderedBeat = -1;
  renderedState = null;
  recorded = false;
  setScreen('arena');
  renderRound(performance.now());
  routeButtons[0].focus();
}

function choose(choice) {
  if (screen !== 'arena') return;
  const now = performance.now();
  const updated = act(round, choice, now);
  if (updated !== round) {
    round = updated;
    cancelAnimationFrame(frame);
    renderRound(now);
  }
}

function endRound() {
  cancelAnimationFrame(frame);
  setScreen('finish');
  byId('final-score').textContent = round.banked.toLocaleString('en-US');
  byId('finish-detail').textContent = round.cargo
    ? `Time ran out with ${round.cargo} points still at risk.`
    : 'Your final score is the points you banked.';
  byId('score-form').hidden = !round.banked;
  byId('save-note').hidden = !round.banked;
  byId('save-note').textContent = 'Optional. Scores stay on this browser.';
  byId('initials').value = '';
  publishLive(performance.now(), true);
  byId('next').focus();
}

function saveScore(event) {
  event.preventDefault();
  if (screen !== 'finish' || recorded || !round.banked) return;
  const input = byId('initials');
  const initials = input.value.trim().toUpperCase();
  if (!/^[A-Z0-9]{1,3}$/.test(initials)) {
    byId('save-note').textContent = 'Enter one to three letters or digits.';
    input.focus();
    return;
  }
  const now = Date.now();
  const entry = { initials, score: round.banked, recordedAt: now };
  volatileScores = retainLeaderboards([...getScores(), entry], now);
  const placements = [];
  if (topScoresFor(volatileScores, 'today', now).includes(entry)) placements.push('Today');
  if (topScoresFor(volatileScores, 'all', now).includes(entry)) placements.push('All time');
  const boards = placements.join(' and ');
  let message = boards ? `Score saved to ${boards}.` : 'That score is outside the top eight.';
  try {
    localStorage.setItem(scoreKey, JSON.stringify(volatileScores));
  } catch {
    storageUnavailable = true;
    message = boards
      ? `This browser blocked storage. Score shown in ${boards} on this tab until reload.`
      : `${message} This browser blocked storage.`;
  }
  byId('save-note').textContent = message;
  recorded = true;
  byId('score-form').hidden = true;
  showScores();
  byId('next').focus();
}

for (const [period, button] of Object.entries(scoreFilters)) {
  button.addEventListener('click', () => {
    scorePeriod = period;
    scoreFilters.today.setAttribute('aria-pressed', String(period === 'today'));
    scoreFilters.all.setAttribute('aria-pressed', String(period === 'all'));
    showScores();
  });
}
window.addEventListener('storage', event => {
  if (event.key === scoreKey || event.key === legacyScoreKey || event.key === null) showScores();
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden) return;
  const now = Date.now();
  if (boothDay(now) === scoreDay) scheduleScoreRollover(now);
  else showScores();
});
showScores();

liveChannel?.addEventListener('message', ({ data }) => {
  if (displayOnly && data?.kind === 'relay-status'
      && [data.remaining, data.signal, data.heat, data.banked, data.cargo].every(Number.isFinite)) {
    showSpectator(data);
  } else if (!displayOnly && data?.kind === 'refresh-relay') {
    publishLive(performance.now(), true);
  }
});

if (displayOnly) {
  document.body.classList.add('display-mode');
  byId('live-board').hidden = false;
  byId('return-play').hidden = false;
  if (liveChannel) liveChannel.postMessage({ kind: 'refresh-relay' });
  else byId('live-state').textContent = 'Live updates unavailable';
} else {
  byId('start').addEventListener('click', startRound);
  routeButtons[0].addEventListener('click', () => choose('left'));
  routeButtons[1].addEventListener('click', () => choose('right'));
  bankButton.addEventListener('click', () => choose('bank'));
  byId('score-form').addEventListener('submit', saveScore);
  byId('next').addEventListener('click', () => {
    round = null;
    setScreen('briefing');
    publishLive(performance.now(), true);
    byId('start').focus();
  });
  window.addEventListener('keydown', event => {
    if (screen !== 'arena') return;
    const action = { ArrowLeft: 'left', ArrowRight: 'right', Space: 'bank' }[event.code];
    if (!action || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    if (!event.repeat) choose(action);
  });
}
