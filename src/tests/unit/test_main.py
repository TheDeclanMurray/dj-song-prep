"""
Unit tests for the Milestone 1 cue placement, decision and per-track processing in main.py.
"""

import pytest

from src.config import Settings
from src.main import buildTestCues, decidePlacements, processTrack
from src.models import Cue, TempoMarker, Track


def _track(cues=None):
    """
    Build a simple 128 BPM, 4/4 track whose grid starts at t=0.

    Args:
        cues (list[Cue] | None): Existing cues to attach. Defaults to none.

    Returns:
        Track: A track with a usable beatgrid.
    """
    return Track(
        trackId="1",
        name="t",
        artist="a",
        location="file://localhost/x.aiff",
        tempoMarkers=[TempoMarker(inizio=0.0, bpm=128.0, metro="4/4", battito=1)],
        cues=list(cues) if cues else [],
    )


def test_buildTestCues_places_hot_and_memory_cues():
    """With match_hot_cues on, two hot cues and two memory cues are produced on the grid."""
    settings = Settings(matchHotCues=True)
    cues = buildTestCues(_track(), settings)

    hot = [c for c in cues if c.isHotCue]
    memory = [c for c in cues if c.isMemoryCue]
    assert len(hot) == 2
    assert len(memory) == 2

    # Hot cue A is at the first downbeat (t=0) and is green.
    start = next(c for c in hot if c.num == 0)
    assert start.start == pytest.approx(0.0)
    assert (start.red, start.green, start.blue) == (40, 226, 20)


def test_buildTestCues_without_memory_cues():
    """With match_hot_cues off, only the hot cues are produced."""
    settings = Settings(matchHotCues=False)
    cues = buildTestCues(_track(), settings)
    assert all(c.isHotCue for c in cues)
    assert len(cues) == 2


def test_buildTestCues_second_cue_on_the_grid():
    """
    The second test cue lands 16 bars after the first. At 128 BPM a bar is 60/128*4 s,
    so 16 bars is 30.0 seconds exactly.
    """
    settings = Settings(matchHotCues=False)
    cues = buildTestCues(_track(), settings)
    second = next(c for c in cues if c.num == 1)
    assert second.start == pytest.approx(16 * (60.0 / 128.0) * 4)


def test_buildTestCues_requires_grid():
    """A track with no beatgrid raises."""
    gridless = Track(trackId="1", name="t", artist="a", location="x")
    with pytest.raises(ValueError):
        buildTestCues(gridless, Settings())


def test_decidePlacements_skips_used_hot_pad():
    """A proposed hot cue on an already-used pad is skipped with a reason."""
    existing = [Cue(name="hand", start=5.0, num=0, red=1, green=2, blue=3)]
    proposed = [Cue(name="START", start=0.0, num=0, red=40, green=226, blue=20)]
    decisions = decidePlacements(existing, proposed, overwrite=False)
    cue, added, reason = decisions[0]
    assert added is False
    assert "pad A" in reason


def test_decidePlacements_overwrite_places_all():
    """Overwrite mode marks every proposed cue as added."""
    existing = [Cue(name="hand", start=5.0, num=0)]
    proposed = [Cue(name="START", start=0.0, num=0)]
    decisions = decidePlacements(existing, proposed, overwrite=True)
    assert all(added for _cue, added, _reason in decisions)


def test_decidePlacements_skips_near_duplicate_memory_cue():
    """A proposed memory cue within tolerance of an existing one is skipped."""
    existing = [Cue(name="old", start=30.0, num=-1)]
    proposed = [Cue(name="new", start=30.2, num=-1)]
    decisions = decidePlacements(existing, proposed, overwrite=False)
    _cue, added, reason = decisions[0]
    assert added is False
    assert "memory cue" in reason


def test_processTrack_fills_empty_pads_and_reports():
    """processTrack adds cues to a clean track and returns a populated result."""
    track = _track()
    result = processTrack(track, Settings(matchHotCues=True))
    assert result.hasGrid is True
    assert result.bpm == pytest.approx(128.0)
    # All four proposed cues are added on an empty track.
    assert sum(1 for p in result.placements if p.added) == 4
    # And the track now carries those four cues.
    assert len(track.cues) == 4


def test_processTrack_keeps_existing_pad_and_records_skip():
    """An occupied pad is preserved and the skip is recorded in the result."""
    track = _track(cues=[Cue(name="hand", start=5.0, num=0)])
    result = processTrack(track, Settings(matchHotCues=False))
    # Hot A proposed but skipped (pad used); hot B added.
    padA = next(p for p in result.placements if p.padText == "hot cue A")
    assert padA.added is False
    assert result.existingCount == 1
    # The hand cue on pad 0 survives.
    assert any(c.num == 0 and c.name == "hand" for c in track.cues)


def test_processTrack_gridless_is_skipped():
    """A gridless track is reported with hasGrid False and left untouched."""
    gridless = Track(trackId="1", name="t", artist="a", location="x")
    result = processTrack(gridless, Settings())
    assert result.hasGrid is False
    assert result.placements == []
    assert gridless.cues == []
