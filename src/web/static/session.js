/**
 * The open track's editable state: undo history and automatic saving.
 * Knows nothing about the page; app.js is told about changes through callbacks.
 */

const SAVE_DELAY_MS = 500;
const MAX_HISTORY = 200;

/** Holds one track's state {tempo, cues, tags}. Replace it with edit(); never change it in place. */
export class Session {
  /**
   * @param {Object} state - State from the server
   * @param {function(Object): Promise} save - Sends a state to the server
   * @param {Object} on - Callbacks: changed(), saving(), saved(), failed(error)
   */
  constructor(state, save, on) {
    this.state = state;
    this.save = save;
    this.on = on;
    this.past = [];
    this.future = [];
    this.timer = null;
    this.unsaved = false;
    this.queue = Promise.resolve();   // saves run one after another, so an old one can't win
    this.group = null;                // name of the edit in progress, for merging small steps
  }

  /**
   * Apply a change.
   * @param {Object} changes - Parts of the state to replace
   * @param {string} [group] - Steps in a row with the same name undo together (typing, dragging)
   */
  edit(changes, group = null) {
    if (!group || group !== this.group) {
      this.past.push(this.state);
      if (this.past.length > MAX_HISTORY) this.past.shift();
    }
    this.group = group;
    this.future = [];
    this.set({ ...this.state, ...changes });
  }

  /** End a group, so the next step can be undone separately. */
  endGroup() { this.group = null; }

  /** Go back one step. */
  undo() { this.step(this.past, this.future); }
  /** Go forward one step. */
  redo() { this.step(this.future, this.past); }

  /** Move between the undo and redo lists. @param {Array} from @param {Array} to */
  step(from, to) {
    if (!from.length) return;
    to.push(this.state);
    this.group = null;
    this.set(from.pop());
  }

  /** Use a new state and save it shortly. @param {Object} state */
  set(state) {
    this.state = state;
    this.unsaved = true;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.flush(), SAVE_DELAY_MS);
    this.on.changed();
  }

  /**
   * Save now if anything is waiting.
   * @returns {Promise<boolean>} True when everything is saved
   */
  flush() {
    clearTimeout(this.timer);
    if (this.unsaved) {
      this.unsaved = false;
      const state = this.state;
      this.on.saving();
      this.queue = this.queue.then(() => this.save(state)).then(
        (result) => { if (!this.unsaved) this.on.saved(result); return true; },
        (error) => { this.unsaved = true; this.on.failed(error); return false; },
      );
    }
    return this.queue.then((result) => result !== false);
  }
}
