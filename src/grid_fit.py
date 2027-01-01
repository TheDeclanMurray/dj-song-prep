"""
Measure tempo and beat position from audio, to help correct a beatgrid by hand.

Three tools, all built on one "onset" signal (how sharply the sound gets louder, per ms):
  - fitGrid: the BPM and beat position that best match a stretch of audio,
  - measureDrift: how far the current grid is from the real beats, window by window,
  - estimateDownbeat: which of the four beats most likely starts the bar.

Nothing here changes a track. Results go to the UI, where the user accepts or undoes them.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .beatgrid import beatIntervalSeconds
from .models import TempoMarker
from .waveform import splitBands

# Onset signal resolution: one value per millisecond.
ONSET_RATE = 1000
# Loudness just after a moment is compared with loudness just before it, over this many ms.
ONSET_WINDOW_MS = 10
# Kicks matter most for a grid, so the low band counts extra.
LOW_BAND_WEIGHT = 2.0
# Floor that stops near-silence from producing huge ratios.
ENERGY_FLOOR = 1e-3

# Full search range. Less than an octave wide, so half or double tempo can't both be found.
SEARCH_MIN_BPM = 88.0
SEARCH_MAX_BPM = 174.0
# rekordbox stores BPM to two decimals, so nothing finer is useful.
BPM_STEP = 0.01
BPM_DECIMALS = 2
COARSE_BPM_STEP = 0.02
# The coarse pass uses blurred onsets so a slightly wrong BPM still scores.
COARSE_BIN_MS = 5
# With a BPM to start from, look this far either side of it.
NEAR_RANGE_BPM = 6.0
# The fine pass covers this much either side of the coarse result.
FINE_RANGE_BPM = 0.1
# Blur applied to beat positions, so small human or encoding timing differences still agree.
PHASE_SMOOTH_MS = 5

# Shortest stretch worth fitting: two bars at a slow tempo.
MIN_FIT_SECONDS = 4.0

# Drift is measured per window of this many beats, looking this far either side of the grid.
DRIFT_WINDOW_BEATS = 16
DRIFT_SEARCH_MS = 100
# A window needs a peak this many times its average level to count as a clear beat.
DRIFT_MIN_CLARITY = 3.0

BEATS_PER_BAR = 4
# Downbeat guess: compare the sound over this many beats either side of each beat.
NOVELTY_BEATS = 8
# and only trust the biggest changes, which are usually section starts.
NOVELTY_TOP_SHARE = 0.05


@dataclass
class GridFit:
    """
    The tempo and beat position found for a stretch of audio.

    Attributes:
        bpm (float): Beats per minute, to two decimals.
        beatTime (float): Time in seconds of one beat inside the stretch.
        clarity (float): How strongly onsets line up with the beat; about 1 means no clear beat.
    """

    bpm: float
    beatTime: float
    clarity: float


def onsetSignal(samples: np.ndarray, sampleRate: int) -> np.ndarray:
    """
    How sharply the audio gets louder at each millisecond.

    Args:
        samples (np.ndarray): Mono samples, 1-D and non-empty.
        sampleRate (int): Sample rate in Hz. Must be > 0.

    Returns:
        np.ndarray: One non-negative value per millisecond; peaks sit on note starts.

    Raises:
        ValueError: If `samples` is empty or not mono (from splitBands).
    """
    low, _, _ = splitBands(samples, sampleRate)
    frameCount = int(len(samples) * ONSET_RATE / sampleRate)
    return _bandOnsets(samples, sampleRate, frameCount) + LOW_BAND_WEIGHT * _bandOnsets(
        low, sampleRate, frameCount
    )


def _bandOnsets(samples: np.ndarray, sampleRate: int, frameCount: int) -> np.ndarray:
    """
    Onset strength for one band.

    Args:
        samples (np.ndarray): Mono samples of the band.
        sampleRate (int): Sample rate in Hz.
        frameCount (int): Number of 1 ms output values.

    Returns:
        np.ndarray: Rise in loudness around each millisecond, never negative.
    """
    # A running total makes the energy of any window a single subtraction.
    total = np.concatenate([[0.0], np.cumsum(samples.astype(np.float64) ** 2)])
    centre = np.arange(frameCount) * sampleRate / ONSET_RATE
    width = ONSET_WINDOW_MS * sampleRate / ONSET_RATE
    last = len(samples)
    here = np.clip(centre, 0, last).astype(np.int64)
    before = np.clip(centre - width, 0, last).astype(np.int64)
    after = np.clip(centre + width, 0, last).astype(np.int64)

    # Square root turns energy into level, then only keep rises.
    levelBefore = np.sqrt(np.maximum(total[here] - total[before], 0) / width)
    levelAfter = np.sqrt(np.maximum(total[after] - total[here], 0) / width)
    return np.maximum(levelAfter - levelBefore - ENERGY_FLOOR, 0)


def _foldOnsets(
    times: np.ndarray, strengths: np.ndarray, period: float, binMs: int
) -> tuple[float, float]:
    """
    Stack all onsets on top of each other at one beat period and find where they pile up.

    Args:
        times (np.ndarray): Onset times in ms.
        strengths (np.ndarray): Onset strengths, same length.
        period (float): Beat length in ms. Must be > 0.
        binMs (int): Histogram bin width in ms.

    Returns:
        tuple[float, float]: (height of the pile relative to average, its position in ms
            within the beat).
    """
    binCount = int(np.ceil(period / binMs))
    # Scale so the bins span the period exactly; otherwise the last bin is a partial one.
    bins = ((times % period) * (binCount / period)).astype(np.int64) % binCount
    pile = np.bincount(bins, weights=strengths, minlength=binCount)

    # Blur around the circle so beats on either side of a bin edge are counted together.
    reach = max(1, PHASE_SMOOTH_MS // binMs)
    blurred = sum(np.roll(pile, shift) for shift in range(-reach, reach + 1))
    best = int(np.argmax(blurred))
    average = blurred.mean()
    clarity = float(blurred[best] / average) if average > 0 else 0.0
    return clarity, (best + 0.5) * period / binCount


def fitGrid(
    onsets: np.ndarray, startTime: float, endTime: float, nearBpm: float | None = None
) -> GridFit:
    """
    Find the constant tempo and beat position that best match a stretch of audio.

    Args:
        onsets (np.ndarray): Output of onsetSignal for the whole track.
        startTime (float): Start of the stretch in seconds. Must be >= 0.
        endTime (float): End of the stretch in seconds.
        nearBpm (float | None): Look only close to this BPM. None searches the full range.

    Returns:
        GridFit: The best match, with `beatTime` inside the stretch.

    Raises:
        ValueError: If the stretch is too short, silent, or `nearBpm` is not positive.
    """
    first = max(0, int(startTime * ONSET_RATE))
    section = onsets[first : int(endTime * ONSET_RATE)]
    if startTime < 0 or len(section) < MIN_FIT_SECONDS * ONSET_RATE:
        raise ValueError(f"need at least {MIN_FIT_SECONDS:.0f} seconds of audio to fit a grid")
    if nearBpm is not None and nearBpm <= 0:
        raise ValueError(f"nearBpm must be > 0, got {nearBpm}")

    # Skipping zero entries makes each trial tempo much cheaper.
    times = np.flatnonzero(section).astype(np.float64)
    if len(times) == 0:
        raise ValueError("that stretch is silent; there are no beats to fit")
    strengths = section[times.astype(np.int64)]

    # Coarse pass, around the given BPM or over the full range.
    lowest, highest = SEARCH_MIN_BPM, SEARCH_MAX_BPM
    if nearBpm is not None:
        lowest, highest = max(nearBpm - NEAR_RANGE_BPM, 1.0), nearBpm + NEAR_RANGE_BPM
    trials = np.arange(lowest, highest, COARSE_BPM_STEP)
    scores = [_foldOnsets(times, strengths, 60000 / bpm, COARSE_BIN_MS)[0] for bpm in trials]
    centre = float(trials[int(np.argmax(scores))])

    # Fine pass at rekordbox's own BPM precision.
    low = round(max(centre - FINE_RANGE_BPM, BPM_STEP), BPM_DECIMALS)
    trials = np.arange(low, centre + FINE_RANGE_BPM + BPM_STEP, BPM_STEP)
    results = [_foldOnsets(times, strengths, 60000 / bpm, 1) for bpm in trials]
    best = int(np.argmax([clarity for clarity, _ in results]))
    clarity, phaseMs = results[best]
    return GridFit(
        bpm=round(float(trials[best]), BPM_DECIMALS),
        beatTime=(first + phaseMs) / ONSET_RATE,
        clarity=clarity,
    )


def _beatTimes(tempoMarkers: list[TempoMarker], endTime: float) -> np.ndarray:
    """
    Every beat in a grid, from its first marker to the end.

    Args:
        tempoMarkers (list[TempoMarker]): The grid, in time order. Must be non-empty.
        endTime (float): End of the track in seconds.

    Returns:
        np.ndarray: Beat times in seconds, ascending.
    """
    pieces = []
    for index, marker in enumerate(tempoMarkers):
        isLast = index + 1 == len(tempoMarkers)
        segmentEnd = endTime if isLast else tempoMarkers[index + 1].inizio
        # The small margin stops a beat landing twice, once on each side of a marker.
        pieces.append(
            np.arange(marker.inizio, segmentEnd - 0.01, beatIntervalSeconds(marker.bpm))
        )
    return np.concatenate(pieces)


def measureDrift(
    onsets: np.ndarray, tempoMarkers: list[TempoMarker]
) -> list[dict[str, float | None]]:
    """
    Check a grid against the audio, one window of beats at a time.

    Args:
        onsets (np.ndarray): Output of onsetSignal for the whole track.
        tempoMarkers (list[TempoMarker]): The grid to check. Must be non-empty.

    Returns:
        list[dict]: Per window: "start" and "end" in seconds, and "offsetMs", how late the
            real beats are against the grid (negative is early). offsetMs is None where there
            is no clear beat, such as a breakdown.

    Raises:
        ValueError: If `tempoMarkers` is empty.
    """
    if not tempoMarkers:
        raise ValueError("tempoMarkers must not be empty")

    beats = _beatTimes(tempoMarkers, len(onsets) / ONSET_RATE)
    span = np.arange(-DRIFT_SEARCH_MS, DRIFT_SEARCH_MS + 1)
    kernel = np.ones(PHASE_SMOOTH_MS) / PHASE_SMOOTH_MS
    windows = []
    for index in range(0, len(beats) - 1, DRIFT_WINDOW_BEATS):
        group = beats[index : index + DRIFT_WINDOW_BEATS]

        # Overlay the audio around each beat; a real beat piles up at one offset.
        positions = np.round(group * ONSET_RATE).astype(np.int64)[:, None] + span
        inside = (positions >= 0) & (positions < len(onsets))
        pile = np.where(inside, onsets[np.clip(positions, 0, len(onsets) - 1)], 0).sum(axis=0)
        pile = np.convolve(pile, kernel, mode="same")

        average = pile.mean()
        isClear = average > 0 and pile.max() / average >= DRIFT_MIN_CLARITY
        nextIndex = min(index + DRIFT_WINDOW_BEATS, len(beats) - 1)
        windows.append({
            "start": float(group[0]),
            "end": float(beats[nextIndex]),
            "offsetMs": float(span[int(np.argmax(pile))]) if isClear else None,
        })
    return windows


def estimateDownbeat(
    samples: np.ndarray, sampleRate: int, bpm: float, beatTime: float
) -> float:
    """
    Guess which beat starts the bar, from where the sound changes most.

    New parts nearly always enter on beat 1, so the beat position with the biggest changes is
    the likely downbeat. It is a guess to be checked by ear.

    Args:
        samples (np.ndarray): Mono samples, 1-D and non-empty.
        sampleRate (int): Sample rate in Hz. Must be > 0.
        bpm (float): Track tempo. Must be > 0.
        beatTime (float): Time of any beat, in seconds.

    Returns:
        float: Time of the first likely downbeat at or after zero.
    """
    interval = beatIntervalSeconds(bpm)
    firstBeat = beatTime % interval
    edges = np.arange(firstBeat, len(samples) / sampleRate, interval)
    if len(edges) <= 2 * NOVELTY_BEATS:
        return float(firstBeat)  # too short to compare anything; leave it on the first beat

    # Level of each band during each beat, in dB-like units so quiet bands count too.
    starts = (edges * sampleRate).astype(np.int64)
    levels = np.stack([
        np.log(np.add.reduceat(band**2, starts) / (interval * sampleRate) + ENERGY_FLOOR**2)
        for band in splitBands(samples, sampleRate)
    ], axis=1)

    # Change between the beats just before and just after each beat.
    total = np.concatenate([np.zeros((1, levels.shape[1])), np.cumsum(levels, axis=0)])
    middle = np.arange(NOVELTY_BEATS, len(levels) - NOVELTY_BEATS)
    after = total[middle + NOVELTY_BEATS] - total[middle]
    before = total[middle] - total[middle - NOVELTY_BEATS]
    novelty = np.abs(after - before).sum(axis=1)

    # Score each of the four beat positions by its largest changes only.
    threshold = np.quantile(novelty, 1 - NOVELTY_TOP_SHARE)
    strong = np.where(novelty >= threshold, novelty, 0)
    scores = [strong[middle % BEATS_PER_BAR == beat].sum() for beat in range(BEATS_PER_BAR)]
    return float(edges[int(np.argmax(scores))])
