# DJ Auto Cues

Adds labeled hot cues and memory cues to house tracks for rekordbox.

rekordbox sets the BPM and beatgrid. This tool reads that grid and the audio, finds the breakdowns, builds, drops and outro, and writes a new XML file to import back into rekordbox. It never edits your audio files or rekordbox's database.

**Status:** Milestone 1 (XML round trip) built and tested against a synthetic fixture; awaiting
validation on a real rekordbox export.

## How it will be used

1. Import and analyze tracks in rekordbox, then check the beatgrids.
2. Export the collection: **File > Export Collection in xml format**, with beatgrid information included.
3. Run the tool on that XML.
4. In rekordbox, open the new XML and import the processed tracks.
5. Check the cues by ear and set hot cue G by hand.

Back up your rekordbox library before importing.

## Install and run

Needs Python 3.11+ (3.13 recommended; see docs/ARCHITECTURE.md). Milestone 1 uses only the
standard library — the only installs are the test/lint tools.

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate       macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt

# Run on a rekordbox XML export (the input is never modified):
python -m src.main path/to/library.xml path/to/library-cued.xml

# Tests and lint:
pytest -q
ruff check .
```

**Current status (Milestone 1):** the tool places deliberate *test* cues on the grid to verify
the rekordbox round trip — it does not detect sections yet (that is Milestone 2). Back up your
rekordbox library before importing the output.

## Docs

| File | What it covers |
|---|---|
| [docs/SCOPE.md](docs/SCOPE.md) | What the project does and doesn't do |
| [docs/CUE-SPEC.md](docs/CUE-SPEC.md) | Cue layout, labels, colors and settings |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Stack, data flow and detection approach |
| [docs/TODO.md](docs/TODO.md) | Work left, by milestone |
| [docs/DECISIONS.md](docs/DECISIONS.md) | What was decided and why |
| [docs/ISSUES-ENCOUNTERED.md](docs/ISSUES-ENCOUNTERED.md) | Problems hit and how they were solved |
| [docs/GIT.md](docs/GIT.md) | Branching setup |
