> Append-only log of design decisions. Add new entries with what and the date; never edit or remove
> past entries.

# Decisions

## 2026-12-28 - Project started
Build a tool that adds labeled cues to rekordbox tracks. rekordbox keeps doing the BPM and beatgrid.

## 2026-12-28 - House first
House has clear breakdowns and drops on regular phrases. Pop, hip-hop and R&B come later with their own rules.

## 2026-12-28 - Hot cues for jumping, memory cues for timing
Hot cues A-H follow the layout in CUE-SPEC.md. E is the second breakdown, F the second drop, and G is picked by hand.

## 2026-12-28 - Cues sit on the actual section start
Memory cues 16 bars early were considered. The start is simpler for now, and `lead_in_bars` can change it later.

## 2026-12-28 - Memory cues use labels, not colors
rekordbox's XML doesn't carry memory cue colors. Adding them would mean writing to rekordbox's database, which isn't worth the risk. Hot cues still use one color per section type.

## 2026-12-28 - Memory cues repeat the hot cue spots by default (proposed)
The countdown number only works with memory cues. This can be turned off with `match_hot_cues`. Confirm after trying it on real gear.

## 2026-12-28 - Use XML import, not the database
XML is a supported way in and out of rekordbox, and it leaves the live library alone until the user chooses to import.

## 2026-12-28 - Milestone 1 built stdlib-only, validated against a synthetic fixture
The XML round trip (read, grid snapping, write, CLI, safety guards) uses only the Python
standard library, so it needs no third-party install and sidesteps the Python 3.13/librosa
question until Milestone 2. Tests run against a hand-written `sample_collection.xml` fixture
rather than any real export or audio, so no library data or copyrighted music is in the repo.

## 2026-12-28 - Added `src/models.py` beyond the original module list
The shared dataclasses (`Track`, `TempoMarker`, `Cue`) live in their own module so `beatgrid.py`
and later `sections.py` can use the types without importing the XML layer. ARCHITECTURE.md's
module table was updated to match.

## 2026-12-28 - Tooling config in pyproject.toml, deps in requirements.txt
`pyproject.toml` holds only pytest and ruff config (incl. `pythonpath = ["."]` so tests import
`src.<module>`); `requirements.txt` holds installable tooling. `settings.toml` stays separate as
user cue config and is committed (it holds no secrets).

## 2026-12-28 - Target Python 3.13, develop on 3.12 for now
ARCHITECTURE.md targets 3.13+ (for librosa 1.1). The dev machine has 3.12, which is fine for the
stdlib-only Milestone 1; CI runs on 3.13. Revisit when Milestone 2 pulls in librosa/numpy.

## 2026-12-28 - Anchor cues on rekordbox's grid (Inizio), not a Battito-shifted downbeat
Some tracks have TEMPO `Battito` != 1, so `Inizio` is not beat 1. We first stepped back
`(Battito - 1)` beats to find a "true" downbeat, but on a real low-energy track ("Lost (Original
Mix)", Battito=3) that put START ~1s away from where rekordbox marks the start, and the actual
musical downbeat was genuinely ambiguous even by ear. Decision (with Declan): follow rekordbox's
own grid - treat `Inizio` (rekordbox's "1.1Bars") as the bar start and snap every cue to those red
bar-lines. START lands on rekordbox's start; other cues land on the nearest red bar-line even if
that beat is not strictly "beat 1" of the phrase. For Battito==1 tracks (the majority) this is
identical to before. Implemented in beatgrid.py `_downbeatPhase`.
Possible later refinement: optionally rename an existing first cue to "START" instead of skipping
the occupied pad (not done now - we keep the rule of never modifying existing cues).

## 2026-12-28 - Re-import workflow confirmed viable (Milestone 0 core check)
Verified on rekordbox 7.3.0 (Mac) that importing our XML onto tracks already in the collection
updates them with the new cues while keeping existing cues. This was the make-or-break risk; the
project's core approach (export -> add cues -> re-import) is sound. Path: Preferences -> Imported
Library -> "rekordbox xml" tree -> right-click Import to Collection -> "Yes" on the existing-track
prompt. See ISSUES-ENCOUNTERED.md for the full steps.

## 2026-12-28 - Build our own instead of using an existing tool
rekordbox 7's automatic cues and the open-source `djcues` were considered. A custom tool gives control over the layout, labels and rules. `djcues` also writes directly to rekordbox's database. Neither has been tested for this project.

## 2027-01-01 - Add a local web app
Checking cues by number, then carrying a flash drive to the Mac to hear them, was too slow. The app shows the waveform, grid and cues and plays the track. It should run on the Mac that has rekordbox, so the import file is already in place.

## 2027-01-01 - Docker for the web app (replaces "No Docker")
Declan's choice. Folders are mounted and paths converted, with music read-only. The command-line tool still runs without Docker.

## 2027-01-01 - Memory cues come first
They drive the countdown used to time drop swaps and mix-ins, so the page centers on them: each named memory cue starts a colored section, and a counter shows the bars left to the next one. Hot cues can be filled in from them.

## 2027-01-01 - By-hand edits may change or delete existing cues
The "never change an existing cue" rule still applies to automatic placement. In the app the user does it on purpose, with undo and a way back to rekordbox's version.

## 2027-01-01 - Edited grids start on beat 1
When a grid marker is edited, `Battito` is written as 1, because the user has just said where the bar starts. Untouched grids are written exactly as they came.

## 2027-01-01 - Quick tags go in Comments
rekordbox's XML has no My Tag field. `#words` in Comments import fine and can be searched.

## 2027-01-01 - Extended versions are new AIFF files
The original stays as it is. AIFF holds tags and plays on CDJs. Joins are crossfaded over the 10 ms before the bar line so the kick isn't softened.

## 2027-01-01 - No stem separation
Free tools only make separate files. Declan needs to drop vocals live, which is what rekordbox's paid plan does.
