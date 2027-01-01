# DJ Song Prep

Tools for preparing tracks for rekordbox on your own computer. Nothing is uploaded, and your audio files and rekordbox's database are never changed.

- **Web app:** see and play a track, place memory and hot cues, fix its beatgrid, tag it, and make an extended version.
- **Auto cues (command line):** places labeled cues on many tracks at once.

## Web app

Needs [Docker Desktop](https://www.docker.com/products/docker-desktop/). Run it on the computer that has rekordbox.

1. Copy `.env.example` to `.env` and set `MUSIC_DIR` and `EXTENDED_DIR`.
2. Run `docker compose up --build -d`, then open http://localhost:8000.
3. In rekordbox, choose **File > Export Collection in xml format** and drop that file on the page.
4. Pick a track and edit it. Changes save on their own.
5. Press **Export for rekordbox**. It writes `data/export/rekordbox-import.xml`.
6. In rekordbox's settings, set that file as the Imported Library (once). Then open **rekordbox xml** in the left tree, select the tracks, right-click and choose **Import to Collection**.

Back up your rekordbox library before the first import.

| Key | Does |
|---|---|
| Space | Play or pause |
| Left / Right | Move 1 bar, or 8 with Shift |
| Up / Down | Previous or next cue |
| M | Add a memory cue |
| 1-8 | Jump to hot cue A-H, or set it if empty |
| C | Metronome |
| D, T | Put beat 1 here, tap tempo (Beatgrid tab) |
| Cmd/Ctrl+Z | Undo, or redo with Shift |

Scroll on the large waveform to zoom, and drag it to move. To review the command-line tool's cues, save its output XML in `data/` and pick it at the top left.

## Auto cues (command line)

### How it will be used

1. Import and analyze tracks in rekordbox, then check the beatgrids.
2. Export the collection: **File > Export Collection in xml format**, with beatgrid information included.
3. Run the tool on that XML.
4. In rekordbox, open the new XML and import the processed tracks.
5. Check the cues by ear and set hot cue G by hand.

Back up your rekordbox library before importing.

### Install and run

Needs Python 3.11+ (3.13 recommended; see docs/ARCHITECTURE.md). This tool uses only the
standard library. The installs below are for the web app's code and the tests, which also need `ffmpeg`.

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
