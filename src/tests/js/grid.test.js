/** Tests for the browser's beatgrid maths. Run: node --test "src/tests/js/*.test.js" */
import test from 'node:test';
import assert from 'node:assert/strict';
import * as Grid from '../../web/static/grid.js';

const near = (actual, expected, within = 1e-6) => assert.ok(Math.abs(actual - expected) < within, `${actual} is not ${expected}`);
const marker = (inizio, bpm) => ({ inizio, bpm, metro: '4/4', battito: 1 });
const SIMPLE = [marker(0.5, 120)];                       // 2-second bars from 0.5 s
const CHANGE = [marker(0, 120), marker(20, 100)];        // 2 s bars, then 2.4 s bars from bar 11

test('bar and beat numbers, including across a tempo change', () => {
  assert.deepEqual(Grid.barAndBeat(SIMPLE, 0.5), { bar: 1, beat: 1 });
  assert.deepEqual(Grid.barAndBeat(SIMPLE, 5), { bar: 3, beat: 2 });
  assert.deepEqual(Grid.barAndBeat(CHANGE, 20), { bar: 11, beat: 1 });
  assert.deepEqual(Grid.barAndBeat(CHANGE, 22.4), { bar: 12, beat: 1 });
});

test('a tempo change partway through a bar starts a new bar', () => {
  const grid = [marker(0, 120), marker(5, 120)];         // 2.5 bars in
  near(Grid.barPosition(grid, 5), 4);
});

test('beats stop at the next marker and do not repeat it', () => {
  const beats = Grid.beatsBetween(CHANGE, 19, 22);
  assert.deepEqual(beats.map((beat) => Number(beat.time.toFixed(3))), [19, 19.5, 20, 20.6, 21.2, 21.8]);
  assert.deepEqual(beats.filter((beat) => beat.isBar).map((beat) => beat.bar), [11]);
});

test('snap to bar and beat', () => {
  near(Grid.snap(SIMPLE, 3.4, 'bar'), 2.5);
  near(Grid.snap(SIMPLE, 3.4, 'beat'), 3.5);
  near(Grid.snap(SIMPLE, 0, 'bar'), 0.5);
  near(Grid.snap([marker(0, 120), marker(5, 120)], 4.8, 'bar'), 5);
});

test('addBars follows tempo changes both ways', () => {
  near(Grid.addBars(CHANGE, 18, 2), 22.4);
  near(Grid.addBars(CHANGE, 22.4, -2), 18);
  near(Grid.addBars(SIMPLE, 0.5, -1), 0.5);
});

test('setDownbeat puts a bar line on the time and keeps the first marker in bar 1', () => {
  const grid = Grid.setDownbeat(SIMPLE, 31.3);
  assert.ok(Grid.isOnBar(grid, 31.3));
  assert.ok(grid[0].inizio >= 0 && grid[0].inizio < 2);
  near(SIMPLE[0].inizio, 0.5);                           // input is untouched
});

test('setBpm keeps the bar line near the playhead in place', () => {
  const grid = Grid.setBpm(SIMPLE, 0, 121, 60.5);
  assert.ok(Grid.isOnBar(grid, 60.5));
  assert.throws(() => Grid.setBpm(SIMPLE, 0, 0, 0), RangeError);
  assert.throws(() => Grid.setBpm(SIMPLE, 0, NaN, 0), RangeError);
});

test('a later marker keeps its start when its BPM changes', () => {
  near(Grid.setBpm(CHANGE, 1, 99, 60)[1].inizio, 20);
});

test('markers can be added and removed', () => {
  const split = Grid.addMarker(SIMPLE, 10.5);
  assert.equal(split.length, 2);
  assert.equal(Grid.addMarker(split, 10.6), split);      // one is already there
  assert.deepEqual(Grid.removeMarker(split, 1), SIMPLE);
  assert.throws(() => Grid.removeMarker(split, 0), RangeError);
});

test('applyFit keeps bar 1 on the beat nearest to where it was', () => {
  // Beats found at 0.02 + n/2; the old downbeat at 0.5 should move to 0.52, not to 0.02.
  const grid = Grid.applyFit(SIMPLE, 0, { bpm: 120, beatTime: 30.02 });
  near(grid[0].inizio, 0.52);
});

test('applyFit never leaves the first marker negative', () => {
  const grid = Grid.applyFit([marker(0, 120)], 0, { bpm: 120, beatTime: 9.99 });
  near(grid[0].inizio, 1.99);
});

test('octave choice follows the expected tempo', () => {
  near(Grid.closestOctave(128, 125), 128);
  near(Grid.closestOctave(100, 50), 50);
  near(Grid.closestOctave(90, 175), 180);
});

test('an extend plan follows a grid change', () => {
  const plan = { intro: { start: 0.5, end: 8.5, bars: 4, repeats: 2 }, outro: { start: 30.5, end: 38.5, bars: 4, repeats: 1 }, songStart: 0.5, songEnd: 40.5 };
  const grid = [marker(0.4, 121)];
  const moved = Grid.realignPlan(plan, grid);
  [moved.songStart, moved.songEnd, moved.intro.start, moved.intro.end, moved.outro.start, moved.outro.end]
    .forEach((time) => assert.ok(Grid.isOnBar(grid, time)));
  near(Grid.barPosition(grid, moved.outro.end) - Grid.barPosition(grid, moved.outro.start), 4);
  assert.equal(moved.intro.repeats, 2);
});

test('tap tempo evens out uneven taps', () => {
  near(Grid.tapTempo([0, 0.51, 0.99, 1.5, 2.01, 2.5]), 120, 1);
});
