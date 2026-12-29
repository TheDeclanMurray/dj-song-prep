"""
Unit tests for beatgrid math: beat/bar intervals, downbeat snapping and generation.

These use plain, hand-checkable numbers (120 BPM -> 0.5 s/beat -> 2 s/bar) so the expected
values are obvious from the arithmetic, not copied from the implementation.
"""

import pytest

from src import beatgrid
from src.models import TempoMarker

# A 120 BPM, 4/4 grid whose first beat (beat 1) sits at t=0: one bar is exactly 2 seconds.
GRID_120_AT_ZERO = [TempoMarker(inizio=0.0, bpm=120.0, metro="4/4", battito=1)]


def test_parseBeatsPerBar_reads_numerator():
    """A standard 4/4 string yields 4 beats per bar."""
    assert beatgrid.parseBeatsPerBar("4/4") == 4
    assert beatgrid.parseBeatsPerBar("3/4") == 3


def test_parseBeatsPerBar_rejects_bad_input():
    """A string without a valid numerator raises."""
    with pytest.raises(ValueError):
        beatgrid.parseBeatsPerBar("four")
    with pytest.raises(ValueError):
        beatgrid.parseBeatsPerBar("0/4")


def test_beatIntervalSeconds_basic():
    """120 BPM is half a second per beat."""
    assert beatgrid.beatIntervalSeconds(120.0) == pytest.approx(0.5)


def test_beatIntervalSeconds_rejects_zero():
    """A non-positive tempo raises rather than dividing by zero."""
    with pytest.raises(ValueError):
        beatgrid.beatIntervalSeconds(0.0)


def test_firstDownbeat_when_grid_starts_at_zero():
    """With beat 1 at t=0, the first downbeat is 0."""
    assert beatgrid.firstDownbeat(GRID_120_AT_ZERO) == pytest.approx(0.0)


def test_firstDownbeat_anchors_on_inizio_regardless_of_battito():
    """
    We follow rekordbox and treat Inizio as the bar start even when Battito != 1, so the
    first downbeat is Inizio itself (not shifted back by Battito). See DECISIONS.md 2026-12-28.
    """
    grid = [TempoMarker(inizio=0.5, bpm=120.0, metro="4/4", battito=3)]
    assert beatgrid.firstDownbeat(grid) == pytest.approx(0.5)


def test_snapToNearestDownbeat_anchors_on_inizio_with_battito_3():
    """
    Snapping uses Inizio as the bar anchor regardless of Battito (DECISIONS.md 2026-12-28).
    A 123 BPM grid anchored at 0.023s has bar lines at 0.023, 1.974, ... A time near 0 snaps
    to 0.023, not to a beat shifted by Battito.
    """
    grid = [TempoMarker(inizio=0.023, bpm=123.0, metro="4/4", battito=3)]
    assert beatgrid.snapToNearestDownbeat(0.1, grid) == pytest.approx(0.023, abs=1e-3)


def test_snapToNearestDownbeat_rounds_to_bar():
    """A time just past a bar line snaps back to it; one near the next snaps forward."""
    # Bars at 0, 2, 4, 6 ... seconds.
    assert beatgrid.snapToNearestDownbeat(2.2, GRID_120_AT_ZERO) == pytest.approx(2.0)
    assert beatgrid.snapToNearestDownbeat(3.9, GRID_120_AT_ZERO) == pytest.approx(4.0)


def test_snapToNearestDownbeat_rejects_negative_time():
    """Snapping a negative time raises."""
    with pytest.raises(ValueError):
        beatgrid.snapToNearestDownbeat(-1.0, GRID_120_AT_ZERO)


def test_downbeatTimes_lists_every_bar():
    """Downbeats up to endTime are every 2 seconds, excluding the endpoint."""
    result = beatgrid.downbeatTimes(GRID_120_AT_ZERO, endTime=7.0)
    assert result == pytest.approx([0.0, 2.0, 4.0, 6.0])


def test_downbeatTimes_rejects_bad_endtime():
    """A non-positive endTime raises."""
    with pytest.raises(ValueError):
        beatgrid.downbeatTimes(GRID_120_AT_ZERO, endTime=0.0)


def test_empty_grid_raises():
    """Every public grid function refuses an empty marker list."""
    with pytest.raises(ValueError):
        beatgrid.firstDownbeat([])
    with pytest.raises(ValueError):
        beatgrid.snapToNearestDownbeat(1.0, [])
    with pytest.raises(ValueError):
        beatgrid.downbeatTimes([], endTime=10.0)
