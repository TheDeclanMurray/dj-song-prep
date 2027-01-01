/**
 * Cue rules for the browser: section names, numbering and the hot cue layout from CUE-SPEC.md.
 * Pure functions, tested with Node (src/tests/js). They return new lists and never change input.
 */

export const MEMORY = -1;
export const PADS = 'ABCDEFGH';

// Section for each hot cue pad (docs/CUE-SPEC.md). G is always chosen by hand.
const PAD_SECTIONS = { 0: 'start', 1: 'break1', 2: 'build1', 3: 'drop1', 4: 'break2', 5: 'drop2', 7: 'outro' };

/** @param {string} key - Settings key such as "drop2" @returns {string} The family, "drop". */
function familyOf(key) { return key.replace(/\d+$/, ''); }

/**
 * Section families in settings order, such as start, break, build, drop, outro.
 * @param {Object<string, string>} labels - Section key to label, from settings.toml
 * @returns {Array<string>}
 */
export function families(labels) { return [...new Set(Object.keys(labels).map(familyOf))]; }

/**
 * Which section family a cue name belongs to, if any.
 * @param {string} name - Cue label
 * @param {Object<string, string>} labels
 * @returns {string} Family, or '' for a custom name
 */
export function sectionOf(name, labels) {
  const text = name.trim().toUpperCase();
  const match = Object.keys(labels).find((key) => {
    const label = labels[key].toUpperCase();
    // "DROP 1" also covers "DROP" and "DROP 4", which aren't in the settings file.
    return text === label || text.replace(/\s*\d+$/, '') === label.replace(/\s*\d+$/, '');
  });
  return match ? familyOf(match) : '';
}

/**
 * Renumber one family of memory cues in time order, so the first drop is always DROP 1.
 * Custom names and hot cues are left alone.
 * @param {Array<Object>} cues
 * @param {string} family
 * @param {Object<string, string>} labels
 * @returns {Array<Object>}
 */
export function renumber(cues, family, labels) {
  const numbered = Object.keys(labels).filter((key) => familyOf(key) === family && key !== family);
  if (!numbered.length) return cues;              // START and OUTRO have no numbers
  const stem = labels[numbered[0]].replace(/\s*\d+$/, '');
  const ordered = cues.filter((cue) => cue.num === MEMORY && sectionOf(cue.name, labels) === family)
    .sort((a, b) => a.start - b.start);
  return cues.map((cue) => {
    const position = ordered.indexOf(cue) + 1;
    if (!position) return cue;
    return { ...cue, name: labels[family + position] || `${stem} ${position}` };
  });
}

/**
 * Add a memory cue for a section, then renumber that section.
 * @param {Array<Object>} cues
 * @param {number} start - Seconds
 * @param {string} family - Section family, or '' for an unnamed cue
 * @param {Object<string, string>} labels
 * @returns {Array<Object>}
 */
export function addMemoryCue(cues, start, family, labels) {
  const name = family ? labels[family] || labels[`${family}1`] : '';
  const added = [...cues, { name, start, num: MEMORY, colour: null }];
  return family ? renumber(added, family, labels) : added;
}

/**
 * Fill empty hot cue pads from memory cues with matching names.
 * @param {Array<Object>} cues
 * @param {Object<string, string>} labels
 * @param {Object<string, Array<number>>} colours - Section key to [r, g, b]
 * @param {Array<number>} blockedPads - Pads that hold a loop
 * @returns {Array<Object>} Existing hot cues are never changed
 */
export function fillHotCues(cues, labels, colours, blockedPads) {
  const used = new Set([...cues.map((cue) => cue.num), ...blockedPads]);
  const added = [];
  Object.entries(PAD_SECTIONS).forEach(([pad, key]) => {
    const source = cues.find((cue) => cue.num === MEMORY && cue.name === labels[key]);
    if (source && !used.has(Number(pad))) {
      added.push({ name: source.name, start: source.start, num: Number(pad), colour: colours[key] || null });
    }
  });
  return [...cues, ...added];
}

/**
 * Turn a #tag on or off inside the comment text. rekordbox can search comments, and its XML has
 * no field for My Tag.
 * @param {string} comments
 * @param {string} tag - Without the #
 * @returns {string}
 */
export function toggleTag(comments, tag) {
  const words = comments.split(/\s+/).filter(Boolean);
  if (!words.includes(`#${tag}`)) return `${comments.trimEnd()} #${tag}`.trim();
  // Only the tag and the space before it go, so the rest of the comment keeps its layout.
  return comments.replace(new RegExp(`(^|\\s)#${tag.replace(/[^\w-]/g, '\\$&')}(?=\\s|$)`), '').trim();
}

/** @param {string} comments @param {string} tag @returns {boolean} True when the #tag is present. */
export function hasTag(comments, tag) { return comments.split(/\s+/).includes(`#${tag}`); }
