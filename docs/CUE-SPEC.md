> The cue layout, labels, colors and settings the code must follow. Snapshot: update in place when
> the layout changes, and log the reason in DECISIONS.md.

# Cue Spec

## Hot cues

| Pad | Label | Where | Color |
|---|---|---|---|
| A | `START` | First downbeat of the song | Green |
| B | `BREAK 1` | Start of the first breakdown | Blue |
| C | `BUILD 1` | Start of the first build | Yellow |
| D | `DROP 1` | Start of the first drop | Red |
| E | `BREAK 2` | Start of the second breakdown | Blue |
| F | `DROP 2` | Start of the second drop | Red |
| G | Set by hand | Signature moment, such as a vocal hook or iconic lyric | Pink |
| H | `OUTRO` | Start of the outro | Purple |

There is no hot cue for the second build, because jumping to E leads into it.

## Memory cues

Labels only, no colors.

| Label | Where |
|---|---|
| `START`, `BREAK 1`, `BUILD 1`, `DROP 1`, `BREAK 2`, `DROP 2`, `OUTRO` | Same spots as the hot cues |
| `BUILD 2` | Start of the second build |
| `BREAK 3`, `BUILD 3`, `DROP 3` | Start of the third set, if there is one |

**Why they repeat the hot cues:** rekordbox's bar and beat countdown only counts to memory cues. Without the repeats, it would skip most sections. Set `match_hot_cues = false` to turn this off.

**Possible downside:** on some CDJs, a memory cue can hide the hot cue letter at the same spot until it has passed.

### Limit of 10
The plan assumes 10 memory cues per track, to be confirmed in milestone 0. If a track has more, keep them in this order:

1. `OUTRO`
2. `BREAK 2`
3. `DROP 2`
4. `BREAK 3`
5. `DROP 3`
6. `BUILD 2`
7. `DROP 1`
8. `BREAK 1`
9. `BUILD 1`
10. `BUILD 3`
11. `START`

Middle and late sections come first because they matter most for mixing out early.

## What each section means

| Section | Definition for house |
|---|---|
| Intro | From the first downbeat to the first full groove. The kick and bass coming in here is **not** a drop. |
| Breakdown | Kick and bass fall away for at least 8 bars, after the intro |
| Build | Tension rises at the end of a breakdown: more snare or hi-hat, risers, less bass |
| Drop | Kick and bass return after a breakdown |
| Outro | Last stretch where parts are stripped away and don't come back |

## Placement rules
1. Every cue lands on a downbeat in rekordbox's grid. "Downbeat" means a red bar-line as
   rekordbox draws it: the grid is anchored on the TEMPO `Inizio` (rekordbox's "1.1Bars"
   position) and repeats every bar. `Battito` is not used to shift this - see DECISIONS.md
   (2026-12-28). So START sits on rekordbox's own start marker even on tracks whose `Battito`
   is not 1.
2. Section starts snap to the nearest 8-bar phrase, unless the audio clearly changes elsewhere.
3. Cues sit on the actual start of the section (`lead_in_bars = 0`).
4. If a section is missing or unclear, leave its slot empty and list it in the report. Don't shift other cues into the gap.
5. Existing cues stay as they are. Only empty hot cue pads are filled, and a memory cue is skipped if one is already within a beat of that spot.

## Settings

| Setting | Default | What it does |
|---|---|---|
| `lead_in_bars` | `0` | Places memory cues this many bars before the section. Hot cues always stay on the start. |
| `match_hot_cues` | `true` | Adds memory cues at the same spots as hot cues |
| `max_memory_cues` | `10` | Most memory cues per track |
| `overwrite_existing` | `false` | Replaces existing cues instead of filling gaps |
| `phrase_bars` | `8` | Phrase length used for snapping |
| `min_breakdown_bars` | `8` | Shortest stretch that counts as a breakdown |
| `min_confidence` | `0.6` | Below this, the slot is left empty. Tune in milestone 3. |
| `labels` | As above | Text for each section |
| `colors` | As above | Hot cue color for each section |

When `lead_in_bars` is above 0, memory cue labels show it, such as `16 > DROP 2`.

## Hot cue color values

| Color | RGB | Status |
|---|---|---|
| Green | 40, 226, 20 | Reported from rekordbox 7 exports |
| Blue | 48, 90, 255 | Reported from rekordbox 7 exports |
| Red | 230, 40, 40 | Reported from rekordbox 7 exports |
| Yellow | To confirm | Set one by hand, export, read the value |
| Pink | To confirm | Same |
| Purple | To confirm | Same |

## Open questions
- Should `START` be the first beat, or the first beat with a kick when a track opens with ambience?
- If a track has only one breakdown and drop, should E and F stay empty? The current answer is yes.
