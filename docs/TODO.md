> Active tasks only. Finished items are removed, not marked done. See DECISIONS.md or the Progress
> section of CLAUDE.md if a completed item is worth remembering.

# TODO

## Needed from Declan
- [x] OS: Mac
- [ ] rekordbox version (number)
- [ ] What you play on: controller with a laptop, or CDJs with a USB
- [ ] 3-5 analyzed house tracks with checked grids (the files currently in `data/input_tracks`
      are raw pre-rekordbox audio, not the analyzed versions - replace with analyzed ones)
- [ ] XML export with beatgrid information included (**File > Export Collection in xml format**)
- [ ] Hand-marked cues on 1-2 of those tracks, growing to 10 for the final test

## Web app: confirm on the Mac with rekordbox
Do these on one or two tracks before prepping a lot of them.

- [ ] `docker compose up --build` works (see ISSUES-ENCOUNTERED.md)
- [ ] An edited grid imports, including one with a tempo change
- [ ] A moved cue and a deleted cue import. So far only *added* cues are confirmed, and rekordbox
      may keep the old one
- [ ] MP3 grids line up the same in rekordbox and the app; if not, set `MP3_OFFSET_MS`
- [ ] Rating, color and comments import
- [ ] An extended version imports with its grid and cues

## Merge the cue detection work
- [ ] Push the two detection methods from the Windows laptop
- [ ] Add a "Suggest cues" button that runs them on the open track

## Milestone 0: Confirm how rekordbox imports cues
Core import behaviour is confirmed (re-import updates existing tracks and keeps existing cues;
hot cue B "TEST" and its blue colour appeared - see ISSUES-ENCOUNTERED.md / DECISIONS.md).
Remaining checks:

- [ ] Confirm the new hot cue "TEST" sits exactly on a downbeat/bar line (zoom the waveform)
- [ ] Confirm the memory cues (START, TEST) appeared with their labels
- [ ] Confirm the memory cue limit (we only placed 2; test a track that would get 10+)
- [ ] Check whether a memory cue hides a hot cue letter at the same spot on your gear (CDJ test)
- [ ] Set yellow, pink and purple hot cues by hand, export, and copy the RGB values into CUE-SPEC.md

## Milestone 1: XML round trip
The code is built and tested against a synthetic fixture (read/write, beatgrid snapping,
settings, CLI, safety guards, CI). Remaining is validation on the real thing:

- [ ] Run the tool on a real rekordbox XML export and import the output into rekordbox
- [ ] Confirm the test cues (hot A "START" green, hot B "TEST" blue, matching memory cues)
      land on the right beats with the right labels and colours
- [ ] Adjust the reader if real exports differ from the synthetic fixture (extra fields,
      number formatting, multi-TEMPO grids)

**Done when:** test cues import into rekordbox on the right beats. (Overlaps Milestone 0.)

## Milestone 2: Section detection
- [ ] Measure the audio per bar
- [ ] Find and label sections
- [ ] Apply the cue spec, including the memory cue limit
- [ ] Write the report

**Done when:** all 3-5 sample tracks run from start to finish.

## Milestone 3: Tune on real tracks
- [ ] Build `evaluate.py`
- [ ] Mark cues by hand on at least 10 house tracks
- [ ] Adjust the rules and `min_confidence`

**Done when:** the targets in SCOPE.md are met.
