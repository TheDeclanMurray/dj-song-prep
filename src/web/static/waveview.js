/**
 * Draws the two waveforms: the zoomed one, which scrolls under a fixed playhead, and the
 * overview of the whole track. Also handles clicking and dragging on them.
 *
 * It draws from a `scene` object supplied by app.js and reports actions through callbacks, so it
 * holds no track data of its own.
 */
import { beatsBetween, barLength, markerIndexAt } from './grid.js';
import { MEMORY, PADS } from './cues.js';

const BANDS = 3;
// Waveform colours, drawn back to front: low, mid, high.
const BAND_COLOURS = ['#2f6fed', '#f0a03c', '#f4f1ea'];
const SECTION_COLOURS = { start: '#28e214', break: '#305aff', build: '#e8c500', drop: '#e62828', outro: '#aa46dc' };
const PLAIN_SECTION = '#6b7480';
const COLOURS = {
  background: '#0b0d10', beat: 'rgba(255,255,255,.22)', bar: 'rgba(255,84,84,.85)', text: '#aab3bf',
  playhead: '#ffffff', memory: '#ff5454', hot: '#7d8794', marker: '#ffd23e', loop: '#4fd1c5',
  driftGood: '#37c978', driftWarn: '#e8b43a', driftBad: '#ff4d4d', cut: 'rgba(11,13,16,.72)',
};
// Zoom limits in pixels per second, and how far one wheel step zooms.
const MIN_ZOOM = 12, MAX_ZOOM = 1200, ZOOM_SPEED = 0.0015;
// Layout of the zoomed view, in pixels.
const TOP_BAND = 30, BOTTOM_BAND = 24, DRIFT_HEIGHT = 5, FLAG = 11, FLAG_HIT = 9;
// Moving less than this counts as a click rather than a drag.
const CLICK_PIXELS = 4;
// Below these spacings lines would blur together, so they are left out.
const MIN_BEAT_PIXELS = 9, MIN_BAR_LABEL_PIXELS = 34;
// Drift limits in ms: fine, worth a look, wrong.
const DRIFT_OK = 12, DRIFT_WARN = 30;

/** Both waveforms and their mouse handling. */
export class WaveView {
  /**
   * @param {HTMLCanvasElement} zoomCanvas
   * @param {HTMLCanvasElement} overviewCanvas
   * @param {Object} on - Callbacks: seek(time), moveCue(cue, time, event), endMove()
   */
  constructor(zoomCanvas, overviewCanvas, on) {
    this.zoomCanvas = zoomCanvas;
    this.overviewCanvas = overviewCanvas;
    this.on = on;
    this.zoom = 110;            // pixels per second
    this.peaks = null;          // Uint8Array, three bytes per frame
    this.rate = 1;              // frames per second
    this.overviewImage = null;  // pre-drawn overview waveform, redrawn only when needed
    this.centre = 0;            // time under the playhead at the last draw
    this.scene = null;
    this.listen();
  }

  /** @param {Uint8Array|null} peaks @param {number} rate - Frames per second */
  setPeaks(peaks, rate) { this.peaks = peaks; this.rate = rate; this.overviewImage = null; }

  /**
   * Match a canvas to its size on screen, including high-density displays.
   * @param {HTMLCanvasElement} canvas
   * @returns {{pen: CanvasRenderingContext2D, width: number, height: number}} Sizes in CSS pixels
   */
  prepare(canvas) {
    const scale = window.devicePixelRatio || 1;
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale)) {
      canvas.width = Math.round(width * scale);
      canvas.height = Math.round(height * scale);
      if (canvas === this.overviewCanvas) this.overviewImage = null;
    }
    const pen = canvas.getContext('2d');
    pen.setTransform(scale, 0, 0, scale, 0, 0);
    pen.fillStyle = COLOURS.background;
    pen.fillRect(0, 0, width, height);
    return { pen, width, height };
  }

  /**
   * Draw one frame.
   * @param {Object} scene - {time, duration, grid, cues, sections, drift, plan, selected}
   */
  draw(scene) {
    this.scene = scene;
    this.centre = scene.time;
    this.drawZoom(scene);
    this.drawOverview(scene);
  }

  /**
   * Draw waveform columns.
   * @param {CanvasRenderingContext2D} pen
   * @param {number} width - Columns to draw
   * @param {number} middle - Y of the centre line
   * @param {number} reach - Tallest bar above the centre line
   * @param {function(number): number} timeAt - Time at a column
   */
  drawPeaks(pen, width, middle, reach, timeAt) {
    if (!this.peaks) return;
    const frames = this.peaks.length / BANDS;
    for (let band = 0; band < BANDS; band++) {
      pen.fillStyle = BAND_COLOURS[band];
      for (let x = 0; x < width; x++) {
        const from = Math.max(0, Math.floor(timeAt(x) * this.rate));
        const to = Math.min(frames, Math.max(from + 1, Math.floor(timeAt(x + 1) * this.rate)));
        if (timeAt(x + 1) <= 0) continue;
        let peak = 0;
        for (let frame = from; frame < to; frame++) peak = Math.max(peak, this.peaks[frame * BANDS + band]);
        const size = peak / 255 * reach;
        if (size > 0.3) pen.fillRect(x, middle - size, 1, size * 2);
      }
    }
  }

  /** @param {number} time @returns {number} X position in the zoomed view. */
  xAt(time) { return this.zoomCanvas.clientWidth / 2 + (time - this.centre) * this.zoom; }
  /** @param {number} x @returns {number} Time at a zoomed view position. */
  timeAt(x) { return this.centre + (x - this.zoomCanvas.clientWidth / 2) / this.zoom; }

  /** @param {Object} scene */
  drawZoom(scene) {
    const { pen, width, height } = this.prepare(this.zoomCanvas);
    const top = TOP_BAND, bottom = height - BOTTOM_BAND;
    this.drawPeaks(pen, width, (top + bottom) / 2, (bottom - top) / 2 - 2, (x) => this.timeAt(x));
    const from = Math.max(0, this.timeAt(0)), to = Math.min(scene.duration, this.timeAt(width));
    this.drawSections(pen, scene, (time) => this.xAt(time), 0, 13, true);
    this.drawGrid(pen, scene, from, to, top, bottom);
    this.drawPlan(pen, scene, (time) => this.xAt(time), top, bottom, true);
    this.drawDrift(pen, scene, (time) => this.xAt(time), height - DRIFT_HEIGHT);
    scene.cues.forEach((cue) => this.drawFlag(pen, cue, this.xAt(cue.start), top, bottom, cue === scene.selected));
    pen.fillStyle = COLOURS.playhead;
    pen.fillRect(width / 2 - 1, top - 4, 2, bottom - top + 8);
  }

  /** Draw beat lines, bar numbers and tempo markers. */
  drawGrid(pen, scene, from, to, top, bottom) {
    if (!scene.grid.length) return;
    const beatPixels = this.zoom * 60 / scene.grid[markerIndexAt(scene.grid, this.centre)].bpm;
    const barPixels = this.zoom * barLength(scene.grid[markerIndexAt(scene.grid, this.centre)]);
    // Label every 1, 2, 4, 8... bars, whichever leaves room to read them.
    let every = 1;
    while (barPixels * every < MIN_BAR_LABEL_PIXELS) every *= 2;
    pen.font = '10px ui-monospace, Menlo, monospace';
    pen.textAlign = 'left';
    beatsBetween(scene.grid, from, to).forEach((beat) => {
      const x = Math.round(this.xAt(beat.time));
      const isLabelled = beat.isBar && (beat.bar - 1) % every === 0;
      if (beat.isBar && (barPixels > MIN_BEAT_PIXELS || isLabelled)) {
        pen.fillStyle = COLOURS.bar;
        pen.fillRect(x, top, 1, bottom - top);
      } else if (!beat.isBar && beatPixels > MIN_BEAT_PIXELS) {
        pen.fillStyle = COLOURS.beat;
        pen.fillRect(x, top, 1, bottom - top);
      }
      if (isLabelled) { pen.fillStyle = COLOURS.text; pen.fillText(String(beat.bar), x + 3, bottom + 12); }
    });
    // Tempo changes, including the first marker.
    scene.grid.forEach((marker) => {
      const x = Math.round(this.xAt(marker.inizio));
      pen.fillStyle = COLOURS.marker;
      pen.fillRect(x - 1, top, 2, bottom - top);
      pen.fillText(`${marker.bpm.toFixed(2)}`, x + 4, bottom - 5);
    });
  }

  /** Draw the coloured section strip, from one named memory cue to the next. */
  drawSections(pen, scene, xOf, y, height, withNames) {
    scene.sections.forEach((section) => {
      const x = xOf(section.start), width = xOf(section.end) - x;
      if (x + width < 0 || x > pen.canvas.clientWidth) return;
      pen.fillStyle = SECTION_COLOURS[section.family] || PLAIN_SECTION;
      pen.globalAlpha = 0.85;
      pen.fillRect(x, y, Math.max(1, width - 1), height);
      pen.globalAlpha = 1;
      if (!withNames) return;
      // Keep the name on screen while any of its section is visible.
      pen.save();
      pen.beginPath(); pen.rect(x, y, width, height); pen.clip();
      pen.fillStyle = section.family === 'build' || section.family === 'start' ? '#111' : '#fff';
      pen.font = '600 10px system-ui, sans-serif';
      pen.textAlign = 'left';
      pen.fillText(section.name, Math.max(x, 0) + 5, y + height - 3);
      pen.restore();
    });
  }

  /** Draw the extended-edit loops and shade what will be cut. */
  drawPlan(pen, scene, xOf, top, bottom) {
    const plan = scene.plan;
    if (!plan) return;
    const shade = (from, to, colour, alpha) => {
      pen.globalAlpha = alpha;
      pen.fillStyle = colour;
      pen.fillRect(xOf(from), top, xOf(to) - xOf(from), bottom - top);
      pen.globalAlpha = 1;
    };
    shade(0, plan.songStart, COLOURS.cut, 1);
    shade(plan.songEnd, scene.duration, COLOURS.cut, 1);
    [plan.intro, plan.outro].forEach((loop) => { if (loop.repeats) shade(loop.start, loop.end, COLOURS.loop, 0.3); });
  }

  /** Draw the grid check: green where the grid fits the beats, red where it is off. */
  drawDrift(pen, scene, xOf, y) {
    (scene.drift || []).forEach((part) => {
      if (part.offsetMs === null) return;
      const off = Math.abs(part.offsetMs);
      pen.fillStyle = off <= DRIFT_OK ? COLOURS.driftGood : off <= DRIFT_WARN ? COLOURS.driftWarn : COLOURS.driftBad;
      pen.fillRect(xOf(part.start), y, Math.max(1, xOf(part.end) - xOf(part.start) - 1), DRIFT_HEIGHT);
    });
  }

  /** Draw a cue: memory cues as triangles on top, hot cues as lettered tabs below. */
  drawFlag(pen, cue, x, top, bottom, isSelected) {
    const isMemory = cue.num === MEMORY;
    const colour = isMemory ? COLOURS.memory : cue.colour ? `rgb(${cue.colour.join(',')})` : COLOURS.hot;
    pen.fillStyle = colour;
    pen.fillRect(Math.round(x), top, isSelected ? 2 : 1, bottom - top);
    if (isMemory) {
      pen.beginPath();
      pen.moveTo(x - FLAG / 2 - 1, top - FLAG - 2); pen.lineTo(x + FLAG / 2 + 1, top - FLAG - 2); pen.lineTo(x, top);
      pen.fill();
      if (isSelected) { pen.strokeStyle = '#fff'; pen.lineWidth = 1.5; pen.stroke(); }
    } else {
      pen.fillRect(x, bottom - 15, 15, 15);
      pen.fillStyle = '#000';
      pen.font = '700 11px system-ui, sans-serif';
      pen.textAlign = 'center';
      pen.fillText(PADS[cue.num] || '?', x + 7.5, bottom - 4);
      pen.textAlign = 'left';
    }
  }

  /** @param {Object} scene */
  drawOverview(scene) {
    const { pen, width, height } = this.prepare(this.overviewCanvas);
    if (!scene.duration) return;
    const xOf = (time) => time / scene.duration * width;
    if (!this.overviewImage && this.peaks) this.overviewImage = this.renderOverview(width, height, scene.duration);
    if (this.overviewImage) pen.drawImage(this.overviewImage, 0, 0, width, height);
    this.drawSections(pen, scene, xOf, 0, 5, false);
    this.drawPlan(pen, scene, xOf, 6, height - DRIFT_HEIGHT - 1);
    this.drawDrift(pen, scene, xOf, height - DRIFT_HEIGHT);
    scene.cues.forEach((cue) => {
      pen.fillStyle = cue.num === MEMORY ? COLOURS.memory : cue.colour ? `rgb(${cue.colour.join(',')})` : COLOURS.hot;
      pen.fillRect(xOf(cue.start), cue.num === MEMORY ? 6 : height - 16, 2, 9);
    });
    scene.grid.slice(1).forEach((marker) => { pen.fillStyle = COLOURS.marker; pen.fillRect(xOf(marker.inizio), 6, 1, height - 12); });
    // The stretch shown in the zoomed view.
    const half = this.zoomCanvas.clientWidth / 2 / this.zoom;
    pen.strokeStyle = 'rgba(255,255,255,.35)';
    pen.strokeRect(xOf(scene.time - half), 6.5, xOf(half * 2), height - 13);
    pen.fillStyle = COLOURS.playhead;
    pen.fillRect(xOf(scene.time) - 1, 0, 2, height);
  }

  /** @returns {HTMLCanvasElement} The overview waveform, drawn once and reused every frame. */
  renderOverview(width, height, duration) {
    const scale = window.devicePixelRatio || 1;
    const image = document.createElement('canvas');
    image.width = Math.round(width * scale); image.height = Math.round(height * scale);
    const pen = image.getContext('2d');
    this.drawPeaks(pen, image.width, image.height / 2, image.height / 2 - 8 * scale, (x) => x / image.width * duration);
    return image;
  }

  /**
   * The cue whose flag is under the mouse.
   * @param {number} x @param {number} y - Position in the zoomed view
   * @returns {Object|null}
   */
  cueAt(x, y) {
    const bottom = this.zoomCanvas.clientHeight - BOTTOM_BAND;
    // Later cues are drawn on top, so they are checked first.
    return [...(this.scene ? this.scene.cues : [])].reverse().find((cue) => {
      const left = this.xAt(cue.start);
      if (cue.num === MEMORY) return y > TOP_BAND - FLAG - 5 && y < TOP_BAND + 3 && Math.abs(x - left) < FLAG_HIT;
      return y > bottom - 17 && y < bottom + 2 && x >= left - 2 && x <= left + 17;
    }) || null;
  }

  /** Attach mouse handling to both canvases. */
  listen() {
    const canvas = this.zoomCanvas;
    let drag = null;       // {startX, startTime, cue, moved}
    canvas.addEventListener('pointerdown', (event) => {
      if (!this.scene || !this.scene.duration) return;
      canvas.setPointerCapture(event.pointerId);
      const cue = this.cueAt(event.offsetX, event.offsetY);
      drag = { startX: event.offsetX, startTime: cue ? cue.start : this.centre, cue, moved: false };
    });
    canvas.addEventListener('pointermove', (event) => {
      if (!drag) { canvas.style.cursor = this.cueAt(event.offsetX, event.offsetY) ? 'ew-resize' : 'grab'; return; }
      const pixels = event.offsetX - drag.startX;
      if (!drag.moved && Math.abs(pixels) < CLICK_PIXELS) return;
      drag.moved = true;
      // Dragging a flag moves the cue; dragging anywhere else pulls the waveform along.
      if (drag.cue) drag.cue = this.on.moveCue(drag.cue, drag.startTime + pixels / this.zoom, event);
      else this.on.seek(drag.startTime - pixels / this.zoom);
    });
    canvas.addEventListener('pointerup', (event) => {
      if (!drag) return;
      if (drag.moved && drag.cue) this.on.endMove();
      if (!drag.moved) this.on.seek(drag.cue ? drag.cue.start : this.timeAt(event.offsetX));
      drag = null;
    });
    canvas.addEventListener('pointercancel', () => { if (drag && drag.moved && drag.cue) this.on.endMove(); drag = null; });
    canvas.addEventListener('wheel', (event) => {
      event.preventDefault();
      this.zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, this.zoom * Math.exp(-event.deltaY * ZOOM_SPEED)));
    }, { passive: false });

    const overviewSeek = (event) => {
      if (this.scene && this.scene.duration && event.buttons === 1) {
        this.on.seek(event.offsetX / this.overviewCanvas.clientWidth * this.scene.duration);
      }
    };
    this.overviewCanvas.addEventListener('pointerdown', overviewSeek);
    this.overviewCanvas.addEventListener('pointermove', overviewSeek);
  }
}
