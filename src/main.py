"""
Command-line entry point.

Milestone 1 scope: prove the XML round trip. This reads a rekordbox collection export,
places a small set of deliberate *test* cues exactly on the beatgrid (hot cue A "START"
and one more, plus matching memory cues), writes a new collection XML with an "Auto Cues"
playlist, and writes a human-readable report of exactly what was placed, where, and what was
skipped and why.

Real section detection and the full cue spec arrive in Milestone 2 (sections.py, cues.py);
this module's cue placement is intentionally a fixed stand-in until then.

Safety (docs/ARCHITECTURE.md):
  - the source XML is only read,
  - the tool refuses to use the same path for input and output,
  - a track exported without its beatgrid is skipped and reported, never given a guessed grid.

Run:  python -m src.main <input.xml> <output.xml> [--settings settings.toml]
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import beatgrid
from .config import Settings, loadSettings
from .models import Cue, Track
from .rekordbox_xml import readCollection, writeCollection
from .report import PlacedCue, RunReport, TrackResult, writeReport

# Where run logs go. A CLI that edits a DJ's library should leave a trace of what it did.
LOG_DIR = Path("logs")
LOG_FILE = LOG_DIR / "dj-auto-cues.log"

# Default settings file, relative to the working directory.
DEFAULT_SETTINGS_PATH = "settings.toml"

# Suffix for the report written next to the output XML
# (library-cued.xml -> library-cued.xml.report.txt).
REPORT_SUFFIX = ".report.txt"

# --- Milestone 1 test-cue placement constants ---
# A green hot cue A at the first downbeat, and a blue hot cue B a fixed number of bars later,
# are enough to confirm beat alignment, labels and hot-cue colours after import.
TEST_START_LABEL = "START"
TEST_SECOND_LABEL = "TEST"
TEST_START_COLOUR = (40, 226, 20)  # green, from CUE-SPEC.md
TEST_SECOND_COLOUR = (48, 90, 255)  # blue, from CUE-SPEC.md
HOT_CUE_NUM_A = 0
HOT_CUE_NUM_B = 1
TEST_SECOND_CUE_BARS = 16  # place the second test cue this many bars after the first

# How close an existing memory cue has to be for a proposed one to be treated as a duplicate.
# Half a second is comfortably under one beat at house tempos.
NEAR_MEMORY_SECONDS = 0.5

# Hot-cue pad letters by Num, for readable labels and reports.
HOT_CUE_LETTERS = "ABCDEFGH"

# Exit codes.
EXIT_OK = 0
EXIT_USAGE = 2


def setupLogging() -> None:
    """
    Configure logging to both the console and logs/dj-auto-cues.log.

    Creates the logs directory if needed. Called once at start of a run.

    Returns:
        None
    """
    LOG_DIR.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


def padTextFor(cue: Cue) -> str:
    """
    Human-readable name for a cue's slot, e.g. "hot cue B" or "memory cue".

    Args:
        cue (Cue): The cue to describe.

    Returns:
        str: "hot cue <letter>" for hot cues, "memory cue" for memory cues.
    """
    if cue.isHotCue:
        return f"hot cue {HOT_CUE_LETTERS[cue.num]}"
    return "memory cue"


def buildTestCues(track: Track, settings: Settings) -> list[Cue]:
    """
    Build the Milestone 1 test cues for one track, snapped onto its beatgrid.

    Places hot cue A ("START", green) on the first downbeat and hot cue B ("TEST", blue)
    a fixed number of bars later, plus matching memory cues when `match_hot_cues` is on.
    This is a stand-in for real section detection; it exists to verify the round trip.

    Args:
        track (Track): A track that has a beatgrid (caller must check `hasBeatgrid`).
        settings (Settings): Loaded settings; `matchHotCues` controls the memory cues.

    Returns:
        list[Cue]: The test cues (hot cues first, then any memory cues).

    Raises:
        ValueError: If the track has no beatgrid.
    """
    if not track.hasBeatgrid:
        raise ValueError(f"track {track.trackId!r} has no beatgrid; cannot place cues")

    # First downbeat of the song -> hot cue A.
    startTime = beatgrid.firstDownbeat(track.tempoMarkers)

    # Second test cue: a fixed number of bars after the first, then snapped back onto the
    # grid so it lands exactly on a downbeat regardless of float drift.
    firstMarker = track.tempoMarkers[0]
    beatsPerBar = beatgrid.parseBeatsPerBar(firstMarker.metro)
    barSeconds = beatgrid.beatIntervalSeconds(firstMarker.bpm) * beatsPerBar
    secondTime = beatgrid.snapToNearestDownbeat(
        startTime + TEST_SECOND_CUE_BARS * barSeconds, track.tempoMarkers
    )

    # Hot cues carry a colour; memory cues (added below) do not.
    hotCues = [
        Cue(
            name=TEST_START_LABEL,
            start=startTime,
            num=HOT_CUE_NUM_A,
            red=TEST_START_COLOUR[0],
            green=TEST_START_COLOUR[1],
            blue=TEST_START_COLOUR[2],
        ),
        Cue(
            name=TEST_SECOND_LABEL,
            start=secondTime,
            num=HOT_CUE_NUM_B,
            red=TEST_SECOND_COLOUR[0],
            green=TEST_SECOND_COLOUR[1],
            blue=TEST_SECOND_COLOUR[2],
        ),
    ]

    # Memory cues mirror the hot-cue spots so rekordbox's bar/beat countdown works
    # (CUE-SPEC.md). They are colourless and use the same labels.
    memoryCues: list[Cue] = []
    if settings.matchHotCues:
        memoryCues = [
            Cue(name=TEST_START_LABEL, start=startTime, num=-1),
            Cue(name=TEST_SECOND_LABEL, start=secondTime, num=-1),
        ]

    return hotCues + memoryCues


def decidePlacements(
    existing: list[Cue], proposed: list[Cue], overwrite: bool
) -> list[tuple[Cue, bool, str]]:
    """
    Decide, for each proposed cue, whether it is placed or skipped, and why.

    Without overwrite, a proposed hot cue is skipped if its pad is already used, and a
    proposed memory cue is skipped if an existing memory cue sits within NEAR_MEMORY_SECONDS.
    With overwrite, every proposed cue is placed. This never mutates its inputs.

    Args:
        existing (list[Cue]): Cues already on the track.
        proposed (list[Cue]): Cues the tool wants to add.
        overwrite (bool): If True, place all proposed cues regardless of existing ones.

    Returns:
        list[tuple[Cue, bool, str]]: One (cue, added, reason) per proposed cue, in order.
            `reason` is empty when the cue was added.
    """
    # Overwrite mode: everything proposed is placed.
    if overwrite:
        return [(cue, True, "") for cue in proposed]

    # Pads already occupied by an existing hot cue.
    usedPads = {cue.num for cue in existing if cue.isHotCue}
    # Existing memory-cue positions, grown as we accept new ones so proposed memory cues do
    # not stack on each other either.
    memoryStarts = [cue.start for cue in existing if cue.isMemoryCue]

    decisions: list[tuple[Cue, bool, str]] = []
    for cue in proposed:
        if cue.isHotCue:
            if cue.num in usedPads:
                letter = HOT_CUE_LETTERS[cue.num]
                decisions.append((cue, False, f"pad {letter} already in use"))
            else:
                usedPads.add(cue.num)
                decisions.append((cue, True, ""))
        elif cue.isMemoryCue:
            tooClose = any(abs(cue.start - s) <= NEAR_MEMORY_SECONDS for s in memoryStarts)
            if tooClose:
                decisions.append(
                    (cue, False, f"a memory cue is already within {NEAR_MEMORY_SECONDS}s")
                )
            else:
                memoryStarts.append(cue.start)
                decisions.append((cue, True, ""))
        else:
            # Should not happen for our proposed cues, but fail loudly rather than silently.
            decisions.append((cue, False, f"unrecognised cue Num {cue.num}"))

    return decisions


def processTrack(track: Track, settings: Settings) -> TrackResult:
    """
    Apply the Milestone 1 test cues to one track and return a result record.

    Mutates the track's `cues` to the final set. A gridless track is left untouched and
    reported as skipped.

    Args:
        track (Track): The track to process.
        settings (Settings): Loaded settings.

    Returns:
        TrackResult: What happened to this track, for the report.
    """
    # Gridless tracks cannot be cued; record and leave them alone.
    if not track.hasBeatgrid:
        return TrackResult(
            name=track.name, artist=track.artist, bpm=None, hasGrid=False,
            existingCount=len(track.cues),
        )

    existing = list(track.cues)
    proposed = buildTestCues(track, settings)
    decisions = decidePlacements(existing, proposed, settings.overwriteExisting)

    # Build the final cue list. In overwrite mode the proposed set replaces everything.
    if settings.overwriteExisting:
        track.cues = [cue for cue, added, _ in decisions if added]
    else:
        track.cues = existing + [cue for cue, added, _ in decisions if added]

    # Turn each decision into a report row with a bar number and slot description.
    placements = [
        PlacedCue(
            label=cue.name,
            padText=padTextFor(cue),
            start=cue.start,
            bar=beatgrid.barNumberAt(cue.start, track.tempoMarkers),
            colour=(cue.red, cue.green, cue.blue) if cue.red is not None else None,
            added=added,
            reason=reason,
        )
        for cue, added, reason in decisions
    ]

    return TrackResult(
        name=track.name,
        artist=track.artist,
        bpm=track.tempoMarkers[0].bpm,
        hasGrid=True,
        existingCount=len(existing),
        placements=placements,
    )


def run(inputPath: str, outputPath: str, settingsPath: str) -> int:
    """
    Execute one round-trip run: read a collection, add test cues, write a new collection
    and a report.

    Args:
        inputPath (str): Path to the rekordbox collection XML to read. Must exist.
        outputPath (str): Path to write the new collection XML. Must differ from inputPath.
        settingsPath (str): Path to settings.toml.

    Returns:
        int: Process exit code (EXIT_OK on success).

    Raises:
        ValueError: If input and output resolve to the same file.
        FileNotFoundError: If the input XML or settings file is missing.
    """
    inFile = Path(inputPath).resolve()
    outFile = Path(outputPath).resolve()

    # Safety: never write back over the source export. Refuse loudly rather than risk it.
    if inFile == outFile:
        raise ValueError(
            "input and output must be different files; refusing to overwrite the source"
        )

    logging.info("reading settings from %s", settingsPath)
    settings = loadSettings(settingsPath)

    logging.info("reading collection from %s", inFile)
    tracks = readCollection(inFile)
    logging.info("read %d track(s)", len(tracks))

    # Process every track, collecting a result record for the report as we go.
    report = RunReport(inputPath=str(inFile), outputPath=str(outFile))
    for track in tracks:
        result = processTrack(track, settings)
        report.results.append(result)

        if not result.hasGrid:
            logging.warning("skipped %r by %r: no beatgrid", result.name, result.artist)
            continue

        # Log each placed/skipped cue so the detail is in the log file too.
        for placement in result.placements:
            if placement.added:
                logging.info(
                    "  + %s %r on %r at bar %d (%.3fs)",
                    placement.padText, placement.label, result.name,
                    placement.bar, placement.start,
                )
            else:
                logging.info(
                    "  - skipped %s %r on %r: %s",
                    placement.padText, placement.label, result.name, placement.reason,
                )

    logging.info("writing collection to %s", outFile)
    writeCollection(outFile, tracks)

    # Write the report next to the output XML, and echo its summary to the log.
    reportPath = outFile.with_suffix(outFile.suffix + REPORT_SUFFIX)
    writeReport(reportPath, report)
    logging.info("wrote report to %s", reportPath)

    processed = sum(1 for r in report.results if r.hasGrid)
    skipped = len(report.results) - processed
    added = sum(1 for r in report.results for p in r.placements if p.added)
    logging.info(
        "done: %d processed, %d skipped (no grid), %d cues added, %d total track(s)",
        processed, skipped, added, len(tracks),
    )
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    """
    Parse command-line arguments and run.

    Args:
        argv (list[str] | None): Arguments excluding the program name. Defaults to
            sys.argv[1:] when None.

    Returns:
        int: Process exit code.
    """
    parser = argparse.ArgumentParser(
        prog="dj-auto-cues",
        description="Add labeled test cues to a rekordbox XML export (Milestone 1).",
    )
    parser.add_argument("input", help="rekordbox collection XML to read (never modified)")
    parser.add_argument("output", help="path to write the new collection XML")
    parser.add_argument(
        "--settings",
        default=DEFAULT_SETTINGS_PATH,
        help=f"settings file (default: {DEFAULT_SETTINGS_PATH})",
    )
    args = parser.parse_args(argv)

    setupLogging()

    # Convert the known, expected failures into a clean error message and usage exit code
    # rather than a traceback; anything unexpected is left to surface loudly.
    try:
        return run(args.input, args.output, args.settings)
    except (ValueError, FileNotFoundError) as error:
        logging.error("%s", error)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
