"""
Unit tests for reading the rekordbox XML fixture and parsing its tracks, grid and cues.
"""

from pathlib import Path

import pytest

from src.models import MEMORY_CUE_NUM
from src.rekordbox_xml import readCollection

# The committed sample export lives next to the tests.
FIXTURE = Path(__file__).parent.parent / "fixtures" / "sample_collection.xml"


def test_reads_all_tracks():
    """Both TRACK elements in the fixture are parsed."""
    tracks = readCollection(FIXTURE)
    assert len(tracks) == 2
    assert tracks[0].name == "Test House Track"
    assert tracks[0].artist == "Someone"


def test_location_preserved_verbatim():
    """The percent-encoded file URL is kept exactly as written."""
    tracks = readCollection(FIXTURE)
    assert tracks[0].location == "file://localhost/Users/declan/Music/test%20house%20track.aiff"


def test_tempo_marker_parsed():
    """The single TEMPO element becomes one TempoMarker with the right fields."""
    track = readCollection(FIXTURE)[0]
    assert track.hasBeatgrid
    assert len(track.tempoMarkers) == 1
    marker = track.tempoMarkers[0]
    assert marker.bpm == pytest.approx(128.0)
    assert marker.battito == 1
    assert marker.metro == "4/4"


def test_existing_cues_parsed_with_kinds():
    """Both existing cues parse, and memory vs hot cue is distinguished by Num."""
    track = readCollection(FIXTURE)[0]
    assert len(track.cues) == 2

    memoryCue = next(cue for cue in track.cues if cue.num == MEMORY_CUE_NUM)
    assert memoryCue.isMemoryCue
    assert memoryCue.name == "my memory cue"
    assert memoryCue.red is None  # memory cues carry no colour

    hotCue = next(cue for cue in track.cues if cue.isHotCue)
    assert hotCue.num == 3
    assert (hotCue.red, hotCue.green, hotCue.blue) == (255, 140, 0)


def test_track_without_grid_detected():
    """The second fixture track has no TEMPO, so hasBeatgrid is False."""
    track = readCollection(FIXTURE)[1]
    assert not track.hasBeatgrid


def test_missing_file_raises(tmp_path):
    """Reading a non-existent path raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        readCollection(tmp_path / "missing.xml")


def test_non_rekordbox_xml_rejected(tmp_path):
    """A well-formed but wrong-root document is rejected."""
    bad = tmp_path / "bad.xml"
    bad.write_text("<?xml version='1.0'?><SOMETHING/>", encoding="utf-8")
    with pytest.raises(ValueError):
        readCollection(bad)
