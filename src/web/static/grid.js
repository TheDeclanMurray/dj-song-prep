/**
 * Beatgrid maths for the browser. Pure functions only: nothing here touches the page, so it is
 * tested with Node (src/tests/js).
 *
 * A grid is a list of markers {inizio, bpm, metro, battito}, in time order. Each marker starts a
 * bar at `inizio` and runs until the next one, the same rule as src/beatgrid.py. Editing
 * functions return a new grid and never change the one passed in.
 */

const DEFAULT_METRO = '4/4';
// rekordbox stores BPM to two decimals, so a finer value would be lost on export.
const BPM_DECIMALS = 2;
const MIN_BPM = 20;
const MAX_BPM = 400;
// Times closer than this count as the same point.
export const SAME_TIME = 0.002;
// A leftover piece shorter than this share of a bar is rounding, not a real extra bar.
const PARTIAL_BAR = 0.05;

/** @param {Object} marker @returns {number} Beats in each bar, from the time signature. */
export function beatsPerBar(marker) { return Number(marker.metro.split('/')[0]); }

/** @param {Object} marker @returns {number} Length of one beat in seconds. */
export function beatLength(marker) { return 60 / marker.bpm; }

/** @param {Object} marker @returns {number} Length of one bar in seconds. */
export function barLength(marker) { return beatLength(marker) * beatsPerBar(marker); }

/** @param {number} bpm @returns {number} BPM at rekordbox's precision. */
export function roundBpm(bpm) { return Number(bpm.toFixed(BPM_DECIMALS)); }

/** @param {number} a @param {number} b - Must be > 0 @returns {number} a modulo b, never negative. */
function mod(a, b) { return ((a % b) + b) % b; }

/**
 * Which marker is in charge at a time. Before the first marker, the first one is.
 * @param {Array<Object>} grid - Non-empty grid
 * @param {number} time - Seconds
 * @returns {number} Index into the grid
 */
export function markerIndexAt(grid, time) {
  let found = 0;
  grid.forEach((marker, index) => { if (marker.inizio <= time + SAME_TIME) found = index; });
  return found;
}

/**
 * Bar number of each marker's first bar, counting from 1.
 * @param {Array<Object>} grid
 * @returns {Array<number>}
 */
function firstBars(grid) {
  const numbers = [1];
  for (let i = 1; i < grid.length; i++) {
    const bars = (grid[i].inizio - grid[i - 1].inizio) / barLength(grid[i - 1]);
    // A tempo change partway through a bar still starts a new bar.
    numbers.push(numbers[i - 1] + Math.max(0, Math.ceil(bars - PARTIAL_BAR)));
  }
  return numbers;
}

/**
 * Position in bars, counting from 1. 9.5 is halfway through bar 9.
 * @param {Array<Object>} grid - Non-empty grid
 * @param {number} time - Seconds
 * @returns {number}
 */
export function barPosition(grid, time) {
  const index = markerIndexAt(grid, time);
  return firstBars(grid)[index] + (time - grid[index].inizio) / barLength(grid[index]);
}

/**
 * Bar and beat at a time, as shown in the display.
 * @param {Array<Object>} grid - Non-empty grid
 * @param {number} time - Seconds
 * @returns {{bar: number, beat: number}}
 */
export function barAndBeat(grid, time) {
  const beats = beatsPerBar(grid[markerIndexAt(grid, time)]);
  // The small nudge keeps a time that sits exactly on a line from showing the beat before.
  const position = barPosition(grid, time + SAME_TIME);
  const bar = Math.floor(position);
  return { bar, beat: Math.floor((position - bar) * beats) + 1 };
}

/**
 * Every beat between two times.
 * @param {Array<Object>} grid
 * @param {number} from - Seconds, included
 * @param {number} to - Seconds, excluded
 * @returns {Array<{time: number, isBar: boolean, bar: number}>}
 */
export function beatsBetween(grid, from, to) {
  const numbers = firstBars(grid);
  const beats = [];
  grid.forEach((marker, index) => {
    const length = beatLength(marker), perBar = beatsPerBar(marker);
    const end = index + 1 < grid.length ? grid[index + 1].inizio - SAME_TIME : Infinity;
    for (let n = Math.max(0, Math.ceil((from - marker.inizio) / length - 1e-6)); ; n++) {
      const time = marker.inizio + n * length;
      if (time >= Math.min(end, to)) break;
      beats.push({ time, isBar: n % perBar === 0, bar: numbers[index] + Math.floor(n / perBar) });
    }
  });
  return beats;
}

/**
 * Nearest grid line to a time.
 * @param {Array<Object>} grid - Non-empty grid
 * @param {number} time - Seconds
 * @param {'bar'|'beat'} unit - Which lines to use
 * @returns {number} Seconds, never negative
 */
export function snap(grid, time, unit) {
  const index = markerIndexAt(grid, time), marker = grid[index];
  const step = unit === 'bar' ? barLength(marker) : beatLength(marker);
  let snapped = marker.inizio + Math.round((time - marker.inizio) / step) * step;
  // Just before a tempo change, the next marker's own first bar may be the closest line.
  const next = grid[index + 1];
  if (next && (snapped > next.inizio || Math.abs(next.inizio - time) < Math.abs(snapped - time))) {
    snapped = next.inizio;
  }
  while (snapped < -SAME_TIME) snapped += step;
  return Math.max(0, snapped);
}

/**
 * Move a number of bars from a bar line, following tempo changes.
 * @param {Array<Object>} grid - Non-empty grid
 * @param {number} time - Seconds, on a bar line
 * @param {number} bars - Whole bars; negative goes back
 * @returns {number} Seconds, never negative
 */
export function addBars(grid, time, bars) {
  let at = time;
  for (let n = 0; n < Math.abs(bars); n++) {
    // Look just inside the bar being crossed, so the right marker's tempo is used.
    const probe = bars > 0 ? at + SAME_TIME : at - 2 * SAME_TIME;
    const length = barLength(grid[markerIndexAt(grid, probe)]);
    at = snap(grid, at + Math.sign(bars) * length, 'bar');
  }
  return at;
}

/**
 * Copy a grid with one marker changed. An edited marker always starts on beat 1.
 * @param {Array<Object>} grid
 * @param {number} index - Marker to change
 * @param {Object} changes - Fields to replace
 * @returns {Array<Object>}
 */
function withMarker(grid, index, changes) {
  return grid.map((marker, i) => {
    if (i !== index) return { ...marker };
    const edited = { ...marker, battito: 1, ...changes };
    // The first marker is kept at the first bar line of the song, so bars count from there.
    if (i === 0) edited.inizio = firstBarLine(edited.inizio, edited);
    return edited;
  });
}

/**
 * The first bar line at or after zero for a marker with a bar line at `time`.
 * @param {number} time - Seconds
 * @param {Object} marker - Gives the bar length
 * @returns {number}
 */
function firstBarLine(time, marker) {
  const length = barLength(marker), first = mod(time, length);
  // Rounding can leave a hair less than a full bar where zero is meant.
  return length - first < SAME_TIME ? 0 : first;
}

/**
 * Make the nearest bar line land exactly on a time.
 * @param {Array<Object>} grid
 * @param {number} time - Seconds
 * @returns {Array<Object>}
 */
export function setDownbeat(grid, time) {
  const index = markerIndexAt(grid, time), marker = grid[index], length = barLength(marker);
  const offset = mod(time - marker.inizio + length / 2, length) - length / 2;
  return shiftMarker(grid, index, offset);
}

/**
 * Slide one marker's grid earlier or later.
 * @param {Array<Object>} grid
 * @param {number} index - Marker to move
 * @param {number} seconds - Positive is later
 * @returns {Array<Object>}
 */
export function shiftMarker(grid, index, seconds) {
  return withMarker(grid, index, { inizio: Math.max(index ? 0 : -Infinity, grid[index].inizio + seconds) });
}

/**
 * Change a marker's BPM. For the first marker, the bar line nearest `keepTime` stays put; later
 * markers stay where they start.
 * @param {Array<Object>} grid
 * @param {number} index - Marker to change
 * @param {number} bpm - New tempo, 20 to 400
 * @param {number} keepTime - Seconds
 * @returns {Array<Object>}
 */
export function setBpm(grid, index, bpm, keepTime) {
  if (!(bpm >= MIN_BPM && bpm <= MAX_BPM)) throw new RangeError(`BPM must be ${MIN_BPM}-${MAX_BPM}`);
  const marker = grid[index], length = barLength(marker);
  const anchor = index ? marker.inizio
    : marker.inizio + Math.round((keepTime - marker.inizio) / length) * length;
  return withMarker(grid, index, { bpm: roundBpm(bpm), inizio: anchor });
}

/**
 * Start a new marker at a time, keeping the current tempo.
 * @param {Array<Object>} grid
 * @param {number} time - Seconds
 * @returns {Array<Object>} The same grid if a marker is already there
 */
export function addMarker(grid, time) {
  const index = markerIndexAt(grid, time);
  if (grid.some((marker) => Math.abs(marker.inizio - time) < beatLength(marker) / 2)) return grid;
  // Before the first bar line there is nothing to split.
  if (time < grid[0].inizio) return grid;
  const added = { ...grid[index], inizio: time, battito: 1 };
  return [...grid.slice(0, index + 1), added, ...grid.slice(index + 1)];
}

/** Remove a marker, extending the one before it. @param {Array<Object>} grid @param {number} index - 1 or more @returns {Array<Object>} */
export function removeMarker(grid, index) {
  if (index < 1) throw new RangeError('the first marker cannot be removed');
  return grid.filter((_, i) => i !== index);
}

/**
 * Use a measured tempo and beat for one marker, keeping bar 1 as close as possible to where it was.
 * @param {Array<Object>} grid
 * @param {number} index - Marker to change
 * @param {{bpm: number, beatTime: number}} fit - From the server's fit tool
 * @returns {Array<Object>}
 */
export function applyFit(grid, index, fit) {
  const beat = 60 / fit.bpm, start = grid[index].inizio;
  const nearest = fit.beatTime + Math.round((start - fit.beatTime) / beat) * beat;
  return withMarker(grid, index, { bpm: roundBpm(fit.bpm), inizio: index ? Math.max(0, nearest) : nearest });
}

/**
 * Choose half, same or double tempo, whichever is closest to an expected BPM. A search over all
 * tempos can't tell these apart.
 * @param {number} bpm - Measured tempo
 * @param {number} expected - Tempo it should resemble
 * @returns {number}
 */
export function closestOctave(bpm, expected) {
  return [bpm / 2, bpm, bpm * 2].reduce((best, option) => (
    Math.abs(Math.log(option / expected)) < Math.abs(Math.log(best / expected)) ? option : best));
}

/**
 * Move an extended-edit plan onto a changed grid, so its loops are whole bars again.
 * @param {Object} plan - {intro, outro, songStart, songEnd}; loops are {start, end, bars, repeats}
 * @param {Array<Object>} grid - Non-empty grid
 * @returns {Object} A new plan
 */
export function realignPlan(plan, grid) {
  const loop = (old) => {
    const start = snap(grid, old.start, 'bar');
    return { ...old, start, end: addBars(grid, start, old.bars) };
  };
  return {
    intro: loop(plan.intro), outro: loop(plan.outro),
    songStart: snap(grid, plan.songStart, 'bar'), songEnd: snap(grid, plan.songEnd, 'bar'),
  };
}

/** @param {number} inizio @param {number} bpm @returns {Array<Object>} A simple one-tempo grid. */
export function newGrid(inizio, bpm) {
  const marker = { inizio, bpm: roundBpm(bpm), metro: DEFAULT_METRO, battito: 1 };
  return [{ ...marker, inizio: firstBarLine(inizio, marker) }];
}

/**
 * Tempo of a run of taps, using a best-fit line so one sloppy tap matters less.
 * @param {Array<number>} taps - Tap times in seconds, at least 2
 * @returns {number} BPM
 */
export function tapTempo(taps) {
  const count = taps.length, middle = (count - 1) / 2;
  const average = taps.reduce((sum, tap) => sum + tap, 0) / count;
  let top = 0, bottom = 0;
  taps.forEach((tap, i) => { top += (i - middle) * (tap - average); bottom += (i - middle) ** 2; });
  return 60 / (top / bottom);
}

/**
 * Is a time on a bar line?
 * @param {Array<Object>} grid @param {number} time - Seconds @returns {boolean}
 */
export function isOnBar(grid, time) { return Math.abs(snap(grid, time, 'bar') - time) <= SAME_TIME; }
