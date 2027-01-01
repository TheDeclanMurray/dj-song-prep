> Append-only log of problems hit and how they were resolved. Add new entries with what, the
> resolution and the date; never edit or remove past entries.

# Issues Encountered

## 2026-12-28 - Milestone 1 validated against a real rekordbox 7.3.0 export
**Context:** ran the tool on a real "Export Collection in xml format" file (169 tracks).
**Result:** parsed with no reader changes needed. 147 tracks processed, 22 skipped (no grid -
sampler one-shots and short clips). All 451 tool-placed cues landed exactly on the beatgrid;
existing cues were preserved (empty pads filled only); non-ASCII titles (e.g. "Inéz", UTF-8
`c3 a9`) round-tripped byte-for-byte. The `�` seen in the terminal was only the Windows console
code page (cp1252) failing to display accents, not a data problem.

## 2026-12-28 - rekordbox XML import may not update tracks already in the collection (open, Milestone 0)
**Problem (reported, to verify):** rekordbox's XML import is widely reported to only *add* tracks
that are not yet in the collection, and to skip updating tracks that already exist - which would
mean our re-import never applies new cues to the tracks the DJ already has. This is the core risk
in ARCHITECTURE.md and the #1 Milestone 0 item.
**Reported workaround:** open the playlist on the "rekordbox xml" tab, select the tracks, right-
click and choose "Import To Collection" (rather than dragging). Source: rekord.cloud blog on the
rekordbox XML import bug; third-party, version-dependent.
**Status:** unverified on rekordbox 7.3.0. Test with data/library-test-2tracks.xml: import onto
the two tracks (already in the collection) and record whether the new hot cue B "TEST" and the
memory cues actually appear. If existing tracks are not updated, the whole re-import workflow needs
rethinking before going further.

## 2026-12-28 - RESOLVED: re-import DOES update existing tracks with new cues (rekordbox 7.3.0)
Follow-up to the import-bug entry above. Tested with data/library-test-2tracks.xml on two tracks
already in the collection (Ocean Drive, I Follow Rivers). The working path on macOS:
1. rekordbox app menu -> Settings/Preferences (NOT File) -> Bridge/Advanced -> "Imported Library"
   -> select the XML. (File menu has no Preferences on Mac.)
2. The "rekordbox xml" node appears in the left tree. Double-click it -> open the "Auto Cues"
   playlist (or All Tracks).
3. Select the tracks -> right-click -> "Import to Collection".
4. rekordbox prompts "this track already exists... load information in the tag of the library being
   imported? Beat grid and key will not be loaded if the track is locked against analyzing." -> Yes.
**Result:** the new hot cue B "TEST" (blue) appeared on both existing tracks, and the pre-existing
hot cue A ("1.1Bars") was preserved. So the export -> add cues -> re-import workflow is viable; the
"only adds new tracks" bug does not block us when using right-click Import to Collection + Yes.
**Note:** the grid/key lock caveat is harmless for us - we keep rekordbox's grid and only add cues.

## 2026-12-28 - Battito != 1: grid anchor is not always a downbeat (open, for Milestone 0/2)
**Problem:** some tracks have TEMPO `Battito` of 2-4, meaning `Inizio` sits on a later beat of a
bar, not beat 1. Example: "Lost (Original Mix)" has `inizio=0.023, battito=3`. Our grid math then
puts the first true downbeat at ~1.0s, but rekordbox has its own start marker ("1.1Bars") at
~0.023s (the grid anchor). So "first downbeat of the song" (CUE-SPEC hot cue A) is ambiguous for
these tracks.
**Status:** unresolved. Does not affect Milestone 1 (placed cues are self-consistent on our grid).
**Next:** in Milestone 0, open a Battito!=1 track in rekordbox's grid view and confirm where bar
1 / beat 1 actually is, and whether cue placement should anchor to the first true downbeat or to
the grid anchor. Decide, then encode it in beatgrid.py before Milestone 2 places section cues.

## 2026-12-28 - RESOLVED: anchor on Inizio (rekordbox's "1.1Bars"), ignore Battito
Checked "Lost (Original Mix)" (Battito=3) by ear and against rekordbox's grid with Declan. The real
downbeat is genuinely ambiguous on this low-energy track, and rekordbox defaults its "1.1Bars"
marker to the grid anchor (Inizio). Decision: follow rekordbox - anchor the downbeat grid on Inizio
and snap all cues to those red bar-lines (see DECISIONS.md 2026-12-28). beatgrid.py `_downbeatPhase`
now returns Inizio directly. Battito=1 tracks are unchanged; Battito!=1 tracks now put START on the
rekordbox start instead of ~1 bar/2 beats later. 48 tests pass.

## 2026-12-28 - rekordbox XML has no memory cue colors
**Problem:** the plan was to match colors across hot cues and memory cues, but the XML has no color for memory cues.
**Resolution:** memory cues use labels such as `BREAK 2` and `DROP 2`. Hot cues keep their colors.

## 2027-01-01 - Grid fit got stuck on larger tempo changes
**Problem:** fitting a section that went from 125 to 128 BPM stopped at 126.95, because it only searched 2 BPM either side. Found by running the page on a generated song; the unit tests only tried small errors.
**Resolution:** it now searches 6 BPM either side, and a new tempo section searches every tempo. Tests cover it.

## 2027-01-01 - Extend loops went off the bar after a grid edit
**Problem:** the loop points were set when the track opened and didn't follow later grid changes, which gave off-beat joins.
**Resolution:** the loop points move to the new grid whenever it changes (`realignPlan` in `grid.js`).

## 2027-01-01 - Docker image not built from its own Dockerfile yet
**Problem:** the cloud session's network blocks Debian's package server, so `apt-get` failed there. The same app and compose file were tested on an Ubuntu base image instead and worked.
**Next:** confirm with `docker compose up --build` on the Mac.
