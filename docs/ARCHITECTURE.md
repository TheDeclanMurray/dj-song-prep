> Snapshot of the current stack, data flow and hosting decisions. Update in place when the
> architecture changes; this is not a history.

# Architecture

## Summary
Two local tools that share the same XML and beatgrid code. Both take a rekordbox XML export and write a new XML for rekordbox to import. No cloud or database.

- **Command-line tool** (`src/main.py`): places cues on many tracks automatically.
- **Web app** (`src/web/`): a page on this computer for checking and editing one track at a time. Runs in Docker.

They connect through files: save the command-line tool's output XML in `data/` and open it in the web app to see and adjust its cues.

## Data flow

```
rekordbox (analyze, check grids)
   |  File > Export Collection in xml format
   v
library.xml + audio files
   |
   v
1. Read tracks, beatgrid and existing cues
2. Measure the audio, bar by bar
3. Find the sections
4. Turn sections into cues (CUE-SPEC.md)
5. Write the new XML and a report
   |
   v
library-cued.xml  ->  import in rekordbox
```

## Stack

| Need | Choice | Why |
|---|---|---|
| Language | Python 3.13+ | Best audio libraries. The current `librosa` (1.1.0) requires 3.13 or newer. |
| Audio analysis | `librosa`, `numpy` | Standard tools for energy and onset features |
| XML | `xml.etree.ElementTree` (built in) | The format is small, so no extra library is needed |
| Settings | TOML | Easy to edit by hand, supports comments |
| Tests and linting | `pytest`, `ruff` | Common and fast |
| Isolation | `venv` | Never install into system Python |
| Web app | `FastAPI`, plain JavaScript modules, Web Audio | No build step, and exact timing for playback and metronome |
| Decoding audio | `ffmpeg` | Reads every format rekordbox does. Browsers can't play AIFF or ALAC reliably, so the app plays a WAV copy. |
| Running the web app | Docker Compose | One command on Mac or Windows, with ffmpeg included |

M4A/AAC files may need `ffmpeg` installed. Confirm this once the file types in the library are known.

**Docker and file paths:** the XML holds paths from the DJ's computer, but the container sees mounted folders. `src/web/paths.py` converts between them using `.env`, and refuses anything outside those folders. The music folder is mounted read-only.

**No cloud or infrastructure code:** nothing is deployed.

## Modules

| File | Job |
|---|---|
| `src/main.py` | Command line entry point |
| `src/models.py` | Shared dataclasses (`Track`, `TempoMarker`, `Cue`) passed between stages |
| `src/config.py` | Load and check `settings.toml` |
| `src/rekordbox_xml.py` | Read and write the XML |
| `src/beatgrid.py` | Turn the grid into beat, downbeat and phrase times |
| `src/features.py` | Measure the audio per bar |
| `src/sections.py` | Find the intro, breakdowns, builds, drops and outro |
| `src/cues.py` | Apply CUE-SPEC.md to the sections |
| `src/report.py` | Write the results per track |
| `src/evaluate.py` | Compare the output with hand-marked cues |

| `src/audio_decode.py` | Read audio through ffmpeg |
| `src/waveform.py` | Three-band waveform for the page |
| `src/grid_fit.py` | Measure tempo, beat position and grid drift |
| `src/extend.py` | Build extended versions: audio, grid and cues |
| `src/web/app.py` | Web server and API |
| `src/web/state.py` | The editable part of a track, and its validation |
| `src/web/library.py` | An export with saved edits on top; writes the import file |
| `src/web/new_tracks.py` | Add extended versions and dropped songs |
| `src/web/audio_cache.py` | Decoded audio and measurements kept on disk |
| `src/web/paths.py` | rekordbox paths to mounted folders and back |
| `src/web/static/` | The page. `grid.js` and `cues.js` hold the rules, `player.js` sound, `waveview.js` drawing, `session.js` undo and saving, `panels.js` the tool tabs, `app.js` the rest |

`grid.js` follows the same grid rule as `beatgrid.py` (each marker's `Inizio` starts a bar). Change them together.

## Web app data

| Path | Contents |
|---|---|
| `data/*.xml` | rekordbox exports. Never changed by the app, except when you load a file with the same name. |
| `data/edits/` | One JSON file per edited track, named from its audio location, so edits carry over to a new export |
| `data/export/rekordbox-import.xml` | What rekordbox imports: only changed and new tracks |
| `data/cache/` | Safe to delete |
| `EXTENDED_DIR` | Extended versions, as 16-bit AIFF |

Each edit remembers what rekordbox had when it was made. If a newer export matches the edit, it has been imported and is done. If the export changed some other way, the track is marked "Check" and isn't exported until you choose a version.

Genre rules live only in `sections.py`, so pop and hip-hop can be added later without touching the rest.

## rekordbox XML fields used

| Field | Use |
|---|---|
| `TRACK Location` | Path to the audio, as an encoded `file://localhost/` URL |
| `TEMPO Inizio, Bpm, Metro, Battito` | Grid start in seconds, BPM, time signature, beat within the bar. More than one means the tempo changes. |
| `POSITION_MARK Name` | Cue label |
| `POSITION_MARK Type` | `0` for a cue |
| `POSITION_MARK Start` | Position in seconds |
| `POSITION_MARK Num` | `0` to `7` for hot cues A-H, `-1` for a memory cue |
| `POSITION_MARK Red, Green, Blue` | Hot cue color |

If `TEMPO` is missing, the beatgrid was left out of the export. Stop with a clear message and don't estimate a grid.

The output holds only the processed tracks, plus a playlist called `Auto Cues` so they are easy to find and import.

## Finding sections (first approach)
1. For each bar, measure bass energy, high-frequency energy and how busy the drums are. Scale each to the track's own range.
2. Mark bars as **full** (kick and bass present) or **stripped**.
3. Join bars into sections, ignore very short changes, and snap to phrases.
4. Label them:
   - The stripped or partial opening is the **intro**
   - A later stripped stretch of 8+ bars is a **breakdown**
   - Rising highs or drum activity at the end of a breakdown is the **build**
   - The full section right after it is the **drop**
   - The final stretch that thins out and doesn't recover is the **outro**
5. Give each cue a confidence score based on how sharp the change is and how closely it fits a phrase.

These are simple rules on purpose, so a wrong cue can be traced and fixed. Consider machine learning only if they can't reach the target in SCOPE.md.

## Safety
- The source XML is only read. Output goes to a new file, and the tool refuses to use the same path for both.
- Audio files are only read. The only audio the app deletes is an extended version it made, when you remove it.
- The web app only answers requests from this computer.
- `master.db` is never opened.
- One bad track is logged and reported, and the rest continue. The run ends with a failure count.

## Risks

| Risk | Plan |
|---|---|
| Import may handle existing cues differently than expected. Reports conflict on whether old memory cues are replaced or kept. | Test first, in milestone 0 |
| A wrong beatgrid gives wrong cues | Check grids before exporting |
| Phrases may not count from bar 1, such as after a pickup | Choose the phrase start that best fits the audio changes |
| Encoding differences can shift MP3 positions slightly | Compare a few MP3s in rekordbox and the app before editing MP3 grids. Set `MP3_OFFSET_MS` in `.env` if they differ. |
| Subtle or minimal house has weak contrast | Leave the slot empty and report it |

## Testing
- **Unit:** grid math, snapping, cue rules and XML reading and writing
- **Integration:** short generated audio with known sections, so no copyrighted music is in the repo
- **Web app:** real requests and real ffmpeg on generated audio; the page's rules with Node's test runner
- **Real tracks:** `evaluate.py` against hand-marked cues, run locally only

## CI
GitHub Actions runs `ruff`, `pytest` and the JavaScript tests on every push and pull request. Add it with the first code. There is no deploy step.
