/**
 * The page's main script: loads libraries and tracks, and connects the player, the waveform and
 * the tool panels to the open track's Session.
 */
import { api, byId, el, request, toast } from './dom.js';
import * as Grid from './grid.js';
import * as Cues from './cues.js';
import { Player } from './player.js';
import { Session } from './session.js';
import { WaveView } from './waveview.js';
import { cuesPanel, extendPanel, gridPanel, tagsPanel, tap } from './panels.js';

const PANELS = { cues: cuesPanel, grid: gridPanel, tags: tagsPanel, extend: extendPanel };
const LIBRARY_KEY = 'dj-prep.library';     // localStorage key for the last library used
const STATUS_TEXT = { edited: 'Changed', new: 'New', conflict: 'Check' };
// Extended edits start as a 4-bar loop played 4 times: 16 bars each end.
const LOOP_BARS = 4, LOOP_REPEATS = 4;
// The song is taken to end at the last moment louder than this share of its peak.
const LOUD_SHARE = 0.25;

/** Everything about what is open. The panels read this and call its methods. */
const app = {
  setup: null,          // labels, colours and limits from the server
  library: '',          // open export's file name
  tracks: [],           // track list
  track: null,          // open track's details
  session: null,        // its editable state
  selected: null,       // selected cue
  drift: null,          // last grid check, or null
  plan: null,           // extended edit settings, or null
  extending: false,
  measuring: 0,         // grid measurements in progress
  tab: 'cues',
  opening: 0,           // counts opens, so a slow load can't replace a newer one
  player: new Player(),

  /** @returns {Object} {tempo, cues, tags} */
  get state() { return this.session.state; },
  /** @returns {Array<Object>} Loops from rekordbox, which can't be edited here. */
  get loops() { return this.track.loops; },
  /** @returns {number} Tempo marker under the playhead. */
  get markerIndex() { return Grid.markerIndexAt(this.state.tempo, this.player.time); },

  /** Show an error. @param {Error} error */
  fail(error) { console.error(error); toast(error.message, true); },
  /** Run something, showing any error. @param {Function} action */
  async attempt(action) { try { return await action(); } catch (error) { this.fail(error); return null; } },

  /** Change the track. @param {Object} changes @param {string} [group] - See Session.edit */
  edit(changes, group) {
    if (this.track.status === 'conflict') { toast('Choose which version to keep first.', true); return; }
    this.session.edit(changes, group);
  },

  /** @param {number} time @returns {string} Such as "33", or "33.2" between bar lines. */
  barText(time) {
    const { bar, beat } = Grid.barAndBeat(this.state.tempo, time);
    return beat === 1 ? String(bar) : `${bar}.${beat}`;
  },

  /* ---- cues ---- */

  /** Add a memory cue at the nearest bar. @param {string} family - Section, or '' for plain */
  addMemory(family) {
    if (!this.state.tempo.length) return;
    const start = Grid.snap(this.state.tempo, this.player.time, 'bar');
    const taken = this.state.cues.find((cue) => cue.num === Cues.MEMORY && Math.abs(cue.start - start) < Grid.SAME_TIME);
    // Pressing a section button on an existing cue relabels it instead of stacking another.
    const others = this.state.cues.filter((cue) => cue !== taken);
    if (taken && !family) { this.select(taken); return; }
    this.edit({ cues: Cues.addMemoryCue(others, start, family, this.setup.labels) });
  },

  /** Jump to a hot cue, or set it here if the pad is empty. @param {number} num */
  pressPad(num) {
    const cue = this.state.cues.find((item) => item.num === num);
    if (cue) { this.select(cue); return; }
    if (!this.state.tempo.length || this.loops.some((loop) => loop.num === num)) return;
    const start = Grid.snap(this.state.tempo, this.player.time, 'beat');
    // Take the name and color from a memory cue at the same spot, if there is one.
    const memory = this.state.cues.find((item) => item.num === Cues.MEMORY && Math.abs(item.start - start) < Grid.SAME_TIME);
    const name = memory ? memory.name : '';
    const key = Object.keys(this.setup.labels).find((item) => this.setup.labels[item] === name);
    this.edit({ cues: [...this.state.cues, { name, start, num, colour: this.setup.colours[key] || null }] });
  },

  /** Go to a cue. @param {Object} cue */
  select(cue) { this.selected = cue; this.player.seek(cue.start); this.renderPanel(); },

  /** Swap a cue for a changed copy. @param {Object} cue @param {Object} changed @param {string} [group] */
  replaceCue(cue, changed, group) {
    if (this.selected === cue) this.selected = changed;
    this.edit({ cues: this.state.cues.map((item) => (item === cue ? changed : item)) }, group);
  },

  /** Delete a cue and close the gap in its section's numbering. @param {Object} cue */
  removeCue(cue) {
    const left = this.state.cues.filter((item) => item !== cue);
    const family = cue.num === Cues.MEMORY ? Cues.sectionOf(cue.name, this.setup.labels) : '';
    this.edit({ cues: family ? Cues.renumber(left, family, this.setup.labels) : left });
  },

  /** Move every cue to the nearest bar line. */
  snapCues() {
    this.edit({ cues: this.state.cues.map((cue) => ({ ...cue, start: Grid.snap(this.state.tempo, cue.start, 'bar') })) });
  },

  /* ---- beatgrid ---- */

  /** Put beat 1 under the playhead. */
  setDownbeat() { if (this.state.tempo.length) this.edit({ tempo: Grid.setDownbeat(this.state.tempo, this.player.time) }); },

  /** Path of an API call for the open track. @param {string} [action] @returns {string} */
  path(action = '') { return trackPath(this.library, this.track.key) + action; },

  /** Run a grid measurement, showing that it is busy and reporting errors. @param {Function} action */
  async measure(action) {
    this.measuring++;
    this.renderPanel();
    await this.attempt(action);
    this.measuring--;
    this.renderPanel();
  },

  /** Measure tempo and position for one section. @param {number} index @param {number|null} nearBpm - Null searches every tempo */
  fit(index, nearBpm) {
    return this.measure(async () => {
      const key = this.track.key, grid = this.state.tempo;
      const next = grid[index + 1];
      const found = await api('POST', this.path('/fit'), {
        start: index ? grid[index].inizio : 0,
        end: next ? next.inizio : this.player.duration,
        nearBpm,
      });
      // The user may have moved on while this ran.
      if (this.track.key !== key || this.state.tempo !== grid) return;
      found.bpm = Grid.closestOctave(found.bpm, nearBpm || grid[index].bpm);
      this.edit({ tempo: Grid.applyFit(grid, index, found) });
      await this.checkGrid();
    });
  },

  /** Find a grid from scratch. */
  detectGrid() {
    return this.measure(async () => {
      const key = this.track.key;
      const found = await api('POST', this.path('/fit'), { start: 0, end: this.player.duration });
      if (this.track.key !== key) return;
      this.edit({ tempo: Grid.newGrid(found.beatTime, found.bpm) });
      toast('Check that bar 1 starts on the right beat.');
    });
  },

  /** Compare the grid with the audio. */
  checkGrid() {
    return this.measure(async () => {
      const key = this.track.key, grid = this.state.tempo;
      const drift = await api('POST', this.path('/drift'), { tempo: grid });
      if (this.track.key !== key || this.state.tempo !== grid) return;
      this.drift = drift;
    });
  },

  /** Start a tempo section at the playhead. @param {boolean} andFit - Measure its tempo too */
  async splitHere(andFit) {
    const grid = this.state.tempo, time = Grid.snap(grid, this.player.time, 'beat');
    const split = Grid.addMarker(grid, time);
    if (split === grid) { toast('A tempo section already starts here.', true); return; }
    this.edit({ tempo: split });
    if (andFit) await this.fit(split.findIndex((marker) => marker.inizio === time), null);
  },

  /* ---- extended edit ---- */

  /** Choose starting values for an extended edit. */
  resetPlan() {
    const grid = this.state.tempo;
    this.plan = null;
    if (!grid.length || !this.player.duration || !view.peaks) return;
    // Find the last loud moment, which skips a fade or silence at the end of the file.
    let last = view.peaks.length - 1;
    while (last > 0 && view.peaks[last] < LOUD_SHARE * 255) last--;
    const songStart = Grid.snap(grid, grid[0].inizio, 'bar');
    let songEnd = Grid.snap(grid, last / 3 / view.rate, 'bar');
    if (songEnd > this.player.duration) songEnd = Grid.addBars(grid, songEnd, -1);
    const loop = (start) => ({ start, end: Grid.addBars(grid, start, LOOP_BARS), bars: LOOP_BARS, repeats: LOOP_REPEATS });
    this.plan = { intro: loop(songStart), outro: loop(Grid.addBars(grid, songEnd, -LOOP_BARS)), songStart, songEnd };
  },

  /** Build the extended version and open it. */
  async extend() {
    this.extending = true;
    this.renderPanel();
    await this.attempt(async () => {
      if (!await this.session.flush()) return;
      const { key } = await api('POST', this.path('/extend'), this.plan);
      await loadTracks();
      await openTrack(key);
      toast('Extended version created.');
    });
    this.extending = false;
    this.renderPanel();
  },

  /** Rebuild the open panel. */
  renderPanel() {
    if (!this.session) return;
    byId('panel').replaceChildren(...PANELS[this.tab](this));
    document.querySelectorAll('nav button').forEach((node) => node.setAttribute('aria-current', String(node.dataset.tab === this.tab)));
  },
};

const view = new WaveView(byId('zoom'), byId('overview'), {
  seek: (time) => app.player.seek(time),
  /** Drag a cue: bars by default, Shift for beats, Alt for anywhere. Returns the moved cue. */
  moveCue: (cue, time, event) => {
    const limited = Math.min(Math.max(0, time), app.player.duration);
    const start = event.altKey || !app.state.tempo.length ? limited : Grid.snap(app.state.tempo, limited, event.shiftKey ? 'beat' : 'bar');
    if (start === cue.start || app.track.status === 'conflict') return cue;
    const moved = { ...cue, start };
    app.selected = cue;
    app.replaceCue(cue, moved, 'drag');
    return moved;
  },
  /** After a drag, put section numbers back in time order. */
  endMove: () => {
    const cue = app.selected;
    const family = cue && cue.num === Cues.MEMORY ? Cues.sectionOf(cue.name, app.setup.labels) : '';
    if (family) app.edit({ cues: Cues.renumber(app.state.cues, family, app.setup.labels) }, 'drag');
    app.session.endGroup();
  },
});

/* ------------------------------------------------------- loading things */

/** @param {string} library @param {string} [key] @returns {string} */
function trackPath(library, key) { return `/libraries/${encodeURIComponent(library)}/tracks${key ? `/${key}` : ''}`; }

/** Load the setup and library list, then open a library. @param {string} [preferred] - Library to open */
async function start(preferred) {
  app.setup = await api('GET', '/setup');
  const libraries = app.setup.libraries;
  byId('library').replaceChildren(...libraries.map((name) => el('option', { value: name, text: name })));
  if (!libraries.length) { showEmpty(); return; }
  const wanted = preferred || localStorage.getItem(LIBRARY_KEY);
  app.library = libraries.includes(wanted) ? wanted : libraries[0];
  byId('library').value = app.library;
  await closeTrack();
  await loadTracks();
}

/** Show first-run help, or a prompt to pick a track. */
function showEmpty() {
  const box = byId('empty');
  box.hidden = false;
  byId('editor').hidden = true;
  if (app.library) { box.replaceChildren(el('h2', { text: 'Pick a track' }), el('p', { text: 'Or drop a song here. Songs rekordbox doesn\'t have yet get a detected beatgrid to start from.' })); return; }
  box.replaceChildren(el('h2', { text: 'Load your rekordbox library' }), el('ol', {},
    el('li', { text: 'In rekordbox, choose File > Export Collection in xml format.' }),
    el('li', { text: 'Save it in this project\'s data folder, or drop the file here.' })));
}

/** Refresh the track list. */
async function loadTracks() {
  app.tracks = await api('GET', trackPath(app.library));
  localStorage.setItem(LIBRARY_KEY, app.library);
  renderTracks();
}

/** Save and close the open track. @returns {Promise<boolean>} False if it couldn't be saved */
async function closeTrack() {
  if (app.session && !await app.session.flush()) return false;
  app.opening++;
  app.player.clear();
  app.session = app.track = app.selected = app.drift = app.plan = null;
  view.setPeaks(null, 1);
  showEmpty();
  return true;
}

/** Open a track in the editor. @param {string} key */
async function openTrack(key) {
  if (!await closeTrack()) return;
  const opening = app.opening, library = app.library;
  const isCurrent = () => app.opening === opening;
  const details = await api('GET', trackPath(library, key));
  if (!isCurrent()) return;
  app.track = details;
  app.session = new Session(details.state, (state) => api('PUT', trackPath(library, key), { state }), {
    changed: () => { syncSelection(); followGrid(); renderEditor(); },
    saving: () => { byId('saved').textContent = 'Saving…'; },
    saved: (result) => { if (isCurrent()) { app.track.status = result.status; byId('saved').textContent = 'Saved'; renderEditor(); } updateSummary(result); },
    failed: (error) => { byId('saved').textContent = 'Not saved'; app.fail(error); },
  });
  app.player.grid = app.state.tempo;
  byId('empty').hidden = true;
  byId('editor').hidden = false;
  byId('saved').textContent = 'Loading audio…';
  renderEditor();
  renderTracks();
  try {
    // The waveform usually arrives first, so show it without waiting for the audio.
    const base = trackPath(library, key);
    const [audio] = await Promise.all([
      request('GET', `${base}/audio`).then((response) => response.arrayBuffer()).then((data) => app.player.decode(data)),
      request('GET', `${base}/waveform`).then((response) => response.arrayBuffer()).then((data) => {
        if (isCurrent()) view.setPeaks(new Uint8Array(data), app.setup.waveformRate);
      }),
    ]);
    if (!isCurrent()) return;
    app.player.use(audio);
    app.player.setVolume(Number(byId('volume').value));
    byId('saved').textContent = '';
    app.resetPlan();
    renderEditor();
  } catch (error) {
    if (isCurrent()) { byId('saved').textContent = 'No audio'; app.fail(error); }
  }
}

/** After undo or redo, find the selected cue again in the new list. */
function syncSelection() {
  if (app.selected && !app.state.cues.includes(app.selected)) {
    app.selected = app.state.cues.find((cue) => cue.start === app.selected.start && cue.num === app.selected.num) || null;
  }
}

/** Pass a changed grid on to the metronome and the extend plan. Also covers undo and redo. */
function followGrid() {
  const grid = app.state.tempo;
  if (app.player.grid === grid) return;
  app.player.grid = grid;
  app.drift = null;                    // the last check was of the old grid
  if (app.plan && grid.length) app.plan = Grid.realignPlan(app.plan, grid);
  else app.resetPlan();
}

/** Update one line of the track list after a save. @param {Object} summary */
function updateSummary(summary) {
  const index = app.tracks.findIndex((track) => track.key === summary.key);
  if (index >= 0) { app.tracks[index] = summary; renderTracks(); }
}

/* -------------------------------------------------------------- drawing */

/** Draw the filtered track list. */
function renderTracks() {
  const words = byId('search').value.trim().toLowerCase(), filter = byId('filter').value;
  const shown = app.tracks.filter((track) => {
    if (!`${track.name} ${track.artist}`.toLowerCase().includes(words)) return false;
    if (filter === 'pending') return track.status !== 'clean';
    if (filter === 'uncued') return track.memoryCues === 0;
    return filter === 'gridless' ? track.bpm === null : true;
  });
  byId('tracks').replaceChildren(...shown.map((track) => el('button', {
    type: 'button', className: 'track', 'aria-current': String(Boolean(app.track) && app.track.key === track.key),
    on: { click: () => app.attempt(() => openTrack(track.key)) },
  }, el('span', { text: track.name || 'Untitled' }), el('span', { className: 'num', text: track.bpm ? track.bpm.toFixed(1) : '–' }),
  el('small', { text: track.artist }),
  el('small', { className: `num ${track.status}`, text: STATUS_TEXT[track.status] || (track.memoryCues ? `${track.memoryCues} cues` : '') }))));
  if (!shown.length) byId('tracks').append(el('p', { className: 'none', text: 'No tracks match.' }));
  const pending = app.tracks.filter((track) => track.status !== 'clean').length;
  byId('export').textContent = pending ? `Export ${pending} for rekordbox` : 'Nothing to export';
  byId('export').disabled = !pending;
}

/** Draw the parts of the editor that only change with the track's state. */
function renderEditor() {
  const { track, session } = app;
  byId('name').textContent = track.name || 'Untitled';
  byId('artist').textContent = [track.artist, track.tonality].filter(Boolean).join(' · ');
  byId('conflict').hidden = track.status !== 'conflict';
  byId('undo').disabled = !session.past.length;
  byId('redo').disabled = !session.future.length;
  byId('revert').textContent = track.status === 'new' ? 'Remove track' : "Back to rekordbox's version";
  byId('revert').hidden = track.status === 'clean';
  app.renderPanel();
}

/** Sections between named memory cues, for the coloured strip. @returns {Array<Object>} */
function sections() {
  const memory = app.state.cues.filter((cue) => cue.num === Cues.MEMORY).sort((a, b) => a.start - b.start);
  return memory.map((cue, index) => ({
    name: cue.name, family: Cues.sectionOf(cue.name, app.setup.labels), start: cue.start,
    end: index + 1 < memory.length ? memory[index + 1].start : app.player.duration,
  }));
}

/** Update the numbers that change during playback. @param {number} time */
function renderReadout(time) {
  const grid = app.state.tempo;
  const next = app.state.cues.filter((cue) => cue.num === Cues.MEMORY && cue.start > time + Grid.SAME_TIME)
    .sort((a, b) => a.start - b.start)[0];
  const set = (id, text) => { if (byId(id).textContent !== text) byId(id).textContent = text; };
  const { bar, beat } = grid.length ? Grid.barAndBeat(grid, time) : { bar: '–', beat: '–' };
  set('bpm', grid.length ? grid[Grid.markerIndexAt(grid, time)].bpm.toFixed(2) : '–');
  set('bar', time < (grid[0] ? grid[0].inizio - Grid.SAME_TIME : 0) ? '–' : `${bar}.${beat}`);
  // Counts whole bars left, as rekordbox does: 1 during the last bar before the cue.
  set('next-bars', next && grid.length ? String(Math.ceil(Grid.barPosition(grid, next.start) - Grid.barPosition(grid, time) - 0.01)) : '–');
  set('next-name', next ? `bars to ${next.name || 'next cue'}` : 'no cue ahead');
}

let shownMarker = -1;
/** Redraw the waveform every frame. */
function frame() {
  requestAnimationFrame(frame);
  if (!app.session) return;
  const time = app.player.time;
  byId('play').textContent = app.player.playing ? 'Pause' : 'Play';
  view.draw({
    time, duration: app.player.duration, grid: app.state.tempo, cues: app.state.cues, sections: sections(),
    drift: app.drift, plan: app.tab === 'extend' ? app.plan : null, selected: app.selected,
  });
  renderReadout(time);
  // The grid panel edits the section under the playhead, so refresh it on crossing into another.
  if (app.tab === 'grid' && app.state.tempo.length && shownMarker !== app.markerIndex) {
    shownMarker = app.markerIndex;
    app.renderPanel();
  }
}

/* ------------------------------------------------------------- controls */

/** Jump by bars from the nearest bar line. @param {number} bars */
function jump(bars) {
  const grid = app.state.tempo;
  if (grid.length) app.player.seek(Grid.addBars(grid, Grid.snap(grid, app.player.time, 'bar'), bars));
}

/** Jump to the next or previous cue. @param {number} direction - 1 or -1 */
function jumpToCue(direction) {
  const time = app.player.time;
  const ahead = app.state.cues.filter((cue) => (cue.start - time) * direction > 0.05)
    .sort((a, b) => (a.start - b.start) * direction);
  if (ahead.length) app.select(ahead[0]);
}

/** Choose between this app's version and rekordbox's. */
byId('keep-mine').onclick = () => app.attempt(async () => {
  const key = app.track.key;
  await api('PUT', app.path(), { state: app.state, rebase: true });
  await loadTracks();
  await openTrack(key);
});

/** Drop the edit, or remove a track that was added here. */
async function revert() {
  const { key, status, isExtended, name } = app.track;
  const question = status !== 'new' ? `Discard your changes to "${name}"?`
    : isExtended ? `Delete "${name}" and its audio file?` : `Remove "${name}" from this list? The audio file stays.`;
  if (!confirm(question)) return;
  const path = app.path();
  await closeTrack();
  await api('DELETE', path);
  await loadTracks();
  if (status !== 'new') await openTrack(key);
}
byId('revert').onclick = byId('use-theirs').onclick = () => app.attempt(revert);

byId('export').onclick = () => app.attempt(async () => {
  if (app.session && !await app.session.flush()) return;
  const { written, conflicts } = await api('POST', `/libraries/${encodeURIComponent(app.library)}/export`);
  const held = conflicts.length ? ` ${conflicts.length} marked "Check" left out.` : '';
  toast(`Wrote ${written.length} to data/export/rekordbox-import.xml.${held}`);
});

byId('play').onclick = () => app.player.toggle();
byId('undo').onclick = () => app.session.undo();
byId('redo').onclick = () => app.session.redo();
byId('click').onchange = (event) => { app.player.clickOn = event.target.checked; };
byId('volume').oninput = (event) => app.player.setVolume(Number(event.target.value));
byId('search').oninput = byId('filter').onchange = renderTracks;
byId('library').onchange = (event) => app.attempt(() => start(event.target.value));
document.querySelectorAll('[data-jump]').forEach((node) => { node.onclick = () => jump(Number(node.dataset.jump)); });
document.querySelectorAll('nav button').forEach((node) => { node.onclick = () => { app.tab = node.dataset.tab; app.renderPanel(); }; });

/** Load a dropped or chosen file. @param {File} file */
async function takeFile(file) {
  if (file.name.toLowerCase().endsWith('.xml')) {
    await api('PUT', `/libraries/${encodeURIComponent(file.name)}`, file);
    await start(file.name);
    return;
  }
  if (!app.library) throw new Error('Load your rekordbox XML first.');
  toast('Reading the song…');
  const { key } = await api('POST', `/libraries/${encodeURIComponent(app.library)}/drop`, { name: file.name, size: file.size });
  await loadTracks();
  await openTrack(key);
}
byId('xml-file').onchange = (event) => {
  const file = event.target.files[0];
  event.target.value = '';             // so the same file can be chosen again
  if (file) app.attempt(() => takeFile(file));
};
document.addEventListener('dragover', (event) => { event.preventDefault(); document.body.classList.add('dropping'); });
document.addEventListener('dragleave', (event) => { if (!event.relatedTarget) document.body.classList.remove('dropping'); });
document.addEventListener('drop', (event) => {
  event.preventDefault();
  document.body.classList.remove('dropping');
  const file = event.dataTransfer.files[0];
  if (file) app.attempt(() => takeFile(file));
});

/** Keyboard shortcuts, off while typing in a field. */
document.addEventListener('keydown', (event) => {
  const typing = event.target.matches('input:not([type=checkbox]):not([type=range]), textarea, select');
  if (!app.session || typing) return;
  const key = event.key.toLowerCase();
  if ((event.metaKey || event.ctrlKey) && key === 'z') {
    event.preventDefault();
    if (event.shiftKey) app.session.redo(); else app.session.undo();
    return;
  }
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  const actions = {
    ' ': () => app.player.toggle(), arrowleft: () => jump(event.shiftKey ? -8 : -1), arrowright: () => jump(event.shiftKey ? 8 : 1),
    arrowup: () => jumpToCue(-1), arrowdown: () => jumpToCue(1), m: () => app.addMemory(''), c: () => byId('click').click(),
    d: () => { if (app.tab === 'grid') app.setDownbeat(); }, t: () => { if (app.tab === 'grid' && app.state.tempo.length) tap(app); },
  };
  const action = actions[key] || (/^[1-8]$/.test(key) ? () => app.pressPad(Number(key) - 1) : null);
  if (action) { event.preventDefault(); action(); }
});
window.addEventListener('beforeunload', (event) => { if (app.session && app.session.unsaved) { app.session.flush(); event.preventDefault(); } });

app.attempt(() => start());
frame();
