/**
 * The four tool panels: Cues, Beatgrid, Tags and Extend.
 *
 * Each function builds its panel from `app` (see app.js) and is called again after every change.
 * Changes go through app.edit(), which records undo history and saves.
 */
import { button, clock, el, hint, row } from './dom.js';
import * as Grid from './grid.js';
import * as Cues from './cues.js';

const LOOP_BARS = [1, 2, 4, 8, 16];
const DEFAULT_TAGS = ['Peak', 'WarmUp', 'Closer', 'Vocal', 'Instrumental', 'DropSwap', 'Singalong', 'Tool'];
const TAGS_KEY = 'dj-prep.tags';          // localStorage key for the user's own tag list
const TAG_PATTERN = /^[\w-]+$/;
const MAX_STARS = 5;
// A grid off by more than this is worth fixing, in ms.
const DRIFT_LIMIT = 12;
// Taps needed before the tempo means much, and the pause that starts a new run.
const MIN_TAPS = 8, TAP_RESET_SECONDS = 2;
let taps = [];

/* ------------------------------------------------------------------ cues */

/** Memory cue table and hot cue pads. @param {Object} app @returns {Array<Node>} */
export function cuesPanel(app) {
  const { cues, tempo } = app.state, labels = app.setup.labels;
  const memory = cues.filter((cue) => cue.num === Cues.MEMORY).sort((a, b) => a.start - b.start);
  if (!tempo.length) return [hint('Set a beatgrid first. Cues snap to it.')];

  const add = Cues.families(labels).map((family) => button(
    labels[family] || labels[`${family}1`].replace(/\s*\d+$/, ''), () => app.addMemory(family),
  ));
  const table = el('table', {},
    el('tr', {}, ...['Bar', 'Time', 'Name', 'Bars to next', ''].map((text) => el('th', { text }))),
    ...memory.map((cue, index) => memoryRow(app, cue, memory[index + 1])));

  const left = el('div', {}, el('h2', { text: `Memory cues (${memory.length})` }),
    row('Add here', ...add, button('Plain (M)', () => app.addMemory(''))),
    memory.length > app.setup.maxMemoryCues
      ? hint(`More than ${app.setup.maxMemoryCues}. Your player may not show them all.`, true) : null,
    memory.length ? table : hint('Move to a section and add a cue. Each one starts a section on the waveform. Drag its triangle to adjust it.'));
  const right = el('div', {}, el('h2', { text: 'Hot cues' }),
    el('div', { className: 'pads' }, ...[...Cues.PADS].map((letter, num) => pad(app, letter, num))),
    row('', button('Fill empty pads from memory cues', () => app.edit({
      cues: Cues.fillHotCues(cues, labels, app.setup.colours, app.loops.map((loop) => loop.num)),
    }))),
    hint('Click an empty pad (or press 1-8) to set it here, a filled one to jump to it. Alt-click clears it.'));
  return [el('div', { className: 'columns' }, left, right),
    hint('Cues snap to bars. Hold Shift while dragging to snap to beats, or Alt for no snap.')];
}

/** One memory cue row. @param {Object} app @param {Object} cue @param {Object|undefined} next */
function memoryRow(app, cue, next) {
  const grid = app.state.tempo;
  const bars = next ? Grid.barPosition(grid, next.start) - Grid.barPosition(grid, cue.start) : null;
  const name = el('input', {
    type: 'text', value: cue.name, 'aria-label': 'Cue name',
    on: { change: (event) => app.replaceCue(cue, { ...cue, name: event.target.value.trim() }) },
  });
  return el('tr', { 'aria-current': String(cue === app.selected) },
    el('td', {}, button(app.barText(cue.start), () => app.select(cue), { title: 'Go to this cue' })),
    el('td', { text: clock(cue.start) }), el('td', {}, name),
    el('td', { text: bars === null ? '' : String(Number(bars.toFixed(2))) }),
    el('td', {}, button('Delete', () => app.removeCue(cue))));
}

/** One hot cue pad. @param {Object} app @param {string} letter @param {number} num */
function pad(app, letter, num) {
  const cue = app.state.cues.find((item) => item.num === num);
  const loop = app.loops.find((item) => item.num === num);
  const node = el('button', {
    type: 'button', className: 'pad', disabled: Boolean(loop),
    on: { click: (event) => (event.altKey && cue ? app.removeCue(cue) : app.pressPad(num)) },
  }, el('b', { text: letter }), el('span', { text: loop ? `Loop ${loop.name}` : cue ? cue.name || 'No name' : 'Empty' }),
  el('span', { text: cue ? `Bar ${app.barText(cue.start)}` : '' }));
  if (cue && cue.colour) node.style.borderLeftColor = `rgb(${cue.colour.join(',')})`;
  return node;
}

/* ------------------------------------------------------------------ grid */

/** Beatgrid tools for the section under the playhead. @param {Object} app @returns {Array<Node>} */
export function gridPanel(app) {
  const grid = app.state.tempo;
  if (!grid.length) {
    return [hint('This track has no beatgrid.'), row('', button('Detect BPM and grid', () => app.detectGrid(), { className: 'primary', disabled: app.measuring > 0 }))];
  }
  const index = app.markerIndex, marker = grid[index];
  const change = (next) => app.edit({ tempo: next });
  const shift = (seconds) => change(Grid.shiftMarker(grid, index, seconds));
  const tempo = (bpm) => app.attempt(() => change(Grid.setBpm(grid, index, bpm, app.player.time)));
  const beat = Grid.beatLength(marker);

  const bpm = el('input', {
    type: 'number', min: 20, max: 400, step: 0.01, value: marker.bpm.toFixed(2), 'aria-label': 'BPM',
    on: { change: (event) => tempo(Number(event.target.value)) },
  });
  const offGrid = app.state.cues.filter((cue) => !Grid.isOnBar(grid, cue.start)).length;
  const range = grid.length > 1 ? `Tempo section ${index + 1} of ${grid.length}, from bar ${app.barText(marker.inizio)}.` : 'One tempo for the whole track.';

  return [
    hint(`${range} Changes apply to the section under the playhead. Turn on the metronome to check by ear.`),
    row('Auto', button('Fit to the beats', () => app.fit(index, marker.bpm), { className: 'primary', disabled: app.measuring > 0, title: 'Fine-tune BPM and position from the audio' }),
      button('Check grid', () => app.checkGrid(), { disabled: app.measuring > 0 }), driftText(app)),
    row('Beat 1', button('Put it here (D)', () => app.setDownbeat()),
      button('◀ 1 beat', () => shift(-beat)), button('1 beat ▶', () => shift(beat))),
    row('Nudge', ...[-10, -1, 1, 10].map((ms) => button(`${ms > 0 ? '+' : '−'}${Math.abs(ms)} ms`, () => shift(ms / 1000)))),
    row('BPM', bpm, button('−0.01', () => tempo(marker.bpm - 0.01)), button('+0.01', () => tempo(marker.bpm + 0.01)),
      button('Half', () => tempo(marker.bpm / 2)), button('Double', () => tempo(marker.bpm * 2)),
      button(taps.length ? `Tap (T) ${taps.length}` : 'Tap (T)', () => tap(app))),
    row('Tempo change', button('Start a new section here and fit it', () => app.splitHere(true)),
      button('Start one without fitting', () => app.splitHere(false)),
      button('Remove this section', () => change(Grid.removeMarker(grid, index)), { disabled: index === 0 })),
    offGrid ? row('Cues', el('span', { className: 'warn', text: `${offGrid} not on a bar line` }),
      button('Move cues to the nearest bar', () => app.snapCues())) : null,
    hint('If a song changes tempo: check the grid, go to where the strip under the waveform turns red, and start a new section there.'),
  ].filter(Boolean);
}

/** Sum up the last grid check. @param {Object} app @returns {HTMLElement} */
function driftText(app) {
  if (app.measuring) return el('span', { className: 'hint', text: 'Measuring…' });
  if (!app.drift) return el('span', { className: 'hint', text: '' });
  const clear = app.drift.filter((part) => part.offsetMs !== null);
  const worst = clear.reduce((most, part) => Math.max(most, Math.abs(part.offsetMs)), 0);
  const text = !clear.length ? 'No clear beats to check against.'
    : worst <= DRIFT_LIMIT ? `Good: within ${Math.round(worst)} ms all the way.`
      : `Up to ${Math.round(worst)} ms off. See the strip under the waveform.`;
  return el('span', { className: worst > DRIFT_LIMIT ? 'warn' : 'hint', text });
}

/** Record a tap; after enough of them, fit the grid near the tapped tempo. @param {Object} app */
export function tap(app) {
  const now = performance.now() / 1000;
  if (taps.length && now - taps[taps.length - 1] > TAP_RESET_SECONDS) taps = [];
  taps.push(now);
  if (taps.length >= MIN_TAPS) {
    const bpm = Grid.tapTempo(taps);
    taps = [];
    app.fit(app.markerIndex, bpm);
  }
  app.renderPanel();
}

/* ------------------------------------------------------------------ tags */

/** @returns {Array<string>} The user's quick tags. */
function quickTags() {
  try { return JSON.parse(localStorage.getItem(TAGS_KEY)) || DEFAULT_TAGS; } catch { return DEFAULT_TAGS; }
}

/** Rating, colour, text fields and quick tags. @param {Object} app @returns {Array<Node>} */
export function tagsPanel(app) {
  const tags = app.state.tags;
  const set = (changes) => app.edit({ tags: { ...app.state.tags, ...changes } });
  const field = (label, name) => el('label', { className: 'field' }, el('span', { text: label }),
    el('input', { type: 'text', value: tags[name], maxLength: 1000, on: { change: (event) => set({ [name]: event.target.value }) } }));

  const stars = Array.from({ length: MAX_STARS }, (_, i) => button('★', () => set({ rating: tags.rating === i + 1 ? i : i + 1 }), {
    className: i < tags.rating ? 'star on' : 'star', 'aria-label': `${i + 1} stars`,
  }));
  const swatches = Object.entries(app.setup.trackColours).map(([name, colour]) => {
    const node = button('', () => set({ colour: tags.colour === name ? '' : name }), {
      className: 'swatch', title: name, 'aria-label': name, 'aria-pressed': String(tags.colour === name),
    });
    node.style.background = colour;
    return node;
  });
  const chips = quickTags().map((tag) => button(tag, () => set({ comments: Cues.toggleTag(app.state.tags.comments, tag) }), {
    className: 'chip', 'aria-pressed': String(Cues.hasTag(tags.comments, tag)),
  }));
  return [
    row('Rating', ...stars), row('Color', ...swatches),
    row('Quick tags', ...chips, button('Edit list', () => editTags(app))),
    el('label', { className: 'field' }, el('span', { text: 'Comments' }),
      el('textarea', { value: tags.comments, maxLength: 1000, on: { change: (event) => set({ comments: event.target.value }) } })),
    el('div', { className: 'fields' }, field('Genre', 'genre'), field('Grouping', 'grouping'), field('Label', 'label')),
    hint("Quick tags are saved in Comments as #words, so you can search for them in rekordbox. rekordbox's own My Tag can't be imported from XML."),
  ];
}

/** Ask for a new quick tag list. @param {Object} app */
function editTags(app) {
  const answer = prompt('Quick tags, separated by commas (letters, numbers, - and _):', quickTags().join(', '));
  if (answer === null) return;
  const list = [...new Set(answer.split(',').map((tag) => tag.trim().replace(/\s+/g, '-')).filter(Boolean))];
  const bad = list.find((tag) => !TAG_PATTERN.test(tag));
  if (bad) { app.fail(new Error(`"${bad}" has characters a tag can't use`)); return; }
  localStorage.setItem(TAGS_KEY, JSON.stringify(list));
  app.renderPanel();
}

/* ---------------------------------------------------------------- extend */

/** Extended edit builder. @param {Object} app @returns {Array<Node>} */
export function extendPanel(app) {
  const grid = app.state.tempo, plan = app.plan;
  if (!plan) return [hint('The track needs a beatgrid and its audio before it can be extended.')];
  const update = (changes) => { Object.assign(plan, changes); app.renderPanel(); };
  const here = () => Grid.snap(grid, app.player.time, 'bar');

  /** Controls for one loop. */
  const loopRow = (label, name) => {
    const loop = plan[name];
    const setLoop = (changes) => {
      const next = { ...loop, ...changes };
      next.end = Grid.addBars(grid, next.start, next.bars);
      update({ [name]: next });
    };
    return row(label,
      button('Loop from here', () => setLoop({ start: here() })),
      el('select', { 'aria-label': `${label} length`, on: { change: (event) => setLoop({ bars: Number(event.target.value) }) } },
        ...LOOP_BARS.map((bars) => el('option', { value: bars, text: bars === 1 ? '1 bar' : `${bars} bars`, selected: bars === loop.bars }))),
      el('span', { text: 'played' }),
      el('input', { type: 'number', min: 0, max: 32, value: loop.repeats, 'aria-label': `${label} repeats`,
        on: { change: (event) => setLoop({ repeats: Math.max(0, Math.min(32, Math.round(Number(event.target.value)) || 0)) }) } }),
      el('span', { text: `times = ${loop.bars * loop.repeats} bars, from bar ${app.barText(loop.start)}` }),
      button('Listen', () => app.player.playLoop(loop.start, loop.end)));
  };
  const extra = (plan.intro.end - plan.intro.start) * plan.intro.repeats + (plan.outro.end - plan.outro.start) * plan.outro.repeats;
  return [
    hint('Pick drum-only bars for the loops. Green on the waveform is looped; dark parts are cut.'),
    loopRow('Intro', 'intro'),
    row('Song starts', button('Here', () => update({ songStart: here() })), el('span', { text: `Bar ${app.barText(plan.songStart)}` })),
    row('Song ends', button('Here', () => update({ songEnd: here() })), el('span', { text: `Bar ${app.barText(plan.songEnd)}` })),
    loopRow('Outro', 'outro'),
    row('', button(app.extending ? 'Creating…' : 'Create extended version', () => app.extend(), { className: 'primary', disabled: app.extending }),
      el('span', { className: 'hint', text: `New length ${clock(plan.songEnd - plan.songStart + extra)}` })),
    hint('This makes a new AIFF and leaves the original alone. Grid, cues and tags carry over, with MIX IN and MIX OUT memory cues added.'),
  ];
}
