/** Tests for the browser's cue rules. Run: node --test "src/tests/js/*.test.js" */
import test from 'node:test';
import assert from 'node:assert/strict';
import * as Cues from '../../web/static/cues.js';

const LABELS = { start: 'START', break1: 'BREAK 1', drop1: 'DROP 1', drop2: 'DROP 2', outro: 'OUTRO' };
const memory = (name, start) => ({ name, start, num: -1, colour: null });
const names = (cues) => [...cues].sort((a, b) => a.start - b.start).map((cue) => cue.name);

test('sections are recognised by label, with or without a number', () => {
  assert.equal(Cues.sectionOf('DROP 2', LABELS), 'drop');
  assert.equal(Cues.sectionOf('drop 7', LABELS), 'drop');
  assert.equal(Cues.sectionOf('OUTRO', LABELS), 'outro');
  assert.equal(Cues.sectionOf('vocal hook', LABELS), '');
  assert.equal(Cues.sectionOf('', LABELS), '');
});

test('adding an earlier drop renumbers the later ones', () => {
  const cues = Cues.addMemoryCue([memory('DROP 1', 60), memory('DROP 2', 90)], 30, 'drop', LABELS);
  assert.deepEqual(names(cues), ['DROP 1', 'DROP 2', 'DROP 3']);
});

test('custom names and hot cues are never renamed', () => {
  const hot = { name: 'DROP 1', start: 5, num: 3, colour: null };
  const cues = Cues.addMemoryCue([memory('my hook', 10), hot], 30, 'drop', LABELS);
  assert.deepEqual(names(cues), ['DROP 1', 'my hook', 'DROP 1']);
});

test('filling hot cues leaves used pads and loops alone', () => {
  const taken = { name: 'mine', start: 1, num: 0, colour: null };
  const cues = [taken, memory('START', 0), memory('BREAK 1', 10), memory('DROP 1', 20)];
  const filled = Cues.fillHotCues(cues, LABELS, { drop1: [1, 2, 3] }, [1]);
  assert.deepEqual(filled.filter((cue) => cue.num >= 0), [taken, { name: 'DROP 1', start: 20, num: 3, colour: [1, 2, 3] }]);
});

test('tags toggle without touching the rest of the comment', () => {
  assert.equal(Cues.toggleTag('8A  great #Peak intro', 'Vocal'), '8A  great #Peak intro #Vocal');
  assert.equal(Cues.toggleTag('8A  great #Peak intro', 'Peak'), '8A  great intro');
  assert.equal(Cues.toggleTag('#Peak-Time', 'Peak'), '#Peak-Time #Peak');
  assert.ok(!Cues.hasTag('#Peak-Time', 'Peak'));
});
