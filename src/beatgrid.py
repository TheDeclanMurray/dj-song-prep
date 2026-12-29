"""
Turn rekordbox TEMPO markers into beat and downbeat times, and snap arbitrary times
onto the grid.

Every cue the tool writes must land exactly on a downbeat in rekordbox's grid (CUE-SPEC.md,
placement rule 1). This module is the single source of that grid math, so the section finder
and the cue builder never compute beat positions themselves.

Each TempoMarker begins a constant-tempo segment that runs until the next marker (or to the
end of the track for the last one). Within a segment:
  - the beat interval is 60 / bpm seconds,
  - `inizio` sits on beat number `battito` of its bar,
  - so the downbeat (beat 1) of the bar containing `inizio` is `(battito - 1)` beats earlier.
"""

from __future__ import annotations

from .models import TempoMarker

# Seconds-tolerance for "is this already a downbeat" comparisons. One millisecond is far
# tighter than any audible or beatgrid difference, so it only absorbs float rounding.
GRID_EPSILON_SECONDS = 1e-3

# Fallback beats-per-bar when a time signature cannot be parsed. House is 4/4 throughout
# (SCOPE.md), so 4 is the only value expected in practice.
DEFAULT_BEATS_PER_BAR = 4


def parseBeatsPerBar(metro: str) -> int:
    """
    Read the beats-per-bar count from a rekordbox Metro string such as "4/4".

    Args:
        metro (str): Time signature as rekordbox writes it, e.g. "4/4". The numerator is
            the beats per bar.

    Returns:
        int: Beats per bar (the numerator). Must be >= 1.

    Raises:
        ValueError: If `metro` is not of the form "<int>/<int>" with a positive numerator.
    """
    if not isinstance(metro, str) or "/" not in metro:
        raise ValueError(f"metro must look like '4/4', got {metro!r}")

    # Split on the slash and take the numerator as the beats-per-bar count.
    numeratorText = metro.split("/", 1)[0].strip()
    if not numeratorText.isdigit():
        raise ValueError(f"metro numerator must be a positive integer, got {metro!r}")

    beatsPerBar = int(numeratorText)
    if beatsPerBar < 1:
        raise ValueError(f"metro numerator must be >= 1, got {metro!r}")
    return beatsPerBar


def beatIntervalSeconds(bpm: float) -> float:
    """
    Seconds between successive beats at a given tempo.

    Args:
        bpm (float): Beats per minute. Must be > 0.

    Returns:
        float: Seconds per beat (60 / bpm).

    Raises:
        ValueError: If `bpm` is not greater than 0.
    """
    if bpm <= 0:
        raise ValueError(f"bpm must be > 0, got {bpm}")
    return 60.0 / bpm


def _downbeatPhase(marker: TempoMarker) -> float:
    """
    Anchor time for the downbeat grid of a marker's segment.

    rekordbox treats the grid anchor `Inizio` itself as a bar start (it labels that position
    "1.1Bars"), so we anchor the downbeat grid there: every downbeat is `Inizio` plus a whole
    number of bars. We deliberately do NOT shift by `Battito`.

    Why: on some tracks `Battito` is not 1, meaning rekordbox marks `Inizio` as, say, beat 3.
    Earlier this code stepped back `(Battito - 1)` beats to find a "true" downbeat, but that put
    cues up to 2 beats away from where rekordbox draws its red bar-lines. On low-energy tracks
    the real downbeat is genuinely ambiguous, so the project's decision (2026-12-28, see
    DECISIONS.md) is to follow rekordbox's own grid: anchor at `Inizio`. For the common case
    `Battito == 1` this is identical to the old behaviour.

    Args:
        marker (TempoMarker): The segment's tempo anchor.

    Returns:
        float: The anchor downbeat time in seconds (equal to `marker.inizio`).
    """
    # Anchor the bar grid on Inizio, matching rekordbox's own "1.1Bars" position.
    return marker.inizio


def _segmentForTime(tempoMarkers: list[TempoMarker], time: float) -> TempoMarker:
    """
    Pick the tempo marker whose segment governs a given time.

    The governing marker is the last one whose `inizio` is at or before `time`. A time
    before the first marker is governed by the first marker, extending its grid backward.

    Args:
        tempoMarkers (list[TempoMarker]): Grid anchors in file order. Must be non-empty.
        time (float): Time in seconds to locate.

    Returns:
        TempoMarker: The governing marker.

    Raises:
        ValueError: If `tempoMarkers` is empty.
    """
    if not tempoMarkers:
        raise ValueError("tempoMarkers must not be empty")

    # Walk forward and keep the last marker that starts at or before `time`.
    governing = tempoMarkers[0]
    for marker in tempoMarkers:
        if marker.inizio <= time:
            governing = marker
        else:
            break
    return governing


def snapToNearestDownbeat(time: float, tempoMarkers: list[TempoMarker]) -> float:
    """
    Snap a time to the nearest downbeat on the beatgrid.

    Used so every cue lands on a bar line even when a detected section edge sits slightly
    off the grid. The segment governing `time` sets the tempo and phase used for snapping.

    Args:
        time (float): Target time in seconds. Must be >= 0.
        tempoMarkers (list[TempoMarker]): Grid anchors in file order. Must be non-empty.

    Returns:
        float: The nearest downbeat time in seconds, never negative.

    Raises:
        ValueError: If `time` is negative or `tempoMarkers` is empty.
    """
    if time < 0:
        raise ValueError(f"time must be >= 0, got {time}")
    if not tempoMarkers:
        raise ValueError("tempoMarkers must not be empty")

    marker = _segmentForTime(tempoMarkers, time)
    beatsPerBar = parseBeatsPerBar(marker.metro)
    barInterval = beatIntervalSeconds(marker.bpm) * beatsPerBar
    phase = _downbeatPhase(marker)

    # Round to the nearest whole number of bars away from the phase anchor.
    barsFromPhase = round((time - phase) / barInterval)
    snapped = phase + barsFromPhase * barInterval

    # The anchor can be negative; if rounding lands before 0, step forward one bar at a
    # time until the downbeat is non-negative. (At most a couple of steps in practice.)
    while snapped < -GRID_EPSILON_SECONDS:
        snapped += barInterval
    return max(0.0, snapped)


def firstDownbeat(tempoMarkers: list[TempoMarker]) -> float:
    """
    The first downbeat of the track at or after time zero.

    This is where hot cue A ("START") goes: the first downbeat of the song.

    Args:
        tempoMarkers (list[TempoMarker]): Grid anchors in file order. Must be non-empty.

    Returns:
        float: The first non-negative downbeat time in seconds.

    Raises:
        ValueError: If `tempoMarkers` is empty.
    """
    if not tempoMarkers:
        raise ValueError("tempoMarkers must not be empty")

    # The first segment defines the start of the grid.
    marker = tempoMarkers[0]
    beatsPerBar = parseBeatsPerBar(marker.metro)
    barInterval = beatIntervalSeconds(marker.bpm) * beatsPerBar
    phase = _downbeatPhase(marker)

    # Advance the phase anchor forward in whole bars until it reaches time zero or later.
    downbeat = phase
    if downbeat < 0:
        # Number of whole bars to add to clear zero.
        barsToAdd = int((-downbeat) / barInterval)
        downbeat += barsToAdd * barInterval
        while downbeat < -GRID_EPSILON_SECONDS:
            downbeat += barInterval
    return max(0.0, downbeat)


def downbeatTimes(
    tempoMarkers: list[TempoMarker], endTime: float
) -> list[float]:
    """
    List every downbeat time from the first downbeat up to (but not including) endTime.

    Single-tempo tracks use the one marker throughout. For multi-marker grids, each
    segment contributes the downbeats from its own `inizio` up to the next marker's
    `inizio` (or endTime for the last segment).

    Args:
        tempoMarkers (list[TempoMarker]): Grid anchors in file order. Must be non-empty.
        endTime (float): Exclusive upper bound in seconds. Must be > 0.

    Returns:
        list[float]: Downbeat times in ascending order, each >= 0 and < endTime.

    Raises:
        ValueError: If `tempoMarkers` is empty or `endTime` is not > 0.
    """
    if not tempoMarkers:
        raise ValueError("tempoMarkers must not be empty")
    if endTime <= 0:
        raise ValueError(f"endTime must be > 0, got {endTime}")

    downbeats: list[float] = []

    # Walk each segment: it runs from this marker's start boundary to the next marker's
    # inizio, or to endTime for the final marker.
    for index, marker in enumerate(tempoMarkers):
        beatsPerBar = parseBeatsPerBar(marker.metro)
        barInterval = beatIntervalSeconds(marker.bpm) * beatsPerBar
        phase = _downbeatPhase(marker)

        # Upper boundary of this segment.
        segmentEnd = (
            tempoMarkers[index + 1].inizio if index + 1 < len(tempoMarkers) else endTime
        )
        segmentEnd = min(segmentEnd, endTime)

        # Step bar by bar across the segment, keeping downbeats within [0, segmentEnd).
        bar = 0
        while True:
            downbeat = phase + bar * barInterval
            if downbeat >= segmentEnd - GRID_EPSILON_SECONDS:
                break
            if downbeat >= -GRID_EPSILON_SECONDS:
                downbeats.append(max(0.0, downbeat))
            bar += 1

    return downbeats


def barNumberAt(time: float, tempoMarkers: list[TempoMarker]) -> int:
    """
    The 1-based bar number of a time, counted from the track's first downbeat.

    Bar 1 is the first downbeat (where hot cue A goes). This is for human-readable reports,
    so it uses the first marker's tempo for the bar length and counts whole bars from the
    first downbeat; it is not meant to be exact across tempo changes.

    Args:
        time (float): Position in seconds. Must be >= 0.
        tempoMarkers (list[TempoMarker]): Grid anchors in file order. Must be non-empty.

    Returns:
        int: The bar number (1 at the first downbeat), never less than 1.

    Raises:
        ValueError: If `time` is negative or `tempoMarkers` is empty.
    """
    if time < 0:
        raise ValueError(f"time must be >= 0, got {time}")
    if not tempoMarkers:
        raise ValueError("tempoMarkers must not be empty")

    first = firstDownbeat(tempoMarkers)
    marker = tempoMarkers[0]
    barSeconds = beatIntervalSeconds(marker.bpm) * parseBeatsPerBar(marker.metro)

    # Whole bars between the first downbeat and this time, plus 1 so the first downbeat is bar 1.
    barIndex = round((time - first) / barSeconds) + 1
    return max(1, barIndex)
