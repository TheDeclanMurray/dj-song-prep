"""Unit tests for extended edits: audio joins, the new grid and the moved cues."""

from dataclasses import replace

import numpy as np
import pytest

from src.extend import ExtendPlan, Loop, extendCues, extendGrid, renderExtended, validatePlan
from src.models import Cue, TempoMarker

RATE = 8000
# 120 BPM: bars are 2 s. Loop bars 2-3 twice, drop the first bar, keep up to bar 20.
PLAN = ExtendPlan(Loop(2, 6, 2), Loop(32, 36, 3), songStart=2, songEnd=40)
GRID = [TempoMarker(0, 120.0, "4/4", 1)]


def ramp(seconds: int) -> np.ndarray:
    """Stereo audio whose value says which source moment it came from."""
    line = np.arange(seconds * RATE) / (seconds * RATE)
    return np.stack([line, -line], axis=1).astype(np.float32)


def test_audio_is_the_clips_in_order():
    """Length is exact and each part comes from the right place."""
    source = ramp(50)
    out = renderExtended(source, RATE, PLAN)
    assert len(out) == (8 + 38 + 12) * RATE
    # Just after each join: loop, loop, song, outro loops.
    for outSecond, sourceSecond in [(0, 2), (4, 2), (8, 2), (20, 14), (46, 32), (50, 32), (54, 32)]:
        assert np.allclose(out[outSecond * RATE + 5], source[sourceSecond * RATE + 5])


def test_kick_on_the_join_is_untouched():
    """The crossfade finishes before the bar line, so the first sample is the source's own."""
    source = np.zeros((50 * RATE, 1), np.float32)
    source[2 * RATE] = 1.0
    out = renderExtended(source, RATE, PLAN)
    assert out[4 * RATE, 0] == 1.0
    assert out[8 * RATE, 0] == 1.0


def test_source_is_not_modified():
    """Rendering never writes into the decoded source."""
    source = ramp(50)
    before = source.copy()
    renderExtended(source, RATE, PLAN)
    assert np.array_equal(source, before)


def test_loop_at_the_very_start_of_the_file():
    """With no audio before the loop, the join still works."""
    plan = replace(PLAN, intro=Loop(0, 4, 2), songStart=0)
    assert len(renderExtended(ramp(50), RATE, plan)) == (8 + 40 + 12) * RATE


def test_steady_grid_stays_one_marker():
    """One tempo in gives one marker out, starting at zero."""
    assert extendGrid(GRID, PLAN) == [TempoMarker(0, 120.0, "4/4", 1)]


def test_grid_with_a_pickup_lines_up():
    """Loops cut on bar lines start the new file on a bar line."""
    grid = [TempoMarker(0.5, 120.0, "4/4", 1)]
    plan = ExtendPlan(Loop(2.5, 6.5, 2), Loop(32.5, 36.5, 1), 0.5, 40.5)
    assert extendGrid(grid, plan) == [TempoMarker(0, 120.0, "4/4", 1)]


def test_tempo_change_moves_with_the_song():
    """A change at 20 s lands at 26 s, and the outro loop keeps the later tempo."""
    grid = [*GRID, TempoMarker(20, 100.0, "4/4", 1)]
    plan = ExtendPlan(Loop(2, 6, 2), Loop(32, 36.8, 1), 2, 41.6)
    result = extendGrid(grid, plan)
    assert [(m.inizio, m.bpm) for m in result] == [(0, 120.0), (pytest.approx(26.0), 100.0)]


def test_outro_from_an_earlier_tempo_gets_its_own_marker():
    """Looping the slow part after the fast part changes the grid back."""
    grid = [*GRID, TempoMarker(20, 100.0, "4/4", 1)]
    plan = ExtendPlan(Loop(0, 0, 0), Loop(4, 8, 2), 0, 39.2)
    assert [(m.inizio, m.bpm) for m in extendGrid(grid, plan)] == [
        (0, 120.0), (20, 100.0), (pytest.approx(39.2), 120.0),
    ]


def test_cues_move_and_mix_points_are_added():
    """Kept cues shift by 6 s, cut ones go, and both new ends are marked."""
    cues = [
        Cue("gone", 0, -1), Cue("START", 2, 0, 1, 2, 3), Cue("DROP 1", 18, -1), Cue("late", 44, -1),
    ]
    result = extendCues(cues, PLAN)
    assert [(c.name, c.start, c.num) for c in result] == [
        ("MIX IN", 0, -1), ("START", 8, 0), ("DROP 1", 24, -1), ("MIX OUT", 46, -1),
    ]
    assert (result[1].red, result[1].green, result[1].blue) == (1, 2, 3)
    assert cues[1].start == 2


@pytest.mark.parametrize("bad", [
    replace(PLAN, intro=Loop(2, 6, 99)),
    replace(PLAN, intro=Loop(6, 2, 1)),
    replace(PLAN, outro=Loop(48, 52, 1)),
    replace(PLAN, songStart=45),
    replace(PLAN, songEnd=60),
    replace(PLAN, intro=Loop(0, 0, 0), outro=Loop(0, 0, 0)),
])
def test_impossible_plans_are_refused(bad):
    """Each rule in validatePlan has a plan that breaks it."""
    with pytest.raises(ValueError):
        validatePlan(bad, 50)


def test_no_grid_is_refused():
    """A grid is required."""
    with pytest.raises(ValueError):
        extendGrid([], PLAN)
