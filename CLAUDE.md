# DJ Auto Cues

## Overview
Local Python command-line tool that adds labeled hot cues and memory cues to house tracks. Input is a rekordbox XML export plus the audio files it points to. Output is a new XML to import into rekordbox. Runs on the user's own computer; nothing is deployed.

Read `docs/CUE-SPEC.md` before changing anything about cue placement, labels or colors.

## File & Folder Structure
Milestone 1 (XML round trip) is built. In place so far:

- `src/` - application code, one job per module (listed in `docs/ARCHITECTURE.md`). Present:
  `models.py` (shared dataclasses), `config.py` (settings loader), `beatgrid.py` (grid math +
  bar numbering), `rekordbox_xml.py` (XML read/write), `report.py` (per-track run report),
  `main.py` (CLI). Not yet written: `features.py`, `sections.py`, `cues.py`, `evaluate.py`
  (Milestone 2+). The CLI writes a `<output>.report.txt` next to the output XML listing every
  cue placed/skipped per track (slot, bar, time, colour) and all gridless tracks.
- `src/tests/` - `unit/` and `integration/` tests, plus `fixtures/sample_collection.xml` (a
  synthetic rekordbox export used by tests; no audio, no real library)
- `settings.toml` - user-adjustable settings (committed; no secrets)
- `pyproject.toml` - pytest + ruff config only
- `requirements.txt` - dev tooling (pytest, ruff); no runtime deps yet (M1 is stdlib-only)
- `.github/workflows/ci.yml` - runs ruff + pytest on push and PR
- `data/` - XML exports, output, hand-marked cues, audio (gitignored)
- `docs/` - scope, spec, architecture, logs
- `logs/` - run logs (gitignored)

## Component Connections
rekordbox XML -> beatgrid -> audio features per bar -> sections -> cues -> new XML + report. Details in `docs/ARCHITECTURE.md`.

## Test Files
Run from the repo root with the venv's Python (`.venv/Scripts/python.exe -m pytest` on Windows).
`pyproject.toml` puts the repo root on `sys.path`, so tests import modules as `src.<module>`.
- UnitTests: `src/tests/unit/` - run with: `pytest src/tests/unit`
- IntegrationTests: `src/tests/integration/` - run with: `pytest src/tests/integration`
- Lint: `ruff check .`

## Progress
- [x] Scope, cue layout and architecture written
- [~] Milestone 0: core import behaviour confirmed on rekordbox 7.3.0 - re-import updates tracks
  already in the collection with new cues and keeps existing cues. Remaining: memory-cue limit,
  CDJ behaviour, yellow/pink/purple RGB values, and the Battito!=1 question (see TODO.md).
- [x] Milestone 1: XML round trip - proven end to end. Built + tested (47 tests, lint clean),
  validated against a real 7.3.0 export (169 tracks: 147 cued, 22 gridless skipped, all placed
  cues on-grid, existing cues preserved, UTF-8 intact), and the output imported into rekordbox
  with the new cues appearing on existing tracks. CLI also writes a per-track `.report.txt`.
- [ ] Milestone 2: section detection
- [ ] Milestone 3: tune on real tracks

## Key Constants & Config
Settings and defaults are listed in `docs/CUE-SPEC.md`. No environment variables or secrets.

## Known Issues & Decisions
- Never write to rekordbox's `master.db`, the source XML or the audio files.
- Never guess a cue. If a section isn't found with enough confidence, leave it empty and report it.
- Never change or delete a cue that already exists, unless the user turns on overwrite.
- Memory cues have labels only, no colors. rekordbox's XML doesn't carry memory cue colors.
- Hot cue G is always set by hand.
- Never commit audio files or a real library export.
