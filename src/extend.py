"""
Build an extended edit: loop a few bars before and after a song to make it easier to mix.

The new audio is [intro loop x N] + [the song] + [outro loop x N], written as a new file. The
beatgrid and cues are recalculated to match. The original file is only read.

Joins are crossfaded just *before* each bar line, so the kick on the bar line keeps its punch.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from .beatgrid import beatIntervalSeconds
from .models import Cue, TempoMarker

# Length of the crossfade at each join. Long enough to avoid a click, too short to hear.
CROSSFADE_SECONDS = 0.01

# Most repeats allowed per loop, so a typo can't fill the disk.
MAX_REPEATS = 32

# Two grid markers this close in tempo and phase describe the same grid.
SAME_BPM = 0.005
SAME_PHASE_SECONDS = 0.002

# Labels for the cues added at the new mix points.
MIX_IN_LABEL = "MIX IN"
MIX_OUT_LABEL = "MIX OUT"
MEMORY_NUM = -1

INT16_MAX = 32767


@dataclass
class Loop:
    """
    A stretch of the song to repeat.

    Attributes:
        start (float): Start in seconds, on a bar line.
        end (float): End in seconds, on a bar line. Must be after `start`.
        repeats (int): Times to play it, 0 to MAX_REPEATS. 0 leaves the loop out.
    """

    start: float
    end: float
    repeats: int

    @property
    def length(self) -> float:
        """
        Total length of all repeats.

        Returns:
            float: Seconds.
        """
        return (self.end - self.start) * self.repeats


@dataclass
class ExtendPlan:
    """
    Everything needed to build one extended edit.

    Attributes:
        intro (Loop): Bars looped before the song.
        outro (Loop): Bars looped after the song.
        songStart (float): Where the song itself begins, in seconds.
        songEnd (float): Where the song itself ends, in seconds.
    """

    intro: Loop
    outro: Loop
    songStart: float
    songEnd: float


def validatePlan(plan: ExtendPlan, duration: float) -> None:
    """
    Check a plan before any audio is rendered.

    Args:
        plan (ExtendPlan): The plan to check.
        duration (float): Length of the source song in seconds.

    Returns:
        None

    Raises:
        ValueError: With a readable reason, if the plan can't be built.
    """
    for name, loop in (("intro", plan.intro), ("outro", plan.outro)):
        if not 0 <= loop.repeats <= MAX_REPEATS:
            raise ValueError(f"{name} repeats must be 0-{MAX_REPEATS}, got {loop.repeats}")
        if loop.repeats and not 0 <= loop.start < loop.end <= duration:
            raise ValueError(f"the {name} loop must sit inside the song")
    if plan.intro.repeats + plan.outro.repeats == 0:
        raise ValueError("nothing to extend: both loops have 0 repeats")
    if not 0 <= plan.songStart < plan.songEnd <= duration:
        raise ValueError("the song start must come before the song end, inside the song")


def _clips(plan: ExtendPlan) -> list[tuple[float, float]]:
    """
    List the source stretches to play, in order.

    Args:
        plan (ExtendPlan): A valid plan.

    Returns:
        list[tuple[float, float]]: (start, end) pairs in seconds.
    """
    return [
        *[(plan.intro.start, plan.intro.end)] * plan.intro.repeats,
        (plan.songStart, plan.songEnd),
        *[(plan.outro.start, plan.outro.end)] * plan.outro.repeats,
    ]


def renderExtended(samples: np.ndarray, sampleRate: int, plan: ExtendPlan) -> np.ndarray:
    """
    Build the extended audio.

    Args:
        samples (np.ndarray): Source audio, shape (frames, channels).
        sampleRate (int): Sample rate in Hz. Must be > 0.
        plan (ExtendPlan): What to loop and how often.

    Returns:
        np.ndarray: The new audio, same channels and sample rate.

    Raises:
        ValueError: If the plan doesn't fit the audio.
    """
    validatePlan(plan, len(samples) / sampleRate)
    clips = _clips(plan)

    # Work out every join from exact times, so rounding never builds up across loops.
    joins = np.concatenate([[0.0], np.cumsum([end - start for start, end in clips])])
    edges = np.round(joins * sampleRate).astype(np.int64)
    output = np.zeros((edges[-1], samples.shape[1]), dtype=np.float32)
    fade = int(CROSSFADE_SECONDS * sampleRate)
    ramp = np.linspace(0, 1, fade, endpoint=False, dtype=np.float32)[:, None]

    for index, (start, _) in enumerate(clips):
        sourceStart = round(start * sampleRate)
        outStart, outEnd = edges[index], edges[index + 1]
        # Rounding can ask for one frame past the end of the source, so copy what exists.
        body = samples[sourceStart : sourceStart + (outEnd - outStart)]
        output[outStart : outStart + len(body)] = body
        if index == 0:
            continue

        # Blend in the audio that leads up to this clip over the end of the previous one.
        # Near the very start of the song there is less lead-up, so pad it with silence.
        leadUp = samples[max(0, sourceStart - fade) : sourceStart]
        leadUp = np.pad(leadUp, ((fade - len(leadUp), 0), (0, 0)))
        tail = output[outStart - fade : outStart]
        output[outStart - fade : outStart] = tail * (1 - ramp) + leadUp * ramp
    return output


def _markersWithin(
    tempoMarkers: list[TempoMarker], start: float, end: float, shift: float
) -> list[TempoMarker]:
    """
    The grid for one stretch of the source, moved to its place in the new file.

    Args:
        tempoMarkers (list[TempoMarker]): Source grid, in time order. Must be non-empty.
        start (float): Start of the stretch in seconds.
        end (float): End of the stretch in seconds.
        shift (float): Seconds to add to move source times to output times.

    Returns:
        list[TempoMarker]: Markers covering the stretch, the first at or just after its start.
    """
    # The marker already running when the stretch begins, moved up to its first bar line.
    running = tempoMarkers[0]
    for marker in tempoMarkers:
        if marker.inizio <= start + SAME_PHASE_SECONDS:
            running = marker
    bar = beatIntervalSeconds(running.bpm) * int(running.metro.split("/")[0])
    barsIn = np.ceil((start - running.inizio - SAME_PHASE_SECONDS) / bar)
    firstBar = running.inizio + barsIn * bar

    later = [
        marker for marker in tempoMarkers
        if start + SAME_PHASE_SECONDS < marker.inizio < end and marker is not running
    ]
    kept = [replace(running, inizio=max(0.0, float(firstBar) + shift))]
    # A tempo change before the first bar line replaces it outright.
    if later and later[0].inizio <= firstBar:
        kept = []
    return kept + [replace(marker, inizio=marker.inizio + shift) for marker in later]


def _continuesGrid(previous: TempoMarker, marker: TempoMarker) -> bool:
    """
    Whether a marker adds nothing because the previous one already describes it.

    Args:
        previous (TempoMarker): The marker before it.
        marker (TempoMarker): The marker to test.

    Returns:
        bool: True when tempo and bar position both carry on unchanged.
    """
    if abs(previous.bpm - marker.bpm) > SAME_BPM or previous.metro != marker.metro:
        return False
    bar = beatIntervalSeconds(previous.bpm) * int(previous.metro.split("/")[0])
    off = (marker.inizio - previous.inizio) % bar
    return min(off, bar - off) <= SAME_PHASE_SECONDS


def extendGrid(tempoMarkers: list[TempoMarker], plan: ExtendPlan) -> list[TempoMarker]:
    """
    Work out the beatgrid of the extended file.

    Args:
        tempoMarkers (list[TempoMarker]): The source grid. Must be non-empty.
        plan (ExtendPlan): A valid plan.

    Returns:
        list[TempoMarker]: The new grid, without redundant markers.

    Raises:
        ValueError: If `tempoMarkers` is empty.
    """
    if not tempoMarkers:
        raise ValueError("the track needs a beatgrid before it can be extended")

    grid: list[TempoMarker] = []
    position = 0.0
    for start, end in _clips(plan):
        for marker in _markersWithin(tempoMarkers, start, end, position - start):
            if not grid or not _continuesGrid(grid[-1], marker):
                grid.append(marker)
        position += end - start
    return grid


def extendCues(cues: list[Cue], plan: ExtendPlan) -> list[Cue]:
    """
    Move a song's cues to their new places and mark the new mix points.

    Args:
        cues (list[Cue]): The song's cues.
        plan (ExtendPlan): A valid plan.

    Returns:
        list[Cue]: Cues inside the kept part of the song, moved, plus memory cues where the
            added intro and outro begin. Cues in parts that were cut are left out.
    """
    shift = plan.intro.length - plan.songStart
    moved = [
        replace(cue, start=cue.start + shift) for cue in cues
        if plan.songStart - SAME_PHASE_SECONDS <= cue.start < plan.songEnd
    ]
    if plan.intro.repeats:
        moved.append(Cue(name=MIX_IN_LABEL, start=0.0, num=MEMORY_NUM))
    if plan.outro.repeats:
        moved.append(Cue(name=MIX_OUT_LABEL, start=plan.songEnd + shift, num=MEMORY_NUM))
    return sorted(moved, key=lambda cue: cue.start)


def writeAiff(
    path: Path, samples: np.ndarray, sampleRate: int, tags: dict[str, str]
) -> None:
    """
    Write audio as a 16-bit AIFF with tags, which rekordbox and CDJs both play.

    Args:
        path (Path): Output file. Must not exist, so nothing is ever overwritten.
        samples (np.ndarray): Audio, shape (frames, channels), within -1 to 1.
        sampleRate (int): Sample rate in Hz.
        tags (dict[str, str]): ffmpeg metadata keys and values, such as title and artist.

    Returns:
        None

    Raises:
        FileExistsError: If `path` already exists.
        ValueError: If ffmpeg fails.
    """
    if path.exists():
        raise FileExistsError(f"{path.name} already exists")
    metadata = [part for key, value in tags.items() if value
                for part in ("-metadata", f"{key}={value}")]
    pcm = (np.clip(samples, -1, 1) * INT16_MAX).round().astype("<i2").tobytes()
    partial = path.with_name(path.name + ".part")
    try:
        result = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(sampleRate),
             "-ac", str(samples.shape[1]), "-i", "-", *metadata, "-write_id3v2", "1",
             "-c:a", "pcm_s16be", "-f", "aiff", str(partial)],
            input=pcm, capture_output=True, check=False,
        )
        if result.returncode != 0:
            raise ValueError(f"ffmpeg failed: {result.stderr.decode('utf-8', 'replace')}")
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)
