/**
 * Audio playback with exact timing, a loop, and a metronome that follows the beatgrid.
 *
 * The whole track is held in memory and played through Web Audio, so the music, the clicks and
 * the on-screen position all run off one clock.
 */
import { beatsBetween } from './grid.js';

// Clicks are queued this far ahead, and the queue is topped up this often.
const LOOKAHEAD_SECONDS = 0.15;
const SCHEDULE_MS = 40;
const CLICK_SECONDS = 0.03;
const CLICK_GAIN = 0.7;
const BAR_CLICK_HZ = 1760;
const BEAT_CLICK_HZ = 1100;

/** Plays one track at a time. Set `grid` and `clickOn` for the metronome. */
export class Player {
  constructor() {
    this.context = null;     // created on first load
    this.buffer = null;      // the decoded track
    this.source = null;      // playing node, or null when paused
    this.position = 0;       // track time when playback last started or stopped
    this.startedAt = 0;      // context time when playback last started
    this.scheduledTo = 0;    // context time up to which clicks are queued
    this.loop = null;        // {start, end} in seconds, or null
    this.grid = [];
    this.clickOn = false;
    setInterval(() => this.scheduleClicks(), SCHEDULE_MS);
  }

  /** @returns {number} Track length in seconds, 0 when nothing is loaded. */
  get duration() { return this.buffer ? this.buffer.duration : 0; }
  /** @returns {boolean} */
  get playing() { return this.source !== null; }

  /** Unload the current track. */
  clear() { this.pause(); this.buffer = null; this.position = 0; this.loop = null; }

  /**
   * Decode a WAV file, ready to hand to use().
   * @param {ArrayBuffer} data
   * @returns {Promise<AudioBuffer>}
   */
  decode(data) {
    if (!this.context) {
      this.context = new AudioContext();
      this.music = this.context.createGain();
      this.music.connect(this.context.destination);
    }
    return this.context.decodeAudioData(data);
  }

  /** @param {AudioBuffer} buffer - Track to play from now on */
  use(buffer) { this.clear(); this.buffer = buffer; }

  /**
   * Convert a context time to a track time, allowing for the loop.
   * @param {number} contextTime
   * @returns {number}
   */
  trackTimeAt(contextTime) {
    const time = this.position + Math.max(0, contextTime - this.startedAt);
    if (!this.loop || time < this.loop.end) return time;
    return this.loop.start + (time - this.loop.start) % (this.loop.end - this.loop.start);
  }

  /** @returns {number} The position being heard right now, in seconds. */
  get time() {
    if (!this.playing) return this.position;
    // What is heard lags what is queued by the output delay (large on Bluetooth).
    return Math.min(this.duration, this.trackTimeAt(this.context.currentTime - (this.context.outputLatency || 0)));
  }

  /** Start playing from the current position. */
  play() {
    if (!this.buffer || this.playing) return;
    this.context.resume();                       // browsers start audio paused until a click
    if (this.position >= this.duration - 0.01) this.position = 0;
    const source = this.context.createBufferSource();
    source.buffer = this.buffer;
    if (this.loop) { source.loop = true; source.loopStart = this.loop.start; source.loopEnd = this.loop.end; }
    source.connect(this.music);
    source.onended = () => { if (this.source === source) this.pause(); };
    this.startedAt = this.scheduledTo = this.context.currentTime;
    source.start(0, this.position);
    this.source = source;
  }

  /** Stop, keeping the position. */
  pause() {
    if (!this.playing) return;
    this.position = this.time;
    const source = this.source;
    this.source = null;                          // cleared first so onended ignores this stop
    source.stop();
  }

  /** Play or pause. */
  toggle() { if (this.playing) this.pause(); else this.play(); }

  /** Move to a time, leaving any loop. @param {number} time - Seconds */
  seek(time) {
    const wasPlaying = this.playing;
    this.pause();
    this.loop = null;
    this.position = Math.min(Math.max(0, time), this.duration);
    if (wasPlaying) this.play();
  }

  /** Repeat a stretch until the next seek. @param {number} start @param {number} end - Seconds */
  playLoop(start, end) {
    this.pause();
    this.loop = { start, end };
    this.position = start;
    this.play();
  }

  /** @param {number} level - Music volume, 0 to 1 */
  setVolume(level) { if (this.music) this.music.gain.value = level; }

  /** Queue the metronome clicks that fall in the next moment. */
  scheduleClicks() {
    if (!this.playing) return;
    const from = Math.max(this.scheduledTo, this.context.currentTime);
    const to = this.context.currentTime + LOOKAHEAD_SECONDS;
    if (to <= from) return;
    this.scheduledTo = to;
    if (!this.clickOn || !this.grid.length) return;

    const trackFrom = this.trackTimeAt(from), trackTo = this.trackTimeAt(to);
    if (trackTo >= trackFrom) { this.queueClicks(trackFrom, trackTo, from); return; }
    // The loop wraps inside this window, so handle each side of the join.
    const untilWrap = this.loop.end - trackFrom;
    this.queueClicks(trackFrom, this.loop.end, from);
    this.queueClicks(this.loop.start, trackTo, from + untilWrap);
  }

  /**
   * Queue clicks for a stretch of the track.
   * @param {number} from - Track time
   * @param {number} to - Track time
   * @param {number} contextTime - Context time at which `from` plays
   */
  queueClicks(from, to, contextTime) {
    beatsBetween(this.grid, from, Math.min(to, this.duration)).forEach((beat) => {
      const at = contextTime + beat.time - from;
      const tone = this.context.createOscillator(), gain = this.context.createGain();
      tone.frequency.value = beat.isBar ? BAR_CLICK_HZ : BEAT_CLICK_HZ;
      gain.gain.setValueAtTime(CLICK_GAIN, at);
      gain.gain.exponentialRampToValueAtTime(0.001, at + CLICK_SECONDS);
      tone.connect(gain).connect(this.context.destination);
      tone.start(at);
      tone.stop(at + CLICK_SECONDS);
    });
  }
}
