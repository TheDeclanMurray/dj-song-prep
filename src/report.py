"""
Build and format a human-readable report of what the tool did to each track.

The report records, per track, which cues were placed and where (seconds, mm:ss and bar
number), which proposed cues were skipped and why (pad already used, memory cue too close to
an existing one, no beatgrid), and how many existing cues were left untouched. It is written
to a .report.txt file next to the output XML and logged, so a run can be checked by eye
without opening the XML.

This module only formats data it is given; the placement decisions are made in main.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class PlacedCue:
    """
    One decision the tool made about a single proposed cue.

    Attributes:
        label (str): The cue label, e.g. "START" or "TEST".
        padText (str): "hot cue A".."hot cue H" for hot cues, or "memory cue".
        start (float): Position in seconds.
        bar (int): 1-based bar number from the first downbeat.
        colour (tuple[int, int, int] | None): RGB for hot cues, None for memory cues.
        added (bool): True if the cue was placed, False if it was skipped.
        reason (str): Empty when added; otherwise why it was skipped.
    """

    label: str
    padText: str
    start: float
    bar: int
    colour: tuple[int, int, int] | None
    added: bool
    reason: str = ""


@dataclass
class TrackResult:
    """
    The outcome for one track.

    Attributes:
        name (str): Track title.
        artist (str): Track artist.
        bpm (float | None): Tempo from the first marker, or None when there is no grid.
        hasGrid (bool): Whether the track had a beatgrid (gridless tracks are skipped).
        existingCount (int): Count of pre-existing cues left untouched.
        placements (list[PlacedCue]): One entry per proposed cue (added or skipped).
    """

    name: str
    artist: str
    bpm: float | None
    hasGrid: bool
    existingCount: int = 0
    placements: list[PlacedCue] = field(default_factory=list)


@dataclass
class RunReport:
    """
    The whole run: input/output paths and one TrackResult per track.

    Attributes:
        inputPath (str): Source XML path.
        outputPath (str): Written XML path.
        results (list[TrackResult]): Per-track outcomes, in file order.
    """

    inputPath: str
    outputPath: str
    results: list[TrackResult] = field(default_factory=list)


def _formatClock(seconds: float) -> str:
    """
    Format a time in seconds as m:ss.

    Args:
        seconds (float): Position in seconds. Must be >= 0.

    Returns:
        str: The time as "m:ss" (e.g. 93.4 -> "1:33").
    """
    if seconds < 0:
        raise ValueError(f"seconds must be >= 0, got {seconds}")
    minutes = int(seconds // 60)
    wholeSeconds = int(round(seconds - minutes * 60))
    # Rounding can push to 60; roll it over so we never print ":60".
    if wholeSeconds == 60:
        minutes += 1
        wholeSeconds = 0
    return f"{minutes}:{wholeSeconds:02d}"


def formatReport(report: RunReport) -> str:
    """
    Render a RunReport as readable plain text.

    Args:
        report (RunReport): The run to format.

    Returns:
        str: The full report text, ready to print or write to a file.
    """
    lines: list[str] = []

    # --- header and totals ---
    processed = [r for r in report.results if r.hasGrid]
    skipped = [r for r in report.results if not r.hasGrid]
    totalAdded = sum(1 for r in processed for p in r.placements if p.added)
    totalSkippedCues = sum(1 for r in processed for p in r.placements if not p.added)

    lines.append("DJ Auto Cues - run report")
    lines.append(f"  input:  {report.inputPath}")
    lines.append(f"  output: {report.outputPath}")
    lines.append("")
    lines.append(
        f"  {len(report.results)} tracks: {len(processed)} with a grid, "
        f"{len(skipped)} skipped (no grid)"
    )
    lines.append(f"  cues added: {totalAdded}, proposed cues skipped: {totalSkippedCues}")
    lines.append("")

    # --- per-track detail for tracks that had a grid ---
    for result in processed:
        bpmText = f"{result.bpm:.2f} BPM" if result.bpm is not None else "unknown BPM"
        lines.append(f"- {result.name} - {result.artist}  ({bpmText})")
        lines.append(f"    {result.existingCount} existing cue(s) kept")

        for placement in result.placements:
            if placement.added:
                # e.g. "+ hot cue B 'TEST'  bar 17  0:33 (33.674s)  rgb(48,90,255)"
                colourText = (
                    f"  rgb{placement.colour}" if placement.colour is not None else ""
                )
                lines.append(
                    f"    + {placement.padText} {placement.label!r}  "
                    f"bar {placement.bar}  {_formatClock(placement.start)} "
                    f"({placement.start:.3f}s){colourText}"
                )
            else:
                # e.g. "- SKIPPED hot cue A 'START': pad A already in use"
                lines.append(
                    f"    - SKIPPED {placement.padText} {placement.label!r}: {placement.reason}"
                )
        lines.append("")

    # --- list skipped (gridless) tracks at the end ---
    if skipped:
        lines.append(f"Skipped (no beatgrid in export) - {len(skipped)} track(s):")
        for result in skipped:
            lines.append(f"    {result.name} - {result.artist}")
        lines.append("")

    return "\n".join(lines)


def writeReport(path: str | Path, report: RunReport) -> None:
    """
    Write a RunReport to a text file.

    Args:
        path (str | Path): Destination file path. Overwritten if it exists.
        report (RunReport): The run to write.

    Returns:
        None

    Raises:
        OSError: If the file cannot be written.
    """
    Path(path).write_text(formatReport(report), encoding="utf-8")
