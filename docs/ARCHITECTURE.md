> Snapshot of the current stack, data flow and hosting decisions. Update in place when the
> architecture changes; this is not a history.

# Architecture

## Summary
A local Python command-line tool. rekordbox XML goes in, a new XML comes out, and rekordbox imports it. No server, cloud or database.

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

M4A/AAC files may need `ffmpeg` installed. Confirm this once the file types in the library are known.

**No Docker:** the tool needs the audio paths stored in the XML, which a container would have to remap. It also only runs on one computer.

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
- Audio files are only read.
- `master.db` is never opened.
- One bad track is logged and reported, and the rest continue. The run ends with a failure count.

## Risks

| Risk | Plan |
|---|---|
| Import may handle existing cues differently than expected. Reports conflict on whether old memory cues are replaced or kept. | Test first, in milestone 0 |
| A wrong beatgrid gives wrong cues | Check grids before exporting |
| Phrases may not count from bar 1, such as after a pickup | Choose the phrase start that best fits the audio changes |
| Encoding differences can shift MP3 positions slightly | Compare a few MP3s in rekordbox and add an offset only if needed |
| Subtle or minimal house has weak contrast | Leave the slot empty and report it |

## Testing
- **Unit:** grid math, snapping, cue rules and XML reading and writing
- **Integration:** short generated audio with known sections, so no copyrighted music is in the repo
- **Real tracks:** `evaluate.py` against hand-marked cues, run locally only

## CI
GitHub Actions runs `ruff` and `pytest` on every push and pull request. Add it with the first code. There is no deploy step.
