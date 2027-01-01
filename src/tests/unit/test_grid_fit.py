"""Unit tests for measuring tempo, beat position and drift from audio."""

import numpy as np
import pytest

from src.grid_fit import estimateDownbeat, fitGrid, measureDrift, onsetSignal
from src.models import TempoMarker
from src.tests.synth import RATE, kickTrack

# A few ms is well inside what anyone can hear or see on a grid.
TOLERANCE_SECONDS = 0.006


def phaseError(found: float, actual: float, bpm: float) -> float:
    """Distance in seconds between two beat positions, ignoring whole beats."""
    beat = 60 / bpm
    off = (found - actual) % beat
    return min(off, beat - off)


@pytest.mark.parametrize("bpm", [95.0, 124.0, 128.37, 172.5])
def test_full_search_finds_tempo_and_position(bpm):
    """With no hint, the tempo and beat position are recovered."""
    onsets = onsetSignal(kickTrack([(0.31, 90, bpm)]), RATE)
    fit = fitGrid(onsets, 0, 90)
    assert fit.bpm == pytest.approx(bpm, abs=0.02)
    assert phaseError(fit.beatTime, 0.31, bpm) < TOLERANCE_SECONDS


def test_refine_corrects_a_slightly_wrong_bpm():
    """Starting from a nearby BPM finds the exact one, even a few BPM away."""
    onsets = onsetSignal(kickTrack([(0, 120, 126.0)]), RATE)
    for near in (127.2, 123.0, 131.0):
        assert fitGrid(onsets, 0, 120, nearBpm=near).bpm == pytest.approx(126.0, abs=0.01)


def test_fit_uses_only_the_requested_stretch():
    """Each side of a tempo change is measured on its own."""
    onsets = onsetSignal(kickTrack([(0, 60, 120.0), (60, 120, 126.0)]), RATE)
    assert fitGrid(onsets, 0, 60).bpm == pytest.approx(120.0, abs=0.02)
    second = fitGrid(onsets, 60, 120)
    assert second.bpm == pytest.approx(126.0, abs=0.02)
    assert second.beatTime >= 60


def test_fit_rejects_unusable_input():
    """Too little audio, silence and bad hints are errors, not guesses."""
    onsets = onsetSignal(kickTrack([(0, 30, 120.0)]), RATE)
    with pytest.raises(ValueError, match="at least"):
        fitGrid(onsets, 0, 1)
    with pytest.raises(ValueError, match="nearBpm"):
        fitGrid(onsets, 0, 30, nearBpm=0)
    with pytest.raises(ValueError, match="silent"):
        fitGrid(np.zeros(30000), 0, 30)


def test_drift_is_near_zero_on_a_right_grid_and_shows_an_offset():
    """A correct grid reads about 0 ms; one that is 40 ms early reads about +40."""
    onsets = onsetSignal(kickTrack([(0.5, 60, 125.0)]), RATE)
    right = measureDrift(onsets, [TempoMarker(0.5, 125.0, "4/4", 1)])
    early = measureDrift(onsets, [TempoMarker(0.46, 125.0, "4/4", 1)])
    assert all(abs(part["offsetMs"]) <= 6 for part in right)
    assert all(part["offsetMs"] == pytest.approx(40, abs=6) for part in early)


def test_drift_grows_where_the_tempo_changes():
    """One grid over a tempo change is fine before it and off after it."""
    onsets = onsetSignal(kickTrack([(0, 60, 120.0), (60, 90, 121.0)]), RATE)
    parts = measureDrift(onsets, [TempoMarker(0, 120.0, "4/4", 1)])
    assert all(abs(p["offsetMs"]) <= 6 for p in parts if p["end"] < 59)
    assert any(p["offsetMs"] is None or abs(p["offsetMs"]) > 20 for p in parts if p["start"] > 65)


def test_drift_reports_nothing_where_there_is_no_beat():
    """Silence gives no reading rather than a made-up one."""
    parts = measureDrift(np.zeros(60000), [TempoMarker(0, 120.0, "4/4", 1)])
    assert all(part["offsetMs"] is None for part in parts)
    with pytest.raises(ValueError):
        measureDrift(np.zeros(1000), [])


def test_downbeat_follows_where_parts_enter():
    """Parts entering on the third kick of the file make that beat the downbeat."""
    samples = kickTrack([(0, 64, 120.0)])
    t = np.arange(len(samples)) / RATE
    # A pad that switches on and off every 8 bars (16 s), starting at beat 3 (1.0 s).
    samples += 0.2 * np.sin(2 * np.pi * 440 * t) * (((t - 1.0) // 16) % 2 == 0)
    assert estimateDownbeat(samples, RATE, 120.0, 0.0) == pytest.approx(1.0, abs=0.01)
